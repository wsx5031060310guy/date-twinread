"""Read one column of a CSV file, and sum up its values by spelling."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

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


# --- day/month order of the whole column -------------------------------------


@dataclass
class OrderCount:
    """How many rows are of one class, and the first of them."""

    rows: int = 0
    example: str | None = None
    line: int | None = None


@dataclass
class DateFormat:
    """One way the column's dates are written, for datetime.strptime."""

    format: str
    whole_value: bool  # False if it covers the date but not the text after it
    rows: int = 0


ORDER_CLASSES = ("day_first", "month_first", "either", "same_date", "invalid")


@dataclass
class ColumnOrder:
    """Day/month evidence from every numeric date with the year last, whatever its spelling."""

    counts: dict[str, OrderCount] = field(default_factory=lambda: {name: OrderCount() for name in ORDER_CLASSES})
    other_rows: int = 0  # not blank and not written this way
    formats: list[DateFormat] = field(default_factory=list)  # only when the evidence points one way

    @property
    def counted_rows(self) -> int:
        return sum(c.rows for c in self.counts.values())

    @property
    def status(self) -> str:
        day, month = self.counts["day_first"].rows, self.counts["month_first"].rows
        if day and month:
            return "mixed"
        if day or month:
            return "day_first" if day else "month_first"
        return "undecided" if self.counts["either"].rows else "no_effect"

    @property
    def format(self) -> str | None:
        """The one format that reads every counted row that is a date, if there is one."""
        return self.formats[0].format if len(self.formats) == 1 and self.formats[0].whole_value else None


# \s also covers the narrow no-break space JavaScript puts before AM and PM
_ORDER_DATE = re.compile(
    r"(\s*)([0-9]{1,2})([-/.])([0-9]{1,2})\3([0-9]{4}|[0-9]{2})"
    r"(\s*|(?:,?\s+|,|T)[0-9]{1,2}(?:[:.h]?[0-9]{2}|\s*[AP]\.?M).*)", re.IGNORECASE | re.DOTALL)
_TIME = re.compile(
    r"([^0-9]+)[0-9]{1,2}(?:([:.])[0-9]{2}(?:(\2)[0-9]{2}([.,][0-9]{1,6})?)?)?(\s*)([AP]M)?"
    r"(?:(\s*)(Z|[+-][0-9]{2}:?[0-9]{2}))?(\s*)", re.IGNORECASE)


def _real_date(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _order_class(first: int, second: int, year: str) -> str:
    # two digits as in strptime's %y: 69 to 99 are in the 1900s
    number = int(year) if len(year) == 4 else int(year) + (1900 if int(year) >= 69 else 2000)
    day_first, month_first = _real_date(number, second, first), _real_date(number, first, second)
    if day_first and month_first:
        return "same_date" if first == second else "either"
    return "day_first" if day_first else "month_first" if month_first else "invalid"


def _time_format(text: str) -> str | None:
    """The strptime format of what follows a date, or None if it is not a plain time."""
    if not text.strip():
        return text and " "
    m = _TIME.fullmatch(text)
    if m is None:
        return None
    before, minute_mark, second_mark, fraction, gap, half, zone_gap, zone, after = m.groups()
    out = re.sub(r"\s+", " ", before) + ("%I" if half else "%H")
    if minute_mark:
        out += minute_mark + "%M"
    if second_mark:
        out += second_mark + "%S"
    if fraction:
        out += fraction[0] + "%f"
    out += gap and " "
    if half:
        out += "%p"
    if zone:
        out += (zone_gap and " ") + "%z"
    return out + (after and " ")


def _reads(value: str, format: str) -> bool:
    try:
        datetime.strptime(value, format)
    except ValueError:
        return False
    return True


def find_column_order(column: Column) -> ColumnOrder | None:
    """Sum up the day/month evidence of the whole column; None if it has no numeric date with the year last."""
    order = ColumnOrder()
    dates = []
    for value, tally in column.values.items():
        m = _ORDER_DATE.fullmatch(value)
        if m is None:
            order.other_rows += tally.rows
            continue
        name = _order_class(int(m[2]), int(m[4]), m[5])
        count = order.counts[name]
        if not count.rows:
            count.example, count.line = value, tally.lines[0]
        count.rows += tally.rows
        if name != "invalid":
            dates.append((value, m, tally.rows))
    if not order.counted_rows:
        return None
    if order.status in ("day_first", "month_first"):
        numbers = ("%d", "%m") if order.status == "day_first" else ("%m", "%d")
        formats: dict[tuple[str, bool], DateFormat] = {}
        for value, m, rows in dates:
            text = (m[1] and " ") + m[3].join((*numbers, "%Y" if len(m[5]) == 4 else "%y"))
            time = _time_format(m[6])
            whole = time is not None and (time == "" or _reads(value, text + time))
            key = (text + time if whole else text, whole)
            formats.setdefault(key, DateFormat(*key)).rows += rows
        order.formats = sorted(formats.values(), key=lambda f: -f.rows)
    return order
