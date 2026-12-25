"""Read one column of a CSV file, and sum up its values by spelling."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from .compare import InputResult

VALUE_LIMIT = 2000  # distinct values compared in one run
LINES_SHOWN = 5
FIELD_LIMIT = 2**31 - 1  # the largest csv.field_size_limit that also fits a C long on Windows


class CsvError(ValueError):
    """The column cannot be read; the message says why."""


@dataclass
class Tally:
    """How many rows hold something, and the first few lines they start on."""

    rows: int = 0
    lines: list[int] = field(default_factory=list)

    def add(self, rows: int, lines: list[int]) -> None:
        self.rows += rows
        self.lines = sorted(self.lines + lines)[:LINES_SHOWN]


@dataclass
class Column:
    name: str | None  # None with --no-header
    number: int  # counted from 1
    rows: int = 0  # data rows, blank values included
    blank_rows: int = 0
    short_rows: int = 0  # blank because the row ends before this column
    values: dict[str, Tally] = field(default_factory=dict)  # distinct values, in order of appearance


def parse_delimiter(value: str) -> str:
    if value == "tab":
        return "\t"
    if len(value) != 1 or value in '"\r\n':
        raise CsvError(f"--delimiter must be one character other than a quote or a line break, or the word tab: {value!r}")
    return value


def _records(text: str, delimiter: str):
    """Yield (line, fields): the file line each record starts on. Empty lines are not records."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    old_limit = csv.field_size_limit(FIELD_LIMIT)
    line = 1
    try:
        for fields in reader:
            if fields:
                yield line, fields
            line = reader.line_num + 1
    except csv.Error as exc:
        raise CsvError(f"not valid CSV in the record that starts on line {line}: {exc}") from exc
    finally:
        csv.field_size_limit(old_limit)


def _column_number(column: str) -> int:
    if not re.fullmatch(r"[0-9]{1,9}", column) or int(column) == 0:
        raise CsvError(f"with --no-header, --column must be a column number, counted from 1: {column!r}")
    return int(column)


def _find_column(header: list[str], name: str) -> int:
    found = [i for i, title in enumerate(header, 1) if title == name]
    if len(found) == 1:
        return found[0]
    if found:
        raise CsvError(f"column name {name!r} is used more than once (columns {', '.join(map(str, found))}): "
                       "rename the one to check")
    message = f"no column named {name!r} (columns: {', '.join(map(repr, header))})"
    if re.fullmatch(r"[0-9]+", name):
        message += "; column numbers need --no-header"
    raise CsvError(message)


def read_column(text: str, column: str, *, header: bool = True, delimiter: str = ",") -> Column:
    """Collect the distinct values of one column, with the rows and lines each is found on."""
    records = _records(text, delimiter)
    if header:
        first = next(records, None)
        if first is None:
            raise CsvError("the file is empty: no header line")
        result = Column(column, _find_column(first[1], column))
    else:
        result = Column(None, _column_number(column))
    widest = 0
    for line, fields in records:
        result.rows += 1
        widest = max(widest, len(fields))
        short = len(fields) < result.number
        value = "" if short else fields[result.number - 1]
        if not value.strip():
            result.blank_rows += 1
            result.short_rows += short
            continue
        result.values.setdefault(value, Tally()).add(1, [line])
    if not result.rows:
        raise CsvError("no data rows")
    if not header and widest < result.number:
        raise CsvError(f"there is no column {result.number}: the longest row has {widest} column(s)")
    if not result.values:
        message = f"column {column!r} has no values: all {result.rows} data row(s) are blank"
        if result.short_rows:
            message += f" ({result.short_rows} because the row has too few columns)"
        raise CsvError(message)
    return result


# --- spellings ---------------------------------------------------------------


@dataclass
class Outcome(Tally):
    """The values of one spelling that the parsers split over in the same way."""

    result: InputResult | None = None  # of the first such value, the example


@dataclass
class Spelling(Tally):
    pattern: str = ""
    example: str = ""
    distinct_values: int = 0
    differ_rows: int = 0
    skipped_values: int = 0
    skipped_rows: int = 0
    outcomes: list[Outcome] = field(default_factory=list)
    # when the column may mix day/month and month/day: (value, line) for each order
    mixed_order: tuple[tuple[str, int], tuple[str, int]] | None = None


def pattern_of(value: str) -> str:
    """The spelling of a value: 03/08/2026 is 99/99/9999, and 8 Mar 2026 is 9 AAA 9999."""
    return re.sub(r"[A-Za-z]", "A", re.sub(r"[0-9]", "9", value))


_YEAR_LAST = re.compile(r"\s*(\d{1,2})([-/.])(\d{1,2})\2(?:\d{4}|\d{2})(?!\d)", re.ASCII)


def _only_order(value: str) -> int | None:
    """0 if only the first number can be the day, 1 if only the second can, None if unknown."""
    if m := _YEAR_LAST.match(value):
        first, second = int(m[1]), int(m[3])
        if 12 < first <= 31 and 1 <= second <= 12:
            return 0
        if 12 < second <= 31 and 1 <= first <= 12:
            return 1
    return None


def _signature(result: InputResult):
    """Equal for two values when the example of one also describes how the parsers split over the other."""
    return result.status, tuple(result.notes), tuple(
        (tuple(g.libraries), g.kind, g.reading.zone) for g in result.groups)


def group_by_spelling(column: Column, results: dict[str, InputResult]) -> list[Spelling]:
    """Sum up every compared value by spelling; values without a result count as skipped."""
    spellings: dict[str, Spelling] = {}
    outcomes: dict[tuple, Outcome] = {}
    orders: dict[str, dict[int, tuple[str, int]]] = {}
    for value, tally in column.values.items():
        pattern = pattern_of(value)
        spelling = spellings.setdefault(pattern, Spelling(pattern=pattern, example=value))
        spelling.add(tally.rows, tally.lines)
        spelling.distinct_values += 1
        if (order := _only_order(value)) is not None:
            orders.setdefault(pattern, {}).setdefault(order, (value, tally.lines[0]))
        result = results.get(value)
        if result is None:
            spelling.skipped_values += 1
            spelling.skipped_rows += tally.rows
            continue
        if result.status == "differ":
            spelling.differ_rows += tally.rows
        key = (pattern, _signature(result))
        if key not in outcomes:
            outcomes[key] = Outcome(result=result)
            spelling.outcomes.append(outcomes[key])
        outcomes[key].add(tally.rows, tally.lines)
    for pattern, found in orders.items():
        if len(found) == 2:
            spellings[pattern].mixed_order = (found[0], found[1])
    for spelling in spellings.values():
        spelling.outcomes.sort(key=lambda o: (o.result.status != "differ", -o.rows))
    return sorted(spellings.values(), key=lambda s: (not s.differ_rows, -s.rows))
