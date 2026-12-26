"""Readings, grouping, difference kinds and notes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

LIBRARIES = ["fromisoformat", "dateutil", "pandas", "Date", "dayjs", "luxon", "date-fns"]
PYTHON_LIBRARIES = LIBRARIES[:3]
JS_LIBRARIES = LIBRARIES[3:]

ZONES = ("fixed", "local", "none")


@dataclass(frozen=True)
class Reading:
    """One parser's reading of one string: a zone and a naive value, or an error."""

    zone: str | None = None
    value: datetime | None = None
    error: str | None = None
    utc_us: int | None = None  # accepted moment outside Python datetime's range

    @property
    def rejected(self) -> bool:
        return self.error is not None

    def key(self):
        if self.rejected:
            return ("rejected",)
        return (self.zone, self.utc_us if self.utc_us is not None else self.value)


def rejected(message: str) -> Reading:
    return Reading(error=error_text(message))


def error_text(message) -> str:
    text = str(message) if message is not None else ""
    lines = text.splitlines()
    first = lines[0] if lines else ""
    return first[:200]


KIND_TEXT = {
    "rejects": "rejects it",
    "accepts": "accepts it where A rejects",
    "precision": "same time, but only to the millisecond",
    "zone_assumption": "same clock time, different time zone",
    "different_time": "reads a different date or time",
}

NOTE_TEXT = {
    "date_only": "date only: some parsers read it as UTC midnight, others as local midnight or with no time zone",
    "no_offset": "no UTC offset: each parser picks UTC, the machine's time zone, or none",
    "ambiguous_zone": "a time zone abbreviation is not a UTC offset: some parsers drop it, some assume one of its "
                      "meanings, others reject the string",
    "ordinal_date": "ISO 8601 ordinal date, a year and the day of that year (2026-060 is March 1): some parsers "
                    "reject it, others read the digits as a month and a day",
    "nonexistent_date": "this date does not exist: some parsers roll it over into another date instead of rejecting it",
    "hour_24": "24:00 is the end of the day in ISO 8601: some parsers read it as the next midnight, others reject it",
    "weekday_mismatch": "the weekday does not match the date: parsers that accept the string ignore the weekday "
                        "instead of rejecting it",
    "leap_second": "second 60 is a leap second: most parsers reject it, others roll it over into the next minute "
                   "or drop it",
    "sub_millisecond": "more than 3 fractional digits: JavaScript keeps milliseconds only",
    "rounded_up": "a parser rounds the fraction up instead of dropping the extra digits: the reading can move to "
                  "the next second, or even the next day",
    "slash_date": "slash dates are ambiguous: month/day in the US, day/month in most other places",
    "day_first_date": "the first number is over 12, so only day/month works: some parsers read it that way, "
                      "others expect month/day and reject it",
    "two_digit_year": "two-digit year: parsers can disagree on the century (1969 or 2069) "
                      "and on which number is the year",
    "early_year": "year 0 to 99 written with four digits: some parsers add 1900 or 2000 to it",
    "year_zero": "year 0 is 1 BC in ISO 8601, but Python's datetime starts at year 1: "
                 "the Python parsers here reject it",
    "expanded_year": "a year with more than four digits: the Python parsers here reject it, and ISO 8601 and "
                     "JavaScript write it with a sign and six digits (+010000-01-01T00:00:00Z)",
    "lowercase_tz": "lowercase t or z: some parsers only accept upper case and reject the string, and pandas drops "
                    "a lowercase z instead of reading it as UTC",
    "unix_timestamp": "10 or 13 digits look like a Unix timestamp, but no parser here reads a string as one: "
                      "convert it to a number first",
    "basic_format": "ISO 8601 basic format, written without - and : separators: some parsers only read the extended "
                    "format (2026-03-08T10:00:00Z) and reject this one",
    "roc_year": "this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year "
                "minus 1911",
}
NEGATIVE_TIMESTAMP_TEXT = ("a minus sign and digits can be a Unix timestamp before 1970, but no parser here reads "
                           "a string as one: convert it to a number first")
ZONE_MEANINGS = {
    "CST": "UTC-06:00 in North America, UTC+08:00 in China or UTC-05:00 in Cuba",
    "IST": "UTC+05:30 in India, UTC+01:00 in Ireland or UTC+02:00 in Israel",
}


@dataclass
class Group:
    label: str
    libraries: list[str]
    reading: Reading
    kind: str | None = None
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def kind_text(self) -> str | None:
        return KIND_TEXT[self.kind] if self.kind else None


@dataclass
class InputResult:
    input: str
    status: str  # "same" or "differ"
    groups: list[Group]
    notes: list[str]  # note codes


def _milliseconds(reading: Reading) -> int:
    """An accepted reading's clock value in whole milliseconds since 1970, extra digits dropped."""
    if reading.utc_us is not None:
        return reading.utc_us // 1000
    return (reading.value - datetime(1970, 1, 1)) // timedelta(milliseconds=1)


def difference_kind(a: Reading, x: Reading) -> str:
    if x.rejected:
        return "rejects"
    if a.rejected:
        return "accepts"
    same_ms = _milliseconds(a) == _milliseconds(x)
    if a.zone == x.zone and same_ms:
        return "precision"
    if a.zone != x.zone and same_ms:
        return "zone_assumption"
    return "different_time"


def group_readings(readings: dict[str, Reading]) -> list[Group]:
    """Group parsers whose readings match; order and label the groups."""
    buckets: dict[tuple, list[str]] = {}
    for name in sorted(readings, key=_order):
        buckets.setdefault(readings[name].key(), []).append(name)
    ordered = sorted(buckets.values(), key=lambda names: (-len(names), _order(names[0])))
    groups = []
    for index, names in enumerate(ordered):
        reading = readings[names[0]]
        errors = {n: readings[n].error for n in names} if reading.rejected else {}
        groups.append(Group(label=_label(index), libraries=names, reading=reading, errors=errors))
    for group in groups[1:]:
        group.kind = difference_kind(groups[0].reading, group.reading)
    return groups


def _order(name: str) -> int:
    return LIBRARIES.index(name) if name in LIBRARIES else len(LIBRARIES)


def _label(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


# four digits, or the ISO 8601 expanded form for years outside 0-9999: +010000
_YEAR = r"(?:[+-]\d{6}|\d{4})"
_ORDINAL_DAY = r"(?:00[1-9]|0[1-9]\d|[12]\d\d|3[0-5]\d|36[0-6])"
_WEEK = rf"{_YEAR}(?:-W\d{{2}}(?:-\d)?|W\d{{2}}\d?)"
# an ISO 8601 calendar, ordinal or week date: 2026-03-08, 20260308, 2026-067, 2026067, 2026-W10-7, 2026W107, 2026-W10
_ISO_DATE = rf"(?:{_YEAR}(?:-\d{{2}}-\d{{2}}|\d{{4}}|-\d{{3}}|{_ORDINAL_DAY})|{_WEEK})"
_DATE_ONLY = re.compile(rf"{_YEAR}-\d{{2}}-\d{{2}}|{_WEEK}", re.ASCII)
# a clock time, but not the "05:00" of an offset
_TIME = re.compile(r"(?<![+-])(?<![+-]\d)\d{1,2}:\d{2}", re.ASCII)
# ISO 8601 times without a colon: 20260308T000000, 2026-03-08T00
_ISO_TIME_NO_COLON = re.compile(
    _ISO_DATE + r"[Tt ]\d{2}(?:\d{2}(?:\d{2}(?:[.,]\d+)?)?)?", re.ASCII)
_ZONE_END = re.compile(r"(?:[Zz]|(?i: UTC| GMT))\Z", re.ASCII)
# An offset directly after a clock time. Text may follow it, but "00:00 -08-03-2026" is a date, not an offset.
_OFFSET_AFTER_TIME = re.compile(
    r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\s*(?:[AP]M\s*)?"
    r"(?:(?:Z|UTC|GMT)\b|(?:(?:UTC|GMT)\s*)?[+-]\d{1,2}(?::?\d{2}(?::?\d{2})?)?(?![\d/-]))",
    re.ASCII | re.IGNORECASE)
# CST or IST directly after a clock time, unless an offset follows it; not after the "06:00" or "06:00:00" of an offset
_AMBIGUOUS_ZONE = re.compile(
    r"(?<![+-])(?<![+-]\d)(?<![+-]\d:)(?<![+-]\d:\d)(?<![+-]\d\d:)(?<![+-]\d\d:\d)"
    r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\s*(?:[AP]M\s*)?" rf"({'|'.join(ZONE_MEANINGS)})\b(?!\s*[+-]\d)",
    re.ASCII | re.IGNORECASE)
_YMD = re.compile(r"([+-]?\d{5,6}|\d{4})([-/.])(\d{1,2})\2(\d{1,2})", re.ASCII)
# with an expanded year only before a time: -2208988800 is a timestamp
_YMD_COMPACT = re.compile(r"(\d{4}|[+-]\d{6}(?=\d{4}[Tt ]))(\d{2})(\d{2})(?!\d)", re.ASCII)
_YWD = re.compile(r"([+-]\d{6}|\d{4})(?:-W(\d{2})(?:-(\d))?|W(\d{2})(\d)?)(?!\d)", re.ASCII)
# the whole date: 2026-067, or 2026067 if the last three digits can be a day; +002026067 only before a time
_ORDINAL = re.compile(
    rf"(?:({_YEAR})-(\d{{3}})|(\d{{4}}|[+-]\d{{6}}(?=\d{{3}}[Tt ]))({_ORDINAL_DAY}))(?=[Tt ]\d|[Zz]?\Z)", re.ASCII)
_SLASH_YEAR_LAST = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)", re.ASCII)
_SUB_MS = re.compile(rf"(?::\d{{2}}|{_ISO_DATE}[Tt ]\d{{6}})[.,]\d{{4,}}", re.ASCII)
_SLASH = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}", re.ASCII)
# slash dates with a two-digit year already get slash_date
_TWO_DIGIT_YEAR = re.compile(r"(\d{1,2})([-.])(\d{1,2})\2(\d{1,2})(?!\d)", re.ASCII)
# T24:00, or without a colon after an ISO 8601 date (T24, T2400, T240000), or before the date (24:00 2026-03-08)
_HOUR_24 = re.compile(
    r"[Tt ]24:|\A24:|" + _ISO_DATE + r"[Tt ]24(?:00(?:00)?)?(?!\d)", re.ASCII)
# second 60 of a clock time, but not of an offset; or of a date and time in 14 digits: 20161231235960
_LEAP_SECOND = re.compile(
    r"(?:(?<![+-])(?<![+-]\d)\d{1,2}:\d{2}:|" + _ISO_DATE + r"[Tt ]\d{4})60(?!\d)"
    r"|\A\d{4}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?:[01]\d|2[0-3])[0-5]\d60\Z", re.ASCII)
# negative: before 1970. Parsers take the shorter ones for a year or a month, and nearly always reject the longer ones
_UNIX_TIMESTAMP = re.compile(r"\d{10}|\d{13}|-[1-9]\d{0,8}", re.ASCII)
_EARLY_YEAR = re.compile(r"(00\d{2})(?:[-/.]\d|\d{3,4}(?!\d))", re.ASCII)
# a compact ordinal date with an expanded year only before a time, as in _ORDINAL and _EXPANDED_YEAR
_YEAR_ZERO = re.compile(
    r"(?:0000|[+-]000000)(?:[-/.]\d|-?W\d{2}|\d{4}(?!\d))"
    rf"|0000{_ORDINAL_DAY}(?!\d)|[+-]000000\d{{3}}[Tt ]", re.ASCII)
# a year with more than four digits: +010000-01-01, +010000W011, +0100000101T00, and 10000-01-01, which is not ISO 8601
_EXPANDED_YEAR = re.compile(
    r"[+-]?\d{5,6}-\d{1,2}-\d{1,2}(?!\d)|[+-]\d{6}(?:-\d{2,3}(?!\d)|-?W\d{2}|\d{3,4}[Tt ])", re.ASCII)
_LOWERCASE_T = re.compile(_ISO_DATE + r"t\d{2}", re.ASCII)
# a z that ends a clock time and the string
_LOWERCASE_Z = re.compile(
    r"(?:\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?"
    rf"|{_ISO_DATE}[Tt ]\d{{2}}(?:\d{{2}}(?:\d{{2}}(?:[.,]\d+)?)?)?)\s?z\Z",
    re.ASCII)
# a date and a possible time, both in ISO 8601 basic format: 20260308T100000Z, 2026W107T1000
_BASIC_FORMAT = re.compile(
    r"\d{4}(?:\d{4}|W\d{2}\d?)[Tt ](?:[01]\d|2[0-3])(?:[0-5]\d(?:[0-5]\d(?:[.,]\d+)?)?)?"
    r"(?:[Zz]|[+-](?:[01]\d|2[0-3])(?::?[0-5]\d)?)?", re.ASCII)
# a year of the ROC calendar: 115/12/25, 115-1-5, 115.01.05, or 0115/12/25 from systems that write four digits;
# or, marked as one, 民國115年12月25日, 民國99/1/5
_ROC_NUMERIC = re.compile(r"\s*((?:中華)?民國\s*)?(0?\d{1,3})([-/.])(\d{1,2})\3(\d{1,2})\s*", re.ASCII)
_ROC_WRITTEN = re.compile(r"\s*(?:中華)?民國\s*(0?\d{1,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*", re.ASCII)
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_WEEKDAY_NAME = r"mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?"
_MONTH_NAME = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:tember)?"
               r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
# an RFC 2822 date: Sun, 08 Mar 2026. The weekday is optional; full names and a missing comma are not RFC 2822,
# but the parsers that read these dates accept them
_RFC_2822_DATE = re.compile(
    rf"\s*(?:({_WEEKDAY_NAME})(?:,\s*|\s+))?(\d{{1,2}})\s+({_MONTH_NAME})\s+(\d{{4}}|\d{{2}})(?![\w:])",
    re.ASCII | re.IGNORECASE)


def _days_in_month(year: int, month: int) -> int:
    if month == 2:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return 29 if leap else 28
    return 30 if month in (4, 6, 9, 11) else 31


def _date_exists(year: int, month: int, day: int) -> bool:
    return 1 <= month <= 12 and 1 <= day <= _days_in_month(year, month)


def _week_date_exists(year: int, week: int, day: int) -> bool:
    # a year has 53 weeks if it ends on a Thursday, or if the year before ended on a Wednesday
    def last_weekday(y):  # 0 is Sunday
        return (y + y // 4 - y // 100 + y // 400) % 7
    weeks = 53 if last_weekday(year) == 4 or last_weekday(year - 1) == 3 else 52
    return 1 <= week <= weeks and 1 <= day <= 7


def _is_nonexistent_date(s: str) -> bool:
    """True if s starts with a numeric year, month and day, or an ISO 8601 week date, that name no real date."""
    if m := _YWD.match(s):
        return not _week_date_exists(int(m[1]), int(m[2] or m[4]), int(m[3] or m[5] or 1))
    if m := _TWO_DIGIT_YEAR.match(s):
        # year first or last, in either century: nonexistent only if no order works
        a, b, c = int(m[1]), int(m[3]), int(m[4])
        orders = ((a, b, c), (c, a, b), (c, b, a))
        return not any(_date_exists(century + y, mo, d) for century in (1900, 2000) for y, mo, d in orders)
    if m := _YMD.match(s):
        return not _date_exists(int(m[1]), int(m[3]), int(m[4]))
    if m := _YMD_COMPACT.match(s):
        return not _date_exists(int(m[1]), int(m[2]), int(m[3]))
    if m := _SLASH_YEAR_LAST.match(s):
        # month/day or day/month: nonexistent only if neither order works
        first, second, year = int(m[1]), int(m[2]), int(m[3])
        return not _date_exists(year, first, second) and not _date_exists(year, second, first)
    return False


def _rfc_2822_dates(m: re.Match) -> list[tuple[int, int, int]]:
    """The real dates an _RFC_2822_DATE match can stand for: a two-digit year can be in either century."""
    day, month, year = int(m[2]), _MONTHS.index(m[3][:3].lower()) + 1, int(m[4])
    years = (year,) if len(m[4]) == 4 else (1900 + year, 2000 + year)
    return [(y, month, day) for y in years if _date_exists(y, month, day)]


def _is_weekday_mismatch(s: str) -> bool:
    """True if s starts with an RFC 2822 date that exists but falls on another weekday."""
    m = _RFC_2822_DATE.match(s)
    if not m or not m[1]:
        return False
    weekdays = [date(*ymd).weekday() for ymd in _rfc_2822_dates(m) if ymd[0] >= 1]
    return bool(weekdays) and _WEEKDAYS.index(m[1][:3].lower()) not in weekdays


def _ordinal_and_rfc_2822_notes(s: str) -> list[str]:
    """ordinal_date, and nonexistent_date for the two layouts _is_nonexistent_date does not cover."""
    if m := _ORDINAL.match(s):
        year, day = int(m[1] or m[3]), int(m[2] or m[4])
        exists = 1 <= day <= 337 + _days_in_month(year, 2)  # 337 days outside February
        return ["ordinal_date"] if exists else ["ordinal_date", "nonexistent_date"]
    m = _RFC_2822_DATE.match(s)
    return ["nonexistent_date"] if m and not _rfc_2822_dates(m) else []


def _has_time_without_offset(s: str) -> bool:
    if _ISO_TIME_NO_COLON.fullmatch(s):
        return True
    if _AMBIGUOUS_ZONE.search(s):
        return False  # ambiguous_zone
    return bool(_TIME.search(s)) and not _ZONE_END.search(s) and not _OFFSET_AFTER_TIME.search(s)


def _slash_note(s: str) -> str | None:
    """Which slash-date note applies, judged by the orders that give a real date."""
    if m := _SLASH_YEAR_LAST.match(s):
        first, second, year = int(m[1]), int(m[2]), int(m[3])
        if not _date_exists(year, second, first):
            return None  # month/day only, or no real date (nonexistent_date)
        if not _date_exists(year, first, second):
            return "day_first_date"
        return "slash_date" if first != second else None
    return "slash_date" if _SLASH.match(s) else None


def roc_date(s: str) -> tuple[int, int, int] | None:
    """The Gregorian year, month and day if s may be an ROC calendar date. The day may not exist in that month."""
    if m := _ROC_WRITTEN.fullmatch(s):
        year, month, day = m.groups()
    elif m := _ROC_NUMERIC.fullmatch(s):
        marked, year, _, month, day = m.groups()
        if not marked:
            # without the marker: only 100 to 199, and month and day both padded or both not
            padded = {len(n) == 2 for n in (month, day) if int(n) < 10}
            if not 100 <= int(year) <= 199 or len(padded) == 2:
                return None
    else:
        return None
    if int(year) < 1 or not 1 <= int(month) <= 12 or not 1 <= int(day) <= 31:
        return None
    return int(year) + 1911, int(month), int(day)


def roc_conversion(converted: tuple[int, int, int]) -> tuple[str, bool]:
    """The converted date as YYYY-MM-DD, and whether it exists."""
    year, month, day = converted
    return f"{year:04d}-{month:02d}-{day:02d}", _date_exists(year, month, day)


def notes_for(s: str) -> list[str]:
    """Note codes that apply to the literal string, in the documented order."""
    notes = []
    if _DATE_ONLY.fullmatch(s):
        notes.append("date_only")
    if _has_time_without_offset(s):
        notes.append("no_offset")
    if _AMBIGUOUS_ZONE.search(s):
        notes.append("ambiguous_zone")
    if _is_nonexistent_date(s):
        notes.append("nonexistent_date")
    if _is_weekday_mismatch(s):
        notes.append("weekday_mismatch")
    if _HOUR_24.search(s):
        notes.append("hour_24")
    if _LEAP_SECOND.search(s):
        notes.append("leap_second")
    if _SUB_MS.search(s):
        notes.append("sub_millisecond")
    if code := _slash_note(s):
        notes.append(code)
    if _TWO_DIGIT_YEAR.match(s):
        notes.append("two_digit_year")
    if _UNIX_TIMESTAMP.fullmatch(s):
        notes.append("unix_timestamp")
    if roc_date(s):
        notes.append("roc_year")
    return notes


def note_text(code: str, s: str) -> str:
    """The note's description, with the abbreviation's meanings, or the moment or date a Unix timestamp or an ROC date stands for."""
    if code == "ambiguous_zone" and (m := _AMBIGUOUS_ZONE.search(s)):
        name = m[1].upper()
        return f"{NOTE_TEXT[code]} ({name} can be {ZONE_MEANINGS[name]})"
    if code == "roc_year" and (converted := roc_date(s)):
        text, exists = roc_conversion(converted)
        return NOTE_TEXT[code] + (f"; if so, it is {text} in the Gregorian calendar" if exists else
                                  f"; if so, the date does not exist: there is no {text} in the Gregorian calendar")
    if code != "unix_timestamp":
        return NOTE_TEXT[code]
    if s.startswith("-"):
        # near 1970 the number of digits does not tell the unit
        text, units = NEGATIVE_TIMESTAMP_TEXT, ("seconds", "milliseconds")
    else:
        text, units = NOTE_TEXT[code], ("milliseconds" if len(s) == 13 else "seconds",)
    moments = (f"in {unit}, that is "
               f"{(datetime(1970, 1, 1) + timedelta(**{unit: int(s)})).isoformat(timespec=unit)}Z" for unit in units)
    return f"{text} ({'; '.join(moments)})"


def _century_apart(readings) -> bool:
    """True if two readings are the same day of the year, 100 years apart."""
    days = {(r.value.year, r.value.month, r.value.day) for r in readings if r.value is not None}
    return any((year + 100, month, day) in days for year, month, day in days)


def _early_year_moved(s: str, readings) -> bool:
    """True if s starts with a year from 0000 to 0099 and a parser reads it as 19xx or 20xx."""
    m = _EARLY_YEAR.match(s)
    if not m:
        return False
    values = [r.value for r in readings if r.value is not None and r.value.year >= 1900]
    # second 60 or 24:00 on December 31 rolls over into January 1: look at the day before too
    years = {day.year for value in values for day in (value, value - timedelta(days=1))}
    return bool(years & {int(m[1]) + 1900, int(m[1]) + 2000})


def _only_python_rejects(readings: dict[str, Reading]) -> bool:
    """True if every Python parser that ran rejects the string and another parser accepts it."""
    python = [r.rejected for name, r in readings.items() if name in PYTHON_LIBRARIES]
    return bool(python) and all(python) and not all(r.rejected for r in readings.values())


def _lowercase_tz_matters(s: str, readings) -> bool:
    """True if s has a lowercase t or z and a parser rejects it for that, or drops the z."""
    z = _LOWERCASE_Z.search(s)
    if not z and not _LOWERCASE_T.match(s):
        return False
    return len({r.rejected for r in readings}) == 2 or (
        bool(z) and len({r.zone for r in readings if not r.rejected}) > 1)


def _rounded_up(s: str, readings) -> bool:
    """True if s has more than 3 fractional digits and one reading is the millisecond after another."""
    if not _SUB_MS.search(s):
        return False
    moments = {_milliseconds(r) for r in readings if not r.rejected}
    return any(ms + 1 in moments for ms in moments)


def _basic_format_rejected(s: str, readings) -> bool:
    """True if s is in ISO 8601 basic format and some, but not all, parsers reject it."""
    return bool(_BASIC_FORMAT.fullmatch(s)) and len({r.rejected for r in readings}) == 2


def compare(s: str, readings: dict[str, Reading]) -> InputResult:
    """Compare the readings of the available parsers for one string."""
    groups = group_readings(readings)
    status = "same" if len(groups) <= 1 else "differ"
    notes = notes_for(s)
    if status == "differ":
        # in the documented order: after the notes about the zone
        at = sum(code in ("date_only", "no_offset", "ambiguous_zone") for code in notes)
        notes[at:at] = _ordinal_and_rfc_2822_notes(s)
    else:
        # the parsers can agree on a year that is 1911 years off, or all reject the string
        notes = [code for code in notes if code == "roc_year"]
    if "two_digit_year" not in notes and _century_apart(readings.values()):
        notes.append("two_digit_year")
    if _only_python_rejects(readings):
        if _YEAR_ZERO.match(s):
            notes.append("year_zero")
        elif _EXPANDED_YEAR.match(s):
            notes.append("expanded_year")
    if status == "differ" and _early_year_moved(s, readings.values()):
        notes.append("early_year")
    if _rounded_up(s, readings.values()):
        notes.append("rounded_up")
    # second 60 and a date that does not exist are rejected in upper case too
    if not {"leap_second", "nonexistent_date"} & set(notes) and _lowercase_tz_matters(s, readings.values()):
        notes.append("lowercase_tz")
    # any note but these already names a more specific problem
    if set(notes) <= {"no_offset", "year_zero", "lowercase_tz"} and _basic_format_rejected(s, readings.values()):
        notes.append("basic_format")
    return InputResult(input=s, status=status, groups=groups, notes=notes)
