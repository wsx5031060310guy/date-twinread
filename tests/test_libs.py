"""Every case in expected.json, every parser: zone and value, or rejection."""

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pytest

from date_twinread import libs
from date_twinread.compare import JS_LIBRARIES, LIBRARIES

TESTS_DIR = Path(__file__).parent
EXPECTED = json.loads((TESTS_DIR / "expected.json").read_text(encoding="utf-8"))
CASES = EXPECTED["cases"]
STRINGS = [case["input"] for case in CASES]


def skip_or_fail(reason):
    # On CI every library is installed, so a skip means the search path is broken.
    if os.environ.get("CI"):
        pytest.fail(f"CI is set, so this is a failure, not a skip: {reason}")
    pytest.skip(reason)


@pytest.fixture(scope="module")
def results():
    libraries, readings = libs.read_all(STRINGS, search_paths=[str(TESTS_DIR)])
    return {lib.name: lib for lib in libraries}, readings


def test_library_order_and_python_versions(results):
    libraries, _ = results
    assert list(libraries) == LIBRARIES
    assert libraries["fromisoformat"].version.startswith("Python 3.")
    assert libraries["dateutil"].version == EXPECTED["versions"]["python-dateutil"]
    assert libraries["pandas"].version == EXPECTED["versions"]["pandas"]


@pytest.mark.parametrize("name", JS_LIBRARIES[1:])
def test_js_library_versions(results, name):
    libraries, _ = results
    if libraries[name].status != "ok":
        skip_or_fail(f"{name}: {libraries[name].reason}")
    assert libraries[name].version == EXPECTED["versions"][name]


@pytest.mark.parametrize("name", LIBRARIES)
@pytest.mark.parametrize("index", range(len(CASES)), ids=STRINGS)
def test_reading_matches_expected(results, name, index):
    libraries, readings = results
    if libraries[name].status != "ok":
        skip_or_fail(f"{name}: {libraries[name].reason}")
    expected = CASES[index]["readings"][name]
    got = readings[name][index]
    if sys.version_info >= (3, 14) and name == "fromisoformat" and STRINGS[index] == "2026-03-08T24:00:00Z":
        expected = {"zone": "fixed", "value": "2026-03-09T00:00:00"}
    if expected.get("rejects"):
        assert got.rejected, f"{name} should reject {STRINGS[index]!r}, got {got}"
        assert got.error, "a rejection carries a message"
        assert len(got.error) <= 200 and "\n" not in got.error
    else:
        assert not got.rejected, f"{name} rejected {STRINGS[index]!r}: {got.error}"
        assert got.zone == expected["zone"]
        assert got.value == datetime.fromisoformat(expected["value"])


def test_error_messages():
    _, readings = libs.read_all(["2026-13-01", "not a date"], ["pandas", "Date", "luxon"], [str(TESTS_DIR)])
    if "luxon" not in readings or "Date" not in readings:
        skip_or_fail("node or luxon not available")
    assert readings["Date"][0].error == "Invalid Date"
    assert readings["luxon"][1].error.startswith("unparsable: ")
    assert readings["pandas"][0].error.startswith("month must be in 1..12")


def test_combine_rejects_error_from_second_time_zone_run():
    reading = libs._combine({"ms": 0}, {"error": "second run failed"})
    assert reading.rejected
    assert reading.error == "second run failed"


def test_node_not_found(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    libraries, readings = libs.read_all(["2026-03-08"], search_paths=[str(TESTS_DIR)])
    js = [lib for lib in libraries if lib.name in JS_LIBRARIES]
    assert [(lib.status, lib.reason) for lib in js] == [("skipped", "node not found")] * 4
    assert set(readings) == {"fromisoformat", "dateutil", "pandas"}


def test_library_not_installed(tmp_path):
    if shutil.which("node") is None:
        skip_or_fail("node not found")
    libraries, readings = libs.read_all(["2026-03-08"], ["Date", "dayjs"], [str(tmp_path)])
    assert libraries[0].status == "ok"
    assert libraries[1].status == "skipped"
    assert libraries[1].reason == (
        "not installed (run date-twinread --install-js, or run from a project that has it)"
    )
    assert list(readings) == ["Date"]


def test_node_timeout(monkeypatch):
    if shutil.which("node") is None:
        skip_or_fail("node not found")

    def fake_run(*args, **kwargs):
        raise libs.subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))

    monkeypatch.setattr(libs.subprocess, "run", fake_run)
    libraries, _ = libs.read_all(["2026-03-08"], ["fromisoformat", "Date", "luxon"], [str(TESTS_DIR)])
    assert [(lib.name, lib.status, lib.reason) for lib in libraries] == [
        ("fromisoformat", "ok", None),
        ("Date", "skipped", "node timed out"),
        ("luxon", "skipped", "node timed out"),
    ]


def test_cache_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert libs.cache_dir() == tmp_path / "date-twinread" / "node"
    monkeypatch.delenv("XDG_CACHE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert libs.cache_dir() == tmp_path / "home" / ".cache" / "date-twinread" / "node"


def test_install_command(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert libs.install_command() == [
        "npm", "install", "--prefix", str(tmp_path / "date-twinread" / "node"),
        "--ignore-scripts", "--no-audit", "--no-fund",
        "dayjs@1.11.23", "luxon@3.7.2", "date-fns@4.4.0",
    ]
