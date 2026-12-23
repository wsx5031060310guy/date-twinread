"""Grouping, group order, difference kinds and notes on synthetic readings."""

from datetime import datetime

import pytest

from date_twinread.compare import Reading, compare, difference_kind, group_readings, notes_for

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
