"""Adapters for the seven parsers, availability and version detection, and --install-js."""

from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .compare import JS_LIBRARIES, LIBRARIES, PYTHON_LIBRARIES, Reading, error_text

MACHINE_ZONES = ("UTC", "Asia/Kathmandu")
NODE_TIMEOUT = 30
NPM_TIMEOUT = 120
JS_PACKAGES = ("dayjs@1.11.23", "luxon@3.7.2", "date-fns@4.4.0")
RUNNER = Path(__file__).with_name("js_runner.js")
EPOCH = datetime(1970, 1, 1)


@dataclass
class Library:
    name: str
    status: str  # "ok" or "skipped"
    version: str | None = None
    reason: str | None = None


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "date-twinread" / "node"


def default_search_paths() -> list[str]:
    return [os.getcwd(), str(cache_dir())]


# --- Python parsers ---------------------------------------------------------


def _from_datetime(dt: datetime) -> Reading:
    if dt.tzinfo is not None and dt.utcoffset() is not None:
        try:
            return Reading("fixed", dt.astimezone(timezone.utc).replace(tzinfo=None))
        except OverflowError:
            day_us = 86_400_000_000
            clock_us = ((dt.hour * 60 + dt.minute) * 60 + dt.second) * 1_000_000 + dt.microsecond
            offset = dt.utcoffset()
            offset_us = (offset.days * 86_400 + offset.seconds) * 1_000_000 + offset.microseconds
            utc_us = (dt.toordinal() - EPOCH.toordinal()) * day_us + clock_us - offset_us
            return Reading("fixed", utc_us=utc_us)
    return Reading("none", dt.replace(tzinfo=None))


def _fail(exc: BaseException) -> Reading:
    return Reading(error=error_text(exc) or type(exc).__name__)


def _read_fromisoformat(s: str) -> Reading:
    try:
        return _from_datetime(datetime.fromisoformat(s))
    except Exception as exc:
        return _fail(exc)


def _read_dateutil(s: str) -> Reading:
    from dateutil import parser
    from dateutil.tz import tzoffset

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dt = parser.parse(s, tzinfos=lambda name, offset: tzoffset(name, offset) if offset is not None else None)
            return _from_datetime(dt)
    except Exception as exc:
        return _fail(exc)


def _read_pandas(s: str) -> Reading:
    import pandas

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ts = pandas.to_datetime(s)
            if ts is pandas.NaT or pandas.isna(ts):
                return Reading(error="NaT")
            return _from_datetime(ts.to_pydatetime(warn=False))
    except Exception as exc:
        return _fail(exc)


def _python_library(name: str) -> tuple[Library, object | None]:
    if name == "fromisoformat":
        return Library(name, "ok", "Python " + platform.python_version()), _read_fromisoformat
    module, dist, reader = {
        "dateutil": ("dateutil.parser", "python-dateutil", _read_dateutil),
        "pandas": ("pandas", "pandas", _read_pandas),
    }[name]
    try:
        __import__(module)
    except Exception as exc:
        return Library(name, "skipped", reason="import failed: " + (error_text(exc) or type(exc).__name__)), None
    try:
        version = importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        version = "unknown"
    return Library(name, "ok", version), reader


# --- JavaScript parsers -----------------------------------------------------


def _ms_to_datetime(ms) -> datetime:
    return EPOCH + timedelta(milliseconds=ms)


def _run_node(node: str, strings: list[str], libs: list[str], paths: list[str], tz: str) -> dict:
    env = dict(os.environ)
    env["TZ"] = tz
    request = json.dumps({"strings": strings, "libs": libs, "paths": paths})
    proc = subprocess.run(
        [node, str(RUNNER)],
        input=request,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=NODE_TIMEOUT,
    )
    if proc.returncode != 0:
        raise RuntimeError(error_text(proc.stderr.strip()) or f"exit code {proc.returncode}")
    return json.loads(proc.stdout)


def _combine(first: dict, second: dict) -> Reading:
    """Combine one string's results from the UTC run and the Asia/Kathmandu run."""
    for run in (first, second):
        if "error" in run:
            return Reading(error=error_text(run["error"]))
    zone = "fixed" if first["ms"] == second["ms"] else "local"
    try:
        utc = _ms_to_datetime(first["ms"])
        return Reading(zone, utc)
    except OverflowError:
        return Reading(zone, utc_us=first["ms"] * 1000)


def _js_libraries(strings: list[str], names: list[str], paths: list[str]):
    node = shutil.which("node")
    if node is None:
        return [Library(n, "skipped", reason="node not found") for n in names], {}
    try:
        runs = [_run_node(node, strings, names, paths, tz) for tz in MACHINE_ZONES]
    except subprocess.TimeoutExpired:
        return [Library(n, "skipped", reason="node timed out") for n in names], {}
    except (OSError, RuntimeError, ValueError) as exc:
        reason = "node failed: " + (error_text(exc) or type(exc).__name__)
        return [Library(n, "skipped", reason=reason) for n in names], {}
    libraries, readings = [], {}
    for name in names:
        info = runs[0]["libraries"].get(name, {"reason": "no result from node"})
        if "reason" in info:
            libraries.append(Library(name, "skipped", reason=info["reason"]))
            continue
        libraries.append(Library(name, "ok", info["version"]))
        first, second = runs[0]["results"][name], runs[1]["results"][name]
        readings[name] = [_combine(a, b) for a, b in zip(first, second)]
    return libraries, readings


# --- all parsers ------------------------------------------------------------


def read_all(strings: list[str], names: list[str] | None = None, search_paths: list[str] | None = None):
    """Run the selected parsers on every string.

    Returns (libraries, readings): libraries in standard order, and
    readings[name] is a list of Reading, one per string, for available parsers.
    """
    wanted = [n for n in LIBRARIES if names is None or n in names]
    if search_paths is None:
        search_paths = default_search_paths()
    libraries: dict[str, Library] = {}
    readings: dict[str, list[Reading]] = {}
    for name in wanted:
        if name in PYTHON_LIBRARIES:
            lib, reader = _python_library(name)
            libraries[name] = lib
            if reader is not None:
                readings[name] = [reader(s) for s in strings]
    js = [n for n in wanted if n in JS_LIBRARIES]
    if js:
        js_libs, js_readings = _js_libraries(strings, js, search_paths)
        for lib in js_libs:
            libraries[lib.name] = lib
        readings.update(js_readings)
    return [libraries[n] for n in wanted], readings


# --- --install-js -----------------------------------------------------------


def install_command(npm: str = "npm") -> list[str]:
    return [npm, "install", "--prefix", str(cache_dir()), "--ignore-scripts", "--no-audit", "--no-fund", *JS_PACKAGES]


def install_js(log) -> tuple[bool, str]:
    """Install the Node libraries into the cache folder. Output goes to `log` (a text stream)."""
    display = install_command()
    log.write(" ".join(display) + "\n")
    log.flush()
    npm = shutil.which("npm")
    if npm is None:
        return False, "npm not found"
    try:
        cache_dir().mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            install_command(npm),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=NPM_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return False, f"npm timed out after {NPM_TIMEOUT} seconds"
    except OSError as exc:
        return False, "npm failed: " + (error_text(exc) or type(exc).__name__)
    if proc.stdout:
        log.write(proc.stdout if proc.stdout.endswith("\n") else proc.stdout + "\n")
    if proc.returncode != 0:
        return False, f"npm install failed (exit code {proc.returncode})"
    return True, ""
