"""Command line: argparse, text and JSON output, exit codes."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from . import __version__, libs
from .compare import LIBRARIES, InputResult, Reading, compare, note_text

EXIT_SAME, EXIT_DIFFER, EXIT_TOO_FEW, EXIT_USAGE = 0, 1, 2, 3
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
TIME_ONLY = re.compile(
    r"\s*T?\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?"
    r"(?:\s*(?:AM|PM|Z|[+-]\d{2}(?::?\d{2})?|UTC|GMT))?\s*",
    re.IGNORECASE | re.ASCII,
)


class UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="date-twinread",
        description="Parse date strings with Python and JavaScript parsers and list where they disagree.",
        epilog=("Provide at least one STRING or a nonempty --file, except when running --install-js alone. "
                "Time-only strings are unsupported. JS parsers are skipped when Node or their packages are missing; "
                "exit code 0 only means the parsers that ran agreed. See the skipped line."),
    )
    p.add_argument("strings", nargs="*", metavar="STRING", help="date strings to compare (optional with --file or --install-js)")
    p.add_argument("--file", metavar="PATH", help="read one string per line ('-' for stdin)")
    p.add_argument("--tz", metavar="NAME", help="IANA time zone to also show UTC times in")
    p.add_argument("--libs", metavar="LIST", help="case-sensitive, comma-separated parsers to run: " + ",".join(LIBRARIES))
    p.add_argument("--json", action="store_true", help="print JSON (summary.exit_code records the command's exit code)")
    p.add_argument("--install-js", action="store_true", help="install the Node libraries into the cache folder (needs npm)")
    p.add_argument("--version", action="version", version=f"date-twinread {__version__}")
    return p


# --- input -------------------------------------------------------------------


def read_lines(path: str) -> list[str]:
    try:
        if path == "-":
            data = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode("utf-8")
        else:
            with open(path, "rb") as f:
                data = f.read()
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError(f"cannot read --file {path}: {exc}") from exc
    if text.startswith("﻿"):
        text = text[1:]
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line:
            lines.append(line)
    return lines


def parse_libs(value: str | None) -> list[str] | None:
    if value is None:
        return None
    names = [n.strip() for n in value.split(",") if n.strip()]
    unknown = [n for n in names if n not in LIBRARIES]
    if unknown:
        raise UsageError(f"unknown parser in --libs: {', '.join(unknown)} (known: {', '.join(LIBRARIES)})")
    if not names:
        raise UsageError("--libs is empty")
    return names


def parse_tz(value: str | None) -> ZoneInfo | None:
    if value is None:
        return None
    if value not in available_timezones():
        raise UsageError(f"unknown time zone: {value}")
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise UsageError(f"unknown time zone: {value}") from exc


# --- formatting ----------------------------------------------------------------


def format_time(dt: datetime) -> str:
    text = f"{WEEKDAYS[dt.weekday()]} {dt.year:04d}-{dt.month:02d}-{dt.day:02d} {dt.hour:02d}:{dt.minute:02d}"
    if dt.second or dt.microsecond:
        text += f":{dt.second:02d}"
    if dt.microsecond:
        text += "." + f"{dt.microsecond:06d}".rstrip("0")
    return text


def format_offset(dt: datetime) -> str:
    offset = dt.utcoffset()
    seconds = int(offset.total_seconds())
    sign = "-" if seconds < 0 else "+"
    seconds = abs(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    text = f"{sign}{hours:02d}:{minutes:02d}"
    return text + f":{secs:02d}" if secs else text


def in_tz(reading: Reading, tz: ZoneInfo | None) -> datetime | None:
    if tz is None or reading.rejected or reading.zone != "fixed":
        return None
    try:
        if reading.value is not None:
            return reading.value.replace(tzinfo=timezone.utc).astimezone(tz)
        if reading.utc_us is None:
            return None
        edge = datetime.min if reading.utc_us < 0 else datetime.max
        offset = edge.replace(tzinfo=tz).utcoffset()
        if offset is None:
            return None
        offset_us = (offset.days * 86400 + offset.seconds) * 1_000_000 + offset.microseconds
        local = (datetime(1970, 1, 1) + timedelta(microseconds=reading.utc_us + offset_us)).replace(tzinfo=tz)
        return local if local.utcoffset() == offset else None
    except (OverflowError, ValueError):
        return None


def describe(reading: Reading, tz: ZoneInfo | None, tz_name: str | None) -> str:
    if reading.value is None:
        kind = "UTC time" if reading.zone == "fixed" else "time"
        if reading.utc_us is None:
            return f"accepted; {kind} is outside Python datetime range and cannot be displayed"
        text = f"accepted; {kind} is outside Python datetime range (epoch microseconds: {reading.utc_us})"
        local = in_tz(reading, tz)
        if local is not None:
            text += f" = {format_time(local)}{format_offset(local)} {tz_name}"
        return text
    when = format_time(reading.value)
    if reading.zone == "fixed":
        text = f"{when} UTC"
        local = in_tz(reading, tz)
        if local is not None:
            text += f" = {format_time(local)}{format_offset(local)} {tz_name}"
        return text
    if reading.zone == "local":
        return f"{when}, machine local time"
    return f"{when}, no time zone"


def library_label(lib: libs.Library) -> str:
    if lib.name in ("fromisoformat", "Date"):
        return f"{lib.name} ({lib.version})"
    return f"{lib.name} {lib.version}"


def render_text(libraries, results: list[InputResult] | None, tz, tz_name) -> str:
    out = []
    head = f"date-twinread {__version__}"
    if tz_name:
        head += f"  UTC times also shown in {tz_name}"
    out.append(head)
    ok = [lib for lib in libraries if lib.status == "ok"]
    skipped = [lib for lib in libraries if lib.status != "ok"]
    out.append("read by: " + (", ".join(library_label(lib) for lib in ok) or "none"))
    out.append("skipped: " + (", ".join(f"{lib.name} ({lib.reason})" for lib in skipped) or "none"))
    out.append("")
    if results is None:
        out.append(f"{len(ok)} parser(s) available; at least 2 are needed to compare.")
        return "\n".join(out) + "\n"
    for result in results:
        if result.status == "same":
            out.append(f"SAME  {result.input}")
            group = result.groups[0]
            if group.reading.rejected:
                out.append("     rejected by every parser")
            else:
                out.append("     " + describe(group.reading, tz, tz_name))
        else:
            out.append(f"DIFF  {result.input}  {len(result.groups)} different readings")
            for group in result.groups:
                line = f"  {group.label}  {', '.join(group.libraries)}"
                if group.kind:
                    line += f"  -- {group.kind_text}"
                out.append(line)
                if group.reading.rejected:
                    for name in group.libraries:
                        out.append(f"     {name}: {group.errors[name]}")
                else:
                    out.append("     " + describe(group.reading, tz, tz_name))
            for code in result.notes:
                out.append(f"  note: {note_text(code, result.input)}")
        out.append("")
    differ = sum(r.status == "differ" for r in results)
    out.append(f"{differ} of {len(results)} inputs read differently.")
    return "\n".join(out) + "\n"


def reading_json(reading: Reading, tz) -> dict | None:
    if reading.rejected:
        return None
    if reading.value is None:
        kind = "UTC time" if reading.zone == "fixed" else "time"
        message = f"{kind} is outside Python datetime range"
        if reading.utc_us is not None:
            message += f" (epoch microseconds: {reading.utc_us})"
        local = in_tz(reading, tz)
        return {"zone": reading.zone, "value": None, "in_tz": local.isoformat() if local else None,
                "display_error": message}
    if reading.zone == "fixed":
        value = reading.value.replace(tzinfo=timezone.utc).isoformat()
    else:
        value = reading.value.isoformat()
    local = in_tz(reading, tz)
    return {"zone": reading.zone, "value": value, "in_tz": local.isoformat() if local else None}


def render_json(libraries, results: list[InputResult] | None, strings, tz, tz_name, exit_code: int) -> str:
    inputs = []
    for result in results or []:
        inputs.append(
            {
                "input": result.input,
                "status": result.status,
                "notes": [{"code": c, "text": note_text(c, result.input)} for c in result.notes],
                "groups": [
                    {
                        "label": g.label,
                        "libraries": g.libraries,
                        "kind": g.kind,
                        "kind_text": g.kind_text,
                        "reading": reading_json(g.reading, tz),
                        "errors": dict(g.errors),
                    }
                    for g in result.groups
                ],
            }
        )
    doc = {
        "tool": "date-twinread",
        "version": __version__,
        "tz": tz_name,
        "libraries": [
            {"name": lib.name, "status": lib.status, "version": lib.version, "reason": lib.reason}
            for lib in libraries
        ],
        "inputs": inputs,
        "summary": {
            "inputs": len(strings),
            "differ": sum(r.status == "differ" for r in results or []),
            "exit_code": exit_code,
        },
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


# --- main ------------------------------------------------------------------------


def run(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        names = parse_libs(args.libs)
        tz = parse_tz(args.tz)
        strings = list(args.strings)
        if args.file is not None:
            strings += read_lines(args.file)
        if not strings and not args.install_js:
            raise UsageError("no date strings given (pass STRING arguments or --file)")
        for value in strings:
            if TIME_ONLY.fullmatch(value):
                raise UsageError(f"time without a date is not supported: {value!r}")
    except UsageError as exc:
        print(f"date-twinread: error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.install_js:
        ok, message = libs.install_js(sys.stderr)
        if not ok:
            print(f"date-twinread: error: --install-js failed: {message}", file=sys.stderr)
            return EXIT_USAGE
        if not strings:
            return EXIT_SAME

    libraries, readings = libs.read_all(strings, names)
    available = [lib.name for lib in libraries if lib.status == "ok"]
    results = None
    if len(available) >= 2:
        results = [compare(s, {n: readings[n][i] for n in available}) for i, s in enumerate(strings)]

    if results is None:
        exit_code = EXIT_TOO_FEW
    elif any(r.status == "differ" for r in results):
        exit_code = EXIT_DIFFER
    else:
        exit_code = EXIT_SAME

    if args.json:
        output = render_json(libraries, results, strings, tz, args.tz, exit_code)
    else:
        output = render_text(libraries, results, tz, args.tz)
    sys.stdout.write(output.encode("utf-8", "backslashreplace").decode("utf-8"))

    return exit_code


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
