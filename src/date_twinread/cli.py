"""Command line: argparse, text and JSON output, exit codes."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from . import __version__, libs
from .compare import LIBRARIES, NOTE_TEXT, InputResult, Reading, compare, note_text
from .csv_input import (LINES_SHOWN, ORDER_CLASSES, VALUE_LIMIT, Column, ColumnOrder, CsvError, RocYears,
                        Spelling, find_column_order, find_roc_years, group_by_spelling, parse_delimiter, read_column)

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
        epilog=("Provide at least one STRING, a nonempty --file, or --csv with --column, except when running --install-js alone. "
                "Time-only strings are unsupported. JS parsers are skipped when Node or their packages are missing; "
                "exit code 0 only means the parsers that ran agreed. See the skipped line."),
    )
    p.add_argument("strings", nargs="*", metavar="STRING", help="date strings to compare (optional with --file or --install-js)")
    p.add_argument("--file", metavar="PATH", help="read one string per line ('-' for stdin)")
    p.add_argument("--csv", metavar="PATH", help="check one column of a CSV file ('-' for stdin); needs --column")
    p.add_argument("--column", metavar="NAME", help="the --csv column's exact name, or its number with --no-header")
    p.add_argument("--no-header", action="store_true", help="the --csv file has no header line")
    p.add_argument("--delimiter", metavar="CHAR", help="the --csv field separator: one character, or tab (default: comma)")
    p.add_argument("--tz", metavar="NAME", help="IANA time zone to also show UTC times in")
    p.add_argument("--libs", metavar="LIST", help="case-sensitive, comma-separated parsers to run: " + ",".join(LIBRARIES))
    p.add_argument("--json", action="store_true", help="print JSON (summary.exit_code records the command's exit code)")
    p.add_argument("--install-js", action="store_true", help="install the Node libraries into the cache folder (needs npm)")
    p.add_argument("--version", action="version", version=f"date-twinread {__version__}")
    return p


# --- input -------------------------------------------------------------------


def read_text(path: str, option: str) -> str:
    try:
        if path == "-":
            data = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode("utf-8")
        else:
            with open(path, "rb") as f:
                data = f.read()
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError(f"cannot read {option} {path}: {exc}") from exc
    if text.startswith("﻿"):
        text = text[1:]
    return text


def read_lines(path: str) -> list[str]:
    text = read_text(path, "--file")
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line:
            lines.append(line)
    return lines


def read_csv(args) -> Column | None:
    """The --csv column, or None without --csv."""
    if args.csv is None:
        if args.column is not None or args.no_header or args.delimiter is not None:
            raise UsageError("--column, --no-header and --delimiter need --csv")
        return None
    if args.strings or args.file is not None:
        raise UsageError("--csv cannot be combined with STRING arguments or --file")
    if args.column is None:
        raise UsageError("--csv needs --column")
    try:
        delimiter = "," if args.delimiter is None else parse_delimiter(args.delimiter)
        column = read_column(read_text(args.csv, "--csv"), args.column, header=not args.no_header, delimiter=delimiter)
    except CsvError as exc:
        raise UsageError(f"--csv {args.csv}: {exc}") from exc
    for value, tally in column.values.items():
        if TIME_ONLY.fullmatch(value):
            raise UsageError(f"--csv {args.csv}: time without a date is not supported: {value!r} "
                             f"({line_list(tally.rows, tally.lines)})")
    return column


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


def group_lines(result: InputResult, tz, tz_name) -> list[str]:
    """The groups of a string that was read differently."""
    out = []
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
    return out


def note_lines(result: InputResult, hidden: str | None = None) -> list[str]:
    return [f"  note: {note_text(code, result.input)}" for code in result.notes if code != hidden]


def same_line(result: InputResult, tz, tz_name) -> str:
    reading = result.groups[0].reading
    return "     " + ("rejected by every parser" if reading.rejected else describe(reading, tz, tz_name))


def count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def line_list(rows: int, lines: list[int]) -> str:
    text = ("line " if rows == 1 else "lines ") + ", ".join(map(str, lines))
    return text + ", ..." if rows > LINES_SHOWN else text


def shown(value: str) -> str:
    """The value as is, or quoted and escaped if printing it would hide something."""
    return value if value.isprintable() and value == value.strip() else repr(value)


def mixed_order_text(spelling: Spelling) -> str:
    (day_first, day_line), (month_first, month_line) = spelling.mixed_order
    return (f"this column may mix day/month and month/day: the first number is over 12 in {shown(day_first)} "
            f"(line {day_line}), the second in {shown(month_first)} (line {month_line})")


def order_heading(order: ColumnOrder) -> str:
    if order.status == "mixed":
        return "WARNING, both orders are used, so no single format reads every row correctly"
    if order.status == "undecided":
        return "cannot be told from this column"
    if order.status == "no_effect":
        return "makes no difference in this column"
    text = f"probably {order.status.replace('_', ' ')} in every row"
    if order.format is not None:
        return f"{text}, strptime format {shown(order.format)}"
    ways = [f"{shown(f.format)}{'' if f.whole_value else ' and more text'} ({count(f.rows, 'row')})" for f in order.formats]
    return f"{text}, but no single format fits: {', '.join(ways)}"


def order_lines(order: ColumnOrder | None) -> list[str]:
    """The day/month order of the whole column, or nothing if it has no say."""
    if order is None:
        return []
    if order.status == "undecided" and order.counted_rows == 1 and order.other_rows:
        return []  # one stray date says nothing about the column; its own entry covers it
    if order.status in ("mixed", "undecided"):
        either = "; ask the data source which order these use"
    else:
        either = f"; {order.status.replace('_', ' ')} is inferred from the other rows"
    texts = {
        "day_first": "only day first works",
        "month_first": "only month first works",
        "either": "either order works",
        "same_date": "same date in either order",
        "invalid": "not a date in either order",
    }
    out = [f"day/month order: {order_heading(order)}"]
    for name in ORDER_CLASSES:
        c = order.counts[name]
        if c.rows:
            out.append(f"  {texts[name]}: {count(c.rows, 'row')}, first {shown(c.example)} (line {c.line})"
                       + (either if name == "either" else ""))
    if order.other_rows:
        out.append(f"  written another way, not counted here: {count(order.other_rows, 'row')}"
                   + ("; the format above does not read these" if order.format else ""))
    if any("%y" in f.format for f in order.formats):
        out.append("  two-digit years: the last number is taken as the year")
    return out + [""]


def roc_lines(roc: RocYears | None) -> list[str]:
    """The dates of the whole column that may have ROC years, or nothing without any."""
    if roc is None:
        return []
    heading = {"all": "every value looks like one", "most": "most values look like one",
               "some": "only some values look like one, not the column as a whole"}[roc.status]
    out = [f"possible ROC years: {heading} ({roc.found.rows} of {count(roc.column_rows, 'row')}, "
           f"{line_list(roc.found.rows, roc.found.lines)})", f"  {NOTE_TEXT['roc_year']}"]
    for e in roc.examples:
        out.append(f"  {shown(e.input)} (line {e.line}) would be {e.gregorian}"
                   + ("" if e.exists else ", which does not exist"))
    if roc.nonexistent.rows:
        e = roc.nonexistent_example
        out.append(f"  not a real date after conversion: {count(roc.nonexistent.rows, 'row')} "
                   f"({line_list(roc.nonexistent.rows, roc.nonexistent.lines)}), "
                   f"for example {shown(e.input)}: there is no {e.gregorian}")
    if roc.four_digit.rows:
        out.append(f"  WARNING, the column also has four-digit years: {count(roc.four_digit.rows, 'row')} "
                   f"({line_list(roc.four_digit.rows, roc.four_digit.lines)}), "
                   f"for example {shown(roc.four_digit_example)}; do not add 1911 to these")
    if roc.other.rows:
        out.append(f"  written another way: {count(roc.other.rows, 'row')} "
                   f"({line_list(roc.other.rows, roc.other.lines)})")
    if roc.python:
        out += ["  Python code to convert them; it raises ValueError for anything else:", "", *roc.python.splitlines()]
    return out + [""]


def csv_lines(column: Column, spellings: list[Spelling], order: ColumnOrder | None, roc: RocYears | None,
              tz, tz_name) -> list[str]:
    title = f"column {column.number}" if column.name is None else f"column {column.name!r}"
    line = f"{title}: {count(column.rows, 'row')}, {count(len(column.values), 'distinct value')}, {column.blank_rows} blank"
    if column.short_rows:
        line += f" ({column.short_rows} in rows with too few columns)"
    out = [line, "", *order_lines(order), *roc_lines(roc)]
    for s in spellings:
        if not s.outcomes:
            continue
        out.append(f"{'DIFF' if s.differ_rows else 'SAME'}  {shown(s.pattern)}  "
                   f"{s.differ_rows} of {count(s.rows, 'row')} read differently")
        for outcome in s.outcomes:
            result = outcome.result
            differ = result.status == "differ"
            out.append(f"  {'DIFF' if differ else 'SAME'}  {count(outcome.rows, 'row')} "
                       f"({line_list(outcome.rows, outcome.lines)}), for example {shown(result.input)}")
            lines = group_lines(result, tz, tz_name) if differ else [same_line(result, tz, tz_name)]
            lines += note_lines(result, hidden="roc_year")  # said once, for the whole column
            out += ["  " + text for text in lines]
        if s.skipped_values:
            out.append(f"  not compared: {count(s.skipped_values, 'distinct value')} in {count(s.skipped_rows, 'row')}")
        if s.mixed_order:
            out.append(f"  hint: {mixed_order_text(s)}")
        out.append("")
    unread = [s for s in spellings if not s.outcomes]
    if unread:
        out += [f"not compared: {count(len(unread), 'more spelling')} in {count(sum(s.rows for s in unread), 'row')}, "
                f"for example {shown(unread[0].example)} ({line_list(unread[0].rows, unread[0].lines)})"]
        out += [f"  hint: {mixed_order_text(s)}" for s in unread if s.mixed_order]
        out.append("")
    out.append(f"{sum(s.differ_rows for s in spellings)} of {count(column.rows, 'row')} read differently.")
    skipped = sum(s.skipped_values for s in spellings)
    if skipped:
        out.append(f"Only the first {VALUE_LIMIT} distinct values were compared: {count(skipped, 'distinct value')} "
                   f"in {count(sum(s.skipped_rows for s in spellings), 'row')} skipped.")
    return out


def render_text(libraries, results: list[InputResult] | None, tz, tz_name,
                column: Column | None = None, spellings: list[Spelling] | None = None,
                order: ColumnOrder | None = None, roc: RocYears | None = None) -> str:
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
    if column is not None:
        return "\n".join(out + csv_lines(column, spellings, order, roc, tz, tz_name)) + "\n"
    for result in results:
        if result.status == "same":
            out.append(f"SAME  {result.input}")
            out.append(same_line(result, tz, tz_name))
        else:
            out.append(f"DIFF  {result.input}  {len(result.groups)} different readings")
            out += group_lines(result, tz, tz_name)
        out += note_lines(result)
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


def result_json(result: InputResult, tz) -> dict:
    return {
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


def order_json(order: ColumnOrder | None) -> dict | None:
    if order is None:
        return None
    return {
        "status": order.status,
        "counted_rows": order.counted_rows,
        "other_rows": order.other_rows,
        **{name: asdict(order.counts[name]) for name in ORDER_CLASSES},
        "format": order.format,
        "formats": [asdict(f) for f in order.formats],
    }


def roc_json(roc: RocYears) -> dict:
    return {
        "status": roc.status,
        "text": NOTE_TEXT["roc_year"],
        **asdict(roc.found),
        "examples": [asdict(e) for e in roc.examples],
        "nonexistent": {**asdict(roc.nonexistent),
                        "example": roc.nonexistent_example.input if roc.nonexistent_example else None},
        "four_digit_year": {**asdict(roc.four_digit), "example": roc.four_digit_example},
        "other": asdict(roc.other),
        "python": roc.python,
    }


def csv_json(column: Column, spellings: list[Spelling], order: ColumnOrder | None, roc: RocYears | None,
             compared: bool, tz) -> dict:
    """The csv block. Without a comparison, differ_rows is null: 0 would look like a result."""
    skipped = sum(s.skipped_values for s in spellings)
    return {
        "column": column.name,
        "column_number": column.number,
        "rows": column.rows,
        "distinct_values": len(column.values),
        "blank_rows": column.blank_rows,
        "short_rows": column.short_rows,
        "skipped_values": skipped,
        "skipped_rows": sum(s.skipped_rows for s in spellings),
        "differ_rows": sum(s.differ_rows for s in spellings) if compared else None,
        "column_order": order_json(order),
        "groups": [
            {
                "pattern": s.pattern,
                "example": s.example,
                "rows": s.rows,
                "distinct_values": s.distinct_values,
                "lines": s.lines,
                "differ_rows": s.differ_rows if compared else None,
                "skipped_values": s.skipped_values,
                "skipped_rows": s.skipped_rows,
                "hints": [{"code": "mixed_order", "text": mixed_order_text(s)}] if s.mixed_order else [],
                "outcomes": [
                    {"rows": o.rows, "lines": o.lines, "example": result_json(o.result, tz)} for o in s.outcomes
                ],
            }
            for s in spellings
        ],
        # only when there is something to say: other reports stay as they were
        **({"roc_year": roc_json(roc)} if roc else {}),
    }


def render_json(libraries, results: list[InputResult] | None, strings, tz, tz_name, exit_code: int,
                csv_block: dict | None = None) -> str:
    inputs = [result_json(result, tz) for result in results or []]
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
    if csv_block is not None:
        doc["csv"] = csv_block
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


# --- main ------------------------------------------------------------------------


def run(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        names = parse_libs(args.libs)
        tz = parse_tz(args.tz)
        column = read_csv(args)
        strings = list(args.strings) if column is None else list(column.values)[:VALUE_LIMIT]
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
    elif column is not None and len(column.values) > len(strings):
        exit_code = EXIT_TOO_FEW  # some values were skipped, so agreement is not known
    else:
        exit_code = EXIT_SAME

    spellings = order = roc = None
    if column is not None:
        order = find_column_order(column)
        roc = find_roc_years(column)
        spellings = group_by_spelling(column, {r.input: r for r in results or []})

    if args.json:
        csv_block = None if column is None else csv_json(column, spellings, order, roc, results is not None, tz)
        output = render_json(libraries, results, strings, tz, args.tz, exit_code, csv_block)
    else:
        output = render_text(libraries, results, tz, args.tz, column, spellings, order, roc)
    sys.stdout.write(output.encode("utf-8", "backslashreplace").decode("utf-8"))

    return exit_code


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
