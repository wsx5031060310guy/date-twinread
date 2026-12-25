"""ISO 8601 ordinal dates, RFC 2822 weekdays and ambiguous time zone abbreviations."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from date_twinread.cli import run
from date_twinread.compare import Reading, compare, note_text
from test_libs import skip_or_fail

NO = Reading(error="nope")
T = Reading("local", datetime(2026, 3, 8, 10, 0))
PYTHON_US = ["dateutil", "pandas", "Date", "dayjs"]


@pytest.fixture(autouse=True)
def node_libraries_from_tests(monkeypatch, tmp_path):
    monkeypatch.chdir(Path(__file__).parent)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def codes(s):
    return compare(s, {"fromisoformat": NO, "dayjs": T}).notes


@pytest.mark.parametrize(
    "s, expected",
    [
        ("2026-060", ["ordinal_date"]),
        ("2026060", ["ordinal_date"]),
        ("2026-060Z", ["ordinal_date"]),
        ("2026-365", ["ordinal_date"]),
        ("2024-366", ["ordinal_date"]),
        ("2000-366", ["ordinal_date"]),
        ("2026-366", ["ordinal_date", "nonexistent_date"]),
        ("2026366", ["ordinal_date", "nonexistent_date"]),
        ("1900-366", ["ordinal_date", "nonexistent_date"]),
        ("2026-000", ["ordinal_date", "nonexistent_date"]),
        ("2024-367", ["ordinal_date", "nonexistent_date"]),
        ("2026-366T10:00:00", ["no_offset", "ordinal_date", "nonexistent_date"]),
        ("2026-060T10:00:00Z", ["ordinal_date"]),
        ("2026060T100000Z", ["ordinal_date"]),
        ("2026-060T10", ["no_offset", "ordinal_date"]),
        ("2026060T1000", ["no_offset", "ordinal_date"]),
        ("2026060T24", ["no_offset", "ordinal_date", "hour_24"]),
        ("2026060T235960Z", ["ordinal_date", "leap_second"]),
        ("2026-060T100000.123456Z", ["ordinal_date", "sub_millisecond"]),
        ("2026-060t10:00:00Z", ["ordinal_date", "lowercase_tz"]),
        ("+010000-060", ["ordinal_date", "expanded_year"]),
        ("+010000060T00Z", ["ordinal_date", "expanded_year"]),
        ("+010001-366", ["ordinal_date", "nonexistent_date", "expanded_year"]),
        # year 0 is not an expanded year
        ("0000060", ["ordinal_date", "year_zero"]),
        ("0000-060", ["ordinal_date", "year_zero"]),
        ("0000060T00Z", ["ordinal_date", "year_zero"]),
        ("+000000060T00Z", ["ordinal_date", "year_zero"]),
        ("-000000060T00Z", ["ordinal_date", "year_zero"]),
        ("+000000-060", ["ordinal_date", "year_zero"]),
        ("+000001060T00Z", ["ordinal_date", "expanded_year"]),
        # not an ordinal date
        ("0000000", []),
        ("+000000060", []),
        ("1234567", []),
        ("2026000", []),
        ("2026-06", []),
        ("2026-0601", []),
        ("2026-060-01", []),
        ("-202606012", ["unix_timestamp"]),
        ("x2026-060", []),
        ("２０２６-060", []),
    ],
)
def test_ordinal_date_note(s, expected):
    assert codes(s) == expected


def test_early_year_note_for_a_compact_ordinal_date():
    moved = Reading("local", datetime(1999, 5, 31))
    assert compare("0099060", {"fromisoformat": NO, "dayjs": moved}).notes == ["ordinal_date", "early_year"]


@pytest.mark.parametrize(
    "s, expected",
    [
        # 2026-04-01 is a Wednesday
        ("Monday, 01 Apr 2026 12:00:00 GMT", ["weekday_mismatch"]),
        ("Mon 01 Apr 2026 12:00:00 GMT", ["weekday_mismatch"]),
        ("Monday, 1 April 2026", ["weekday_mismatch"]),
        ("Wednesday, 01 April 2026 12:00:00 GMT", []),
        ("Wed 01 Apr 2026", []),
        ("Monkey 01 Apr 2026", []),
        ("Mon, 01 Aprx 2026", []),
        # 10 is the hour, not a year
        ("Mon, 01 Apr 10:00", ["no_offset"]),
        # no weekday to check, but Date and dayjs roll the date over
        ("Mon, 31 Apr 2026 12:00:00 GMT", ["nonexistent_date"]),
        ("Fri, 31 Apr 2026 12:00:00 GMT", ["nonexistent_date"]),
        ("31 Apr 2026", ["nonexistent_date"]),
        ("Sun, 29 Feb 2026 12:00:00", ["no_offset", "nonexistent_date"]),
        ("Sun, 29 Feb 26 12:00:00 GMT", ["nonexistent_date"]),
        ("29 Feb 2024", []),
        # exists in 2000, not in 1900
        ("29 Feb 00", []),
    ],
)
def test_rfc_2822_weekday_and_nonexistent_date_notes(s, expected):
    assert codes(s) == expected


@pytest.mark.parametrize(
    "s, expected",
    [
        ("Sun, 08 Mar 2026 10:00:00 CST", ["ambiguous_zone"]),
        ("Sun, 08 Mar 2026 10:00:00 cst", ["ambiguous_zone"]),
        ("Sun, 08 Mar 2026 10:00:00 IST", ["ambiguous_zone"]),
        ("Mon, 08 Mar 2026 10:00:00 CST", ["ambiguous_zone", "weekday_mismatch"]),
        ("2026-03-08 10:00 AM CST", ["ambiguous_zone"]),
        ("2026-03-08T10:00:00.123IST", ["ambiguous_zone"]),
        ("Sun Mar  8 10:00:00 CST 2026", ["ambiguous_zone"]),
        # an offset settles it, and other words are not these abbreviations
        ("Sun, 08 Mar 2026 10:00:00 -0600 (CST)", []),
        ("2026-03-08T10:00:00-06:00 CST", []),
        ("2026-03-08 10:00:00 +05:30 IST", []),
        ("2026-03-08 10:00:00 GMT+5:30 IST", []),
        ("2026-03-08 10:00:00 -06:00:00 CST", []),
        ("2026-03-08 10:00:00 -6:00:00 CST", []),
        ("2026-03-08 10:00:00 -0600 CST", []),
        # not an offset, although a hyphen and a colon come before the time
        ("2026-03-08:10:00:00 CST", ["ambiguous_zone"]),
        ("2026-03-08 10:00 CSTX", ["no_offset"]),
        ("2026-03-08 10:00 EST", ["no_offset"]),
        ("2026-03-08 10:00 GMT", []),
    ],
)
def test_ambiguous_zone_note(s, expected):
    assert codes(s) == expected


@pytest.mark.parametrize(
    "s, named, other",
    [
        ("Sun, 08 Mar 2026 10:00:00 CST", ["UTC-06:00", "UTC+08:00"], "India"),
        ("Sun, 08 Mar 2026 10:00:00 ist", ["UTC+05:30", "UTC+01:00", "UTC+02:00"], "China"),
    ],
)
def test_ambiguous_zone_text_lists_the_meanings_of_that_abbreviation(s, named, other):
    text = note_text("ambiguous_zone", s)
    assert all(offset in text for offset in named) and other not in text


@pytest.mark.parametrize(
    "value, expected, notes",
    [
        ("2026-060", {**dict.fromkeys(["luxon", "date-fns"], ("local", "2026-03-01T00:00:00")),
                      "dayjs": ("local", "2026-05-31T00:00:00")}, ["ordinal_date"]),
        ("2026-366", {"dayjs": ("local", "2028-12-06T00:00:00")}, ["ordinal_date", "nonexistent_date"]),
        ("Monday, 01 April 2026 12:00:00 GMT",
         dict.fromkeys(PYTHON_US, ("fixed", "2026-04-01T12:00:00+00:00")), ["weekday_mismatch"]),
        ("Mon, 31 Apr 2026 12:00:00 GMT",
         dict.fromkeys(["Date", "dayjs"], ("fixed", "2026-05-01T12:00:00+00:00")), ["nonexistent_date"]),
        ("Mon, 08 Mar 2026 10:00:00 CST",
         {**dict.fromkeys(["Date", "dayjs"], ("fixed", "2026-03-08T16:00:00+00:00")),
          "dateutil": ("none", "2026-03-08T10:00:00")}, ["ambiguous_zone", "weekday_mismatch"]),
        ("Sun, 08 Mar 2026 10:00:00 IST", {"dateutil": ("none", "2026-03-08T10:00:00")}, ["ambiguous_zone"]),
    ],
)
def test_real_parser_readings_and_notes(capsys, value, expected, notes):
    code = run(["--json", value])
    out, err = capsys.readouterr()
    doc = json.loads(out)
    missing = [lib for lib in doc["libraries"] if lib["status"] != "ok"]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    item = doc["inputs"][0]
    accepted = {
        name: (group["reading"]["zone"], group["reading"]["value"])
        for group in item["groups"] if group["reading"] for name in group["libraries"]
    }
    assert code == 1 and err == "" and accepted == expected
    assert [note["code"] for note in item["notes"]] == notes
