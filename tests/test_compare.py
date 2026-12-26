"""Grouping, group order, difference kinds and notes on synthetic readings."""

from datetime import date, datetime

import pytest

from date_twinread.compare import (
    NOTE_TEXT, Reading, compare, difference_kind, group_readings, note_text, notes_for,
)

T = datetime(2026, 3, 8, 10, 0)
T_US = datetime(2026, 3, 8, 10, 0, 0, 123456)
T_MS = datetime(2026, 3, 8, 10, 0, 0, 123000)
NO = Reading(error="nope")


def test_single_group_is_same_even_when_all_reject():
    result = compare("x", {"fromisoformat": Reading(error="a"), "Date": Reading(error="b")})
    assert result.status == "same"
    assert result.notes == []
    assert [g.libraries for g in result.groups] == [["fromisoformat", "Date"]]
    assert result.groups[0].errors == {"fromisoformat": "a", "Date": "b"}
    assert result.groups[0].kind is None


def test_same_reading_is_one_group():
    readings = {n: Reading("fixed", T) for n in ("fromisoformat", "pandas", "luxon")}
    result = compare("2026-03-08T10:00:00Z", readings)
    assert result.status == "same"
    assert result.groups[0].errors == {}


def test_zone_and_value_both_split_groups():
    readings = {
        "fromisoformat": Reading("none", T),
        "dateutil": Reading("local", T),
        "pandas": Reading("none", datetime(2026, 3, 9)),
    }
    assert len(group_readings(readings)) == 3


def test_group_order_size_then_standard_order():
    readings = {
        "date-fns": Reading("local", T),
        "luxon": Reading("local", T),
        "Date": Reading("fixed", T),
        "dateutil": Reading("none", T),
        "fromisoformat": NO,
    }
    groups = group_readings(readings)
    assert [g.label for g in groups] == ["A", "B", "C", "D"]
    # the biggest group first; ties broken by the earliest member in standard order
    assert [g.libraries for g in groups] == [["luxon", "date-fns"], ["fromisoformat"], ["dateutil"], ["Date"]]
    assert groups[0].kind is None
    assert [g.kind for g in groups[1:]] == ["rejects", "zone_assumption", "zone_assumption"]


def test_accepts_when_a_rejects():
    readings = {"fromisoformat": NO, "dateutil": NO, "Date": Reading("fixed", T)}
    groups = group_readings(readings)
    assert groups[0].reading.rejected
    assert (groups[1].libraries, groups[1].kind) == (["Date"], "accepts")


def test_members_listed_in_standard_order():
    readings = {"date-fns": Reading("local", T), "dayjs": Reading("local", T), "Date": Reading("local", T)}
    assert group_readings(readings)[0].libraries == ["Date", "dayjs", "date-fns"]


@pytest.mark.parametrize(
    "a, x, kind",
    [
        (Reading("fixed", T), NO, "rejects"),
        (NO, NO, "rejects"),
        (NO, Reading("fixed", T), "accepts"),
        (Reading("fixed", T_US), Reading("fixed", T_MS), "precision"),
        (Reading("none", T), Reading("local", T), "zone_assumption"),
        (Reading("none", T_US), Reading("local", T_MS), "zone_assumption"),
        (Reading("fixed", T), Reading("fixed", datetime(2026, 3, 8, 2)), "different_time"),
        (Reading("none", T), Reading("fixed", datetime(2026, 3, 9)), "different_time"),
        (Reading("fixed", T), Reading("fixed", T_MS), "different_time"),
    ],
)
def test_difference_kind(a, x, kind):
    assert difference_kind(a, x) == kind


def test_kind_text_and_rejected_group_errors():
    readings = {
        "fromisoformat": Reading("fixed", T),
        "dateutil": Reading("fixed", T),
        "luxon": Reading(error="unparsable: x"),
    }
    result = compare("2026-03-08T10:00:00 UTC", readings)
    b = result.groups[1]
    assert (b.label, b.kind, b.kind_text) == ("B", "rejects", "rejects it")
    assert b.errors == {"luxon": "unparsable: x"}


@pytest.mark.parametrize(
    "s, codes",
    [
        ("2026-03-08", ["date_only"]),
        ("2026-03-08\n", []),
        ("2026-03-08T10:00", ["no_offset"]),
        ("2026-03-08 10:00", ["no_offset"]),
        ("2026-03-08T10:00:00Z", []),
        ("2026-03-08T10:00:00z", []),
        ("2026-03-08T10:00:00+08:00", []),
        ("2026-03-08T10:00:00+0800", []),
        ("2026-03-08 10:00:00+08", []),
        ("2026-03-08T10:00:00 utc", []),
        ("Sun, 08 Mar 2026 10:00:00 GMT", []),
        ("2026-02-30", ["date_only", "nonexistent_date"]),
        ("2026-02-29", ["date_only", "nonexistent_date"]),
        ("2000-02-29", ["date_only"]),
        ("2100-02-29", ["date_only", "nonexistent_date"]),
        ("2028-02-29", ["date_only"]),
        ("2026-13-01", ["date_only", "nonexistent_date"]),
        ("2026-04-31T10:00Z", ["nonexistent_date"]),
        ("2026-03-08T24:00:00Z", ["hour_24"]),
        ("2026-03-08 24:00", ["no_offset", "hour_24"]),
        ("2026-03-08T10:00:00.1234567Z", ["sub_millisecond"]),
        ("2026-03-08T10:00:00,1234", ["no_offset", "sub_millisecond"]),
        ("2026-03-08T10:00:00.123Z", []),
        ("03/04/2026", ["slash_date"]),
        ("3/4/26 10:00", ["no_offset", "slash_date"]),
        ("prefix 03/04/2026", []),
        ("prefix 2026-02-30", []),
        ("2026-067", []),
    ],
)
def test_notes(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, nonexistent",
    [
        ("2023-02-29", True),
        ("2026-04-31", True),
        ("2024-02-29", False),
        ("20230229", True),
        ("20260431", True),
        ("20240229", False),
        ("20230229T10:00:00Z", True),
        ("2023/02/29", True),
        ("2026/04/31 10:00", True),
        ("2024/02/29", False),
        ("2023.02.29", True),
        ("2024.02.29", False),
        ("2023-2-29", True),
        ("2026/4/31", True),
        ("2024-2-29", False),
        # month/day and day/month are both possible: only a date that exists in neither order is flagged
        ("02/29/2023", True),
        ("4/31/2026 10:00", True),
        ("31/04/2026", True),
        ("02/29/2024", False),
        ("29/02/2024", False),
        ("13/01/2026", False),
        # not a year-month-day: ordinal date, epoch seconds, two-digit year
        ("2023-366", False),
        ("1772928000", False),
        ("02/29/23", False),
    ],
)
def test_nonexistent_date_note_covers_every_numeric_layout(s, nonexistent):
    assert ("nonexistent_date" in notes_for(s)) is nonexistent


def test_notes_only_when_differ():
    same = compare("2026-03-08", {"fromisoformat": Reading("none", T), "dateutil": Reading("none", T)})
    assert same.notes == []
    differ = compare("2026-03-08", {"fromisoformat": Reading("none", T), "Date": Reading("fixed", T)})
    assert differ.status == "differ"
    assert differ.notes == ["date_only"]


@pytest.mark.parametrize(
    "s, codes",
    [
        # both orders are real, different dates
        ("01/02/2026", ["slash_date"]),
        ("12/11/2026", ["slash_date"]),
        # only day/month is a real date
        ("13/02/2026", ["day_first_date"]),
        ("31/12/2026 10:00Z", ["day_first_date"]),
        ("29/02/2024", ["day_first_date"]),
        # only month/day is a real date, or both orders give the same date
        ("02/13/2026", []),
        ("02/02/2026", []),
        # neither order is a real date
        ("13/13/2026", ["nonexistent_date"]),
        ("29/02/2023", ["nonexistent_date"]),
        # two-digit years stay ambiguous: 13/02/26 can also be year/month/day
        ("13/02/26", ["slash_date"]),
    ],
)
def test_slash_note_depends_on_which_orders_are_real_dates(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s",
    [
        "2026-03-08T00:00:00",
        "2026-03-08T00:00:00.123",
        "20260308T000000",
        "20260308T000000.123",
        "20260308T0000",
        "2026-03-08T00",
        "2026-03-08 00",
        # the date's own "-08" or "-2026" is not an offset
        "00:00 2026-03-08",
        "00:00:00 03-08-2026",
        "12:00 AM 03-08-2026",
    ],
)
def test_no_offset_note_when_there_is_no_offset(s):
    assert notes_for(s) == ["no_offset"]


@pytest.mark.parametrize(
    "s",
    [
        "2026-03-07T23:30:00-05:00",
        "2026-03-07T23:30:00.123-05:00",
        "2026-03-07T23:30:00-0500",
        "2026-03-07T23:30-05",
        "20260307T233000-0500",
        "20260307T23-05",
        "2026-03-07 23:30 -5:00",
        "2026-03-07T23:30:00-05:00:00",
        "2026-03-07T23:30:00-05:00[America/New_York]",
        "Sat Mar 07 2026 23:30:00 GMT-0500 (Eastern Standard Time)",
        "23:30 -0500 2026-03-07",
        "23:30:00 UTC 2026-03-07",
        "2026-03-07 11:30 PM -05:00",
        "2026-01-01 -05:00",
    ],
)
def test_no_offset_note_is_absent_when_an_offset_is_given(s):
    assert notes_for(s) == []


@pytest.mark.parametrize(
    "s, codes",
    [
        ("1772964000", ["unix_timestamp"]),
        ("1772964000000", ["unix_timestamp"]),
        # digits that also spell a year, month, day and hour are still a plausible timestamp
        ("1712123123", ["unix_timestamp"]),
        # other lengths, signs, spaces and non-ASCII digits are not flagged
        ("", []),
        (" ", []),
        ("20260308", []),
        ("177296400", []),
        ("17729640000", []),
        ("20260308100000", []),
        ("-1772964000", []),
        ("1772964000Z", []),
        ("1772964000\n", []),
        ("１７７２９６４０００", []),
    ],
)
def test_unix_timestamp_note(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, moment",
    [
        ("1772964000", "seconds, that is 2026-03-08T10:00:00Z"),
        ("0000000000", "seconds, that is 1970-01-01T00:00:00Z"),
        ("9999999999", "seconds, that is 2286-11-20T17:46:39Z"),
        ("1772964000123", "milliseconds, that is 2026-03-08T10:00:00.123Z"),
        ("9999999999999", "milliseconds, that is 2286-11-20T17:46:39.999Z"),
    ],
)
def test_unix_timestamp_note_text_gives_the_moment(s, moment):
    assert moment in note_text("unix_timestamp", s)


def test_other_note_texts_do_not_depend_on_the_input():
    assert all(note_text(code, "2026-03-08") == text for code, text in NOTE_TEXT.items() if code != "unix_timestamp")


@pytest.mark.parametrize(
    "s, codes",
    [
        ("20260308T100000.123456Z", ["sub_millisecond"]),
        ("20260308T100000,123456+0800", ["sub_millisecond"]),
        ("2026-03-08T100000.123456Z", ["sub_millisecond"]),
        ("20260308T100000.123456", ["no_offset", "sub_millisecond"]),
        ("2026-03-08T10:00:00.123456Z", ["sub_millisecond"]),
        ("20260308T100000.123Z", []),
        ("20260308T100000Z", []),
    ],
)
def test_sub_millisecond_note_with_and_without_colons(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("26-03-08", ["two_digit_year"]),
        ("3-4-26", ["two_digit_year"]),
        ("03.04.69", ["two_digit_year"]),
        ("26-03-08T10:00:00Z", ["two_digit_year"]),
        ("03-04-2026", []),
        ("2026-03-08T10:00:00Z", []),
        ("03-04.26", []),
    ],
)
def test_two_digit_year_note_for_numeric_dates(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, python, js, codes",
    [
        ("Mar 8 69", datetime(2069, 3, 8), datetime(1969, 3, 8), ["two_digit_year"]),
        ("03/04/69", datetime(2069, 3, 4), datetime(1969, 3, 4), ["slash_date", "two_digit_year"]),
        ("03-04-69", datetime(2069, 3, 4), datetime(1969, 3, 4), ["two_digit_year"]),
        ("Mar 8 26", datetime(2026, 3, 8), datetime(2026, 3, 8), []),
        # 100 years apart, but not the same day: not a century guess
        ("190808", datetime(2008, 8, 19), datetime(1908, 8, 1), []),
    ],
)
def test_two_digit_year_note_when_readings_are_a_century_apart(s, python, js, codes):
    readings = {
        "fromisoformat": NO,
        "dateutil": Reading("none", python),
        "Date": Reading("local", js),
        "dayjs": Reading("local", utc_us=253637146800000000),
    }
    assert compare(s, readings).notes == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("2026-03-08t24:00:00Z", ["hour_24"]),
        ("2026-03-08T24", ["no_offset", "hour_24"]),
        ("2026-03-08 24", ["no_offset", "hour_24"]),
        ("20260308T2400", ["no_offset", "hour_24"]),
        ("20260308T240000", ["no_offset", "hour_24"]),
        ("20260308T240000Z", ["hour_24"]),
        ("20260308T240000.000+0800", ["hour_24"]),
        ("24:00 2026-03-08", ["no_offset", "hour_24"]),
        # 24 as a day, minute, second or year is not the hour 24
        ("2026-03-24T00:00:00Z", []),
        ("2026-03-08T10:24:24Z", []),
        ("20260324T002400Z", []),
        ("Mar 8 2024 10:00Z", []),
        ("20260308 2430", ["no_offset"]),
    ],
)
def test_hour_24_note_in_every_layout(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("2016-12-31T23:59:60Z", ["leap_second"]),
        ("2016-12-31T23:59:60", ["no_offset", "leap_second"]),
        ("2017-01-01T07:59:60+08:00", ["leap_second"]),
        ("2016-12-31T23:59:60.1234Z", ["leap_second", "sub_millisecond"]),
        ("20161231T235960", ["no_offset", "leap_second"]),
        ("20161231T235960Z", ["leap_second"]),
        ("Sat, 31 Dec 2016 23:59:60 GMT", ["leap_second"]),
        # 60 anywhere but in the seconds is not a leap second
        ("2016-12-31T23:59:59.60Z", []),
        ("2016-12-31T23:60:00Z", []),
        ("2016-12-31T23:60Z", []),
        ("2016-12-31T23:59:59+05:00:60", []),
        ("2016-12-31T23:59:600Z", []),
    ],
)
def test_leap_second_note(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("99-12-31", ["two_digit_year"]),
        ("31.12.99", ["two_digit_year"]),
        ("99-02-30", ["nonexistent_date", "two_digit_year"]),
        ("99-02-29", ["nonexistent_date", "two_digit_year"]),
        ("99.04.31 10:00Z", ["nonexistent_date", "two_digit_year"]),
        ("02-30-99", ["nonexistent_date", "two_digit_year"]),
        ("31-04-99", ["nonexistent_date", "two_digit_year"]),
        ("96-02-29", ["two_digit_year"]),
        # 2000 was a leap year, 1900 was not: the date exists in one of the centuries
        ("00-02-29", ["two_digit_year"]),
        # nonexistent as year-month-day, but real when the last number is the year
        ("26-02-30", ["two_digit_year"]),
        ("30-02-26", ["two_digit_year"]),
    ],
)
def test_nonexistent_date_note_with_a_two_digit_year(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("-86400", ["unix_timestamp"]),
        ("-1", ["unix_timestamp"]),
        ("-946684800", ["unix_timestamp"]),
        ("-0", []),
        ("-08", []),
        ("-86400.5", []),
        ("--86400", []),
        ("-86400\n", []),
        ("-８６４００", []),
        # without the sign, only 10 or 13 digits are a plausible timestamp
        ("86400", []),
    ],
)
def test_negative_unix_timestamp_note(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, moments",
    [
        # the number of digits does not tell the unit near 1970: show both
        ("-86400", "(in seconds, that is 1969-12-31T00:00:00Z; in milliseconds, that is 1969-12-31T23:58:33.600Z)"),
        ("-86400000", "(in seconds, that is 1967-04-07T00:00:00Z; in milliseconds, that is 1969-12-31T00:00:00.000Z)"),
        ("-1", "(in seconds, that is 1969-12-31T23:59:59Z; in milliseconds, that is 1969-12-31T23:59:59.999Z)"),
        ("-946684800", "(in seconds, that is 1940-01-02T00:00:00Z; in milliseconds, that is 1969-12-21T01:01:55.200Z)"),
    ],
)
def test_negative_unix_timestamp_note_text_gives_the_moment(s, moments):
    text = note_text("unix_timestamp", s)
    assert text.endswith(moments)
    assert "10 or 13 digits" not in text


@pytest.mark.parametrize(
    "s, codes",
    [
        ("2026-W01-1", ["date_only"]),
        ("2026W011", ["date_only"]),
        ("2026-W01", ["date_only"]),
        ("2026W01", ["date_only"]),
        ("2026-W01-1T10:00", ["no_offset"]),
        ("2026-W01-1T10", ["no_offset"]),
        ("2026W011T100000", ["no_offset"]),
        ("2026W01T1000", ["no_offset"]),
        ("2026W011T100000Z", []),
        ("2026-W01-1T10-08", []),
        ("2026W011T240000", ["no_offset", "hour_24"]),
        ("2026-W01-1T24", ["no_offset", "hour_24"]),
        ("2026W011T235960Z", ["leap_second"]),
        ("2026W011T100000.123456Z", ["sub_millisecond"]),
        # 2020 and 2026 have 53 weeks, 2025 has 52
        ("2020-W53-7", ["date_only"]),
        ("2026-W53-7", ["date_only"]),
        ("2025-W53-1", ["date_only", "nonexistent_date"]),
        ("2025-W53", ["date_only", "nonexistent_date"]),
        ("2025W531", ["date_only", "nonexistent_date"]),
        ("2025W531T100000Z", ["nonexistent_date"]),
        ("2026-W00-1", ["date_only", "nonexistent_date"]),
        ("2026-W01-0", ["date_only", "nonexistent_date"]),
        ("2026-W01-8", ["date_only", "nonexistent_date"]),
        # real days, though the last one is January 2, 10000
        ("0001-W01-1", ["date_only"]),
        ("9999-W52-7", ["date_only"]),
        ("9999-W53-1", ["date_only", "nonexistent_date"]),
        # not an ISO 8601 layout
        ("2026-w01-1", []),
        ("2026-W1-1", []),
    ],
)
def test_week_date_notes(s, codes):
    assert notes_for(s) == codes


def test_week_53_exists_exactly_when_the_calendar_has_it():
    for year in range(1, 10000):
        # December 28 is always in the last ISO week of its year
        exists = date(year, 12, 28).isocalendar().week == 53
        assert ("nonexistent_date" in notes_for(f"{year:04d}-W53-1")) is not exists, year


@pytest.mark.parametrize(
    "s, js, codes",
    [
        ("0001-01-01", Reading("local", datetime(1901, 1, 1)), ["date_only", "early_year"]),
        ("0001-01-01T00:00:00", Reading("local", datetime(1901, 1, 1)), ["no_offset", "early_year"]),
        ("00010101", Reading("local", datetime(1901, 1, 1)), ["early_year"]),
        ("0001/01/01", Reading("local", datetime(2001, 1, 1)), ["early_year"]),
        ("0001-01-01", Reading("local", datetime(1, 1, 1)), ["date_only"]),
        ("0100-01-01", Reading("local", datetime(1900, 1, 1)), ["date_only", "roc_year"]),
        ("9999-12-31", Reading("local", datetime(9999, 12, 31)), ["date_only"]),
    ],
)
def test_early_year_note_when_a_parser_moves_the_year_to_the_1900s(s, js, codes):
    assert compare(s, {"fromisoformat": NO, "dateutil": Reading("none", datetime(1, 1, 1)), "dayjs": js}).notes == codes


def test_early_year_note_when_year_0_is_outside_the_python_range():
    readings = {"Date": Reading("fixed", utc_us=-62167219200000000), "dayjs": Reading("local", datetime(1900, 1, 1))}
    assert compare("0000-01-01", readings).notes == ["date_only", "early_year"]


@pytest.mark.parametrize(
    "s, codes",
    [
        ("20260401T120000Z", ["basic_format"]),
        ("20260401T1200Z", ["basic_format"]),
        ("20260401T12Z", ["basic_format"]),
        ("20260401T120000.123+0800", ["basic_format"]),
        ("20260401T120000-05:00", ["basic_format"]),
        ("20260401 120000Z", ["basic_format"]),
        ("2026W143T120000Z", ["basic_format"]),
        ("20260401T120000", ["no_offset", "basic_format"]),
        # another note already names the problem
        ("20260431T120000Z", ["nonexistent_date"]),
        ("20260401T240000Z", ["hour_24"]),
        # extended or mixed layouts, times that do not exist, other digits
        ("2026-04-01T12:00:00Z", []),
        ("2026-04-01T120000Z", []),
        ("20260401T12:00:00Z", []),
        ("20260401T250000Z", []),
        ("20260401T126000Z", []),
        ("20260401T243000Z", []),
        ("20260401T120000Z\n", []),
        ("２０２６０４０１T120000Z", []),
        ("20260401", []),
        ("", []),
    ],
)
def test_basic_format_note(s, codes):
    assert compare(s, {"fromisoformat": Reading("fixed", T), "Date": NO}).notes == codes


def test_basic_format_note_only_when_a_parser_rejects_the_string():
    readings = {"fromisoformat": Reading("fixed", T), "Date": Reading("fixed", datetime(2026, 3, 9))}
    assert compare("20260401T120000Z", readings).notes == []


@pytest.mark.parametrize(
    "s, python, js, codes",
    [
        # the next second, which here is also the next day
        ("2026-04-01T23:59:59.9999999Z", Reading("fixed", datetime(2026, 4, 1, 23, 59, 59, 999999)),
         Reading("fixed", datetime(2026, 4, 2)), ["sub_millisecond", "rounded_up"]),
        ("2026-04-01T23:59:59.9999999", Reading("none", datetime(2026, 4, 1, 23, 59, 59, 999999)),
         Reading("local", datetime(2026, 4, 2)), ["no_offset", "sub_millisecond", "rounded_up"]),
        # the next millisecond, before 1970
        ("1969-12-31T12:00:00.1239Z", Reading("fixed", datetime(1969, 12, 31, 12, 0, 0, 123900)),
         Reading("fixed", datetime(1969, 12, 31, 12, 0, 0, 124000)), ["sub_millisecond", "rounded_up"]),
        # the year 10000 is outside the datetime range
        ("9999-12-31T23:59:59.9999999Z", Reading("fixed", datetime(9999, 12, 31, 23, 59, 59, 999999)),
         Reading("fixed", utc_us=253402300800000000), ["sub_millisecond", "rounded_up"]),
        # truncated, not rounded
        ("2026-04-01T23:59:59.999999Z", Reading("fixed", datetime(2026, 4, 1, 23, 59, 59, 999999)),
         Reading("fixed", datetime(2026, 4, 1, 23, 59, 59, 999000)), ["sub_millisecond"]),
        ("2026-04-01T23:59:59.9999999Z", Reading("fixed", datetime(2026, 4, 1, 23, 59, 59, 999999)), NO,
         ["sub_millisecond"]),
    ],
)
def test_rounded_up_note(s, python, js, codes):
    assert compare(s, {"fromisoformat": python, "date-fns": js}).notes == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        # 2026-04-01 is a Wednesday
        ("Mon, 01 Apr 2026 12:00:00 GMT", ["weekday_mismatch"]),
        ("Mon, 1 Apr 2026 12:00:00 +0800", ["weekday_mismatch"]),
        ("mon, 01 apr 2026 12:00:00 gmt", ["weekday_mismatch"]),
        ("Mon, 01 Apr 2026", ["weekday_mismatch"]),
        ("Mon, 01 Apr 2026 12:00:00", ["no_offset", "weekday_mismatch"]),
        ("Mon, 01 Apr 26 12:00:00 GMT", ["weekday_mismatch"]),
        ("Wed, 01 Apr 2026 12:00:00 GMT", []),
        ("Thu, 29 Feb 2024 00:00:00 GMT", []),
        ("Fri, 29 Feb 2024 00:00:00 GMT", ["weekday_mismatch"]),
        # Tuesday in 1969, Monday in 2069: right in one of the centuries
        ("Tue, 01 Apr 69 12:00:00 GMT", []),
        ("Mon, 01 Apr 69 12:00:00 GMT", []),
        ("Fri, 01 Apr 69 12:00:00 GMT", ["weekday_mismatch"]),
        # no weekday for a date that does not exist, and no year 0 in the calendar
        ("Mon, 31 Apr 2026 12:00:00 GMT", []),
        ("Mon, 00 Apr 2026 12:00:00 GMT", []),
        ("Mon, 01 Apr 0000 12:00:00 GMT", []),
        ("Mon, 01 Foo 2026 12:00:00 GMT", []),
        ("Mon, 01 Apr 20261", []),
        ("01 Apr 2026 12:00:00 GMT", []),
    ],
)
def test_weekday_mismatch_note(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("20161231235960", ["leap_second"]),
        ("20161231235959", []),
        ("20161231236060", []),
        ("20161231245960", []),
        # not a date and a time
        ("20161331235960", []),
        ("20161232235960", []),
        ("201612312359600", []),
        ("２０１６1231235960", []),
    ],
)
def test_leap_second_note_for_14_digits(s, codes):
    assert notes_for(s) == codes


@pytest.mark.parametrize(
    "s, moved, codes",
    [
        # second 60 and 24:00 on December 31 also roll over into the next year
        ("0099-12-31T23:59:60", datetime(2000, 1, 1), ["no_offset", "leap_second", "early_year"]),
        ("0000-12-31T23:59:60", datetime(1901, 1, 1), ["no_offset", "leap_second", "year_zero", "early_year"]),
        ("0099-12-31T24:00:00", datetime(2000, 1, 1), ["no_offset", "hour_24", "early_year"]),
        ("0099-12-31T23:59:59", datetime(1999, 12, 31, 23, 59, 59), ["no_offset", "early_year"]),
        # only the first moment of the next year is a rollover
        ("0099-12-31T23:59:59", datetime(2000, 1, 2), ["no_offset"]),
        ("0099-12-31T23:59:59", datetime(1, 1, 1), ["no_offset"]),
    ],
)
def test_early_year_note_after_a_rollover_into_the_next_year(s, moved, codes):
    assert compare(s, {"fromisoformat": NO, "dayjs": Reading("local", moved)}).notes == codes


YEAR_0 = Reading("fixed", utc_us=-62167219200000000)
YEAR_10000 = Reading("fixed", utc_us=253402300800000000)


@pytest.mark.parametrize(
    "s, codes",
    [
        ("0000-01-01", ["date_only", "year_zero"]),
        ("0000-01-01T00:00:00Z", ["year_zero"]),
        ("0000-W01-1", ["date_only", "year_zero"]),
        ("0000-02-29T00:00:00Z", ["year_zero"]),  # year 0 is a leap year
        ("0000-02-30T00:00:00Z", ["nonexistent_date", "year_zero"]),
        ("00000101", ["year_zero"]),
        ("00000101T000000Z", ["year_zero", "basic_format"]),
        ("+000000-01-01T00:00:00Z", ["year_zero"]),
        ("0001-01-01T00:00:00Z", []),
        ("0000", []),
        ("0000000000", ["unix_timestamp"]),
        ("００００-01-01T00:00:00Z", []),
    ],
)
def test_year_zero_note(s, codes):
    assert compare(s, {"fromisoformat": NO, "Date": YEAR_0}).notes == codes


@pytest.mark.parametrize(
    "s, codes",
    [
        ("+010000-01-01T00:00:00Z", ["expanded_year"]),
        ("+010000-01-01T00:00:00", ["no_offset", "expanded_year"]),
        ("+010000-01-01T00", ["no_offset", "expanded_year"]),
        ("+010000-01-01T000000", ["no_offset", "expanded_year"]),
        ("+0100000101T000000", ["no_offset", "expanded_year"]),
        ("+0100000101T000000Z", ["expanded_year"]),
        ("+010000-01-01", ["date_only", "expanded_year"]),
        ("+010000-W01-1", ["date_only", "expanded_year"]),
        ("-000001-01-01T00:00:00Z", ["expanded_year"]),
        ("+002026-03-08T10:00:00Z", ["expanded_year"]),
        ("10000-01-01", ["expanded_year"]),
        ("+10000-01-01", ["expanded_year"]),
        # dates that do not exist; the years 10000 and -4 are leap years, 10001 and -1 are not
        ("+010000-02-29", ["date_only", "expanded_year"]),
        ("+010001-02-29", ["date_only", "nonexistent_date", "expanded_year"]),
        ("+010000-02-30T00:00:00Z", ["nonexistent_date", "expanded_year"]),
        ("+0100000230T000000Z", ["nonexistent_date", "expanded_year"]),
        ("+002025-W53-1", ["date_only", "nonexistent_date", "expanded_year"]),
        ("-000004-02-29", ["date_only", "expanded_year"]),
        ("-000001-02-29", ["date_only", "nonexistent_date", "expanded_year"]),
        ("10000-02-30", ["nonexistent_date", "expanded_year"]),
        ("+010000-12-31T23:59:60", ["no_offset", "leap_second", "expanded_year"]),
        # timestamps, numbers, four-digit years and other digits
        ("-2208988800", []),
        ("+010000", []),
        ("12345-67", []),
        ("9999-12-31T00:00:00Z", []),
        ("+０１００００-01-01T00:00:00Z", []),
    ],
)
def test_expanded_year_note(s, codes):
    assert compare(s, {"fromisoformat": NO, "Date": YEAR_10000}).notes == codes


@pytest.mark.parametrize("s", ["0000-01-01T00:00:00Z", "+010000-01-01T00:00:00Z"])
def test_year_notes_only_when_python_rejects_what_another_parser_reads(s):
    # the notes say that the Python parsers reject the string
    assert compare(s, {"dateutil": Reading("fixed", T), "Date": YEAR_0, "luxon": NO}).notes == []
    assert compare(s, {"Date": YEAR_0, "dayjs": Reading("local", utc_us=YEAR_0.utc_us)}).notes == []
    assert compare(s, {"fromisoformat": NO, "Date": NO}).notes == []


@pytest.mark.parametrize(
    "s, codes",
    [
        ("2026-03-08t10:00:00z", ["lowercase_tz"]),
        ("2026-03-08t10:00:00Z", ["lowercase_tz"]),
        ("2026-03-08T10:00:00z", ["lowercase_tz"]),
        ("2026-03-08t10:00:00+08:00", ["lowercase_tz"]),
        ("2026-03-08t10:00:00", ["no_offset", "lowercase_tz"]),
        ("2026-03-08 10:00 z", ["lowercase_tz"]),
        ("2026/03/08 10:00z", ["lowercase_tz"]),
        ("2026-03-08t10z", ["lowercase_tz"]),
        ("2026-W10-7t10:00:00Z", ["lowercase_tz"]),
        ("2026-03-08t10:00:00.1234567z", ["sub_millisecond", "lowercase_tz"]),
        ("2026-03-08t24:00:00z", ["hour_24", "lowercase_tz"]),
        ("20260308t100000z", ["lowercase_tz", "basic_format"]),
        ("20260308T100000z", ["lowercase_tz", "basic_format"]),
        ("+010000-01-01t00:00:00z", ["expanded_year", "lowercase_tz"]),
        # rejected in upper case too
        ("2016-12-31t23:59:60", ["no_offset", "leap_second"]),
        ("2026-02-30t10:00:00z", ["nonexistent_date"]),
        # upper case, or no ISO 8601 letter at all
        ("2026-03-08T10:00:00Z", []),
        ("2026-03-08 10:00 cz", []),
        ("Sat 8 Mar 2026z", []),
        ("2026-03-08t", []),
        ("2026-03-08T10:00:00z\n", []),
    ],
)
def test_lowercase_tz_note(s, codes):
    assert compare(s, {"fromisoformat": NO, "luxon": Reading("fixed", T)}).notes == codes


def test_lowercase_tz_note_only_when_the_case_can_explain_the_difference():
    # pandas drops the z: same clock time, no time zone
    dropped = {"dateutil": Reading("fixed", T), "pandas": Reading("none", T)}
    assert compare("2026-03-08T10:00:00z", dropped).notes == ["lowercase_tz"]
    assert compare("2026-03-08 10:00z", dropped).notes == ["lowercase_tz"]
    # nobody rejects the t: the difference is only the missing offset
    naive_and_local = {"fromisoformat": Reading("none", T), "Date": Reading("local", T)}
    assert compare("2026-03-08t10:00:00", naive_and_local).notes == ["no_offset"]
    # all read the z as UTC: only the digits differ
    precision = {"dateutil": Reading("fixed", T_US), "luxon": Reading("fixed", T_MS)}
    assert compare("2026-03-08t10:00:00.123456z", precision).notes == ["sub_millisecond"]
