"""CLI boundary inputs and parser disagreements missing from the core examples."""

import json
import os
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from date_twinread import cli
from date_twinread.cli import UsageError, parse_tz, run
from test_libs import skip_or_fail


@pytest.fixture(autouse=True)
def node_libraries_from_tests(monkeypatch, tmp_path):
    monkeypatch.chdir(Path(__file__).parent)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def report(capsys, *args):
    code = run(["--json", *args])
    out, err = capsys.readouterr()
    return code, json.loads(out), err


def cli_in_timezone(tz, *args):
    return subprocess.run(
        [sys.executable, "-m", "date_twinread.cli", *args],
        capture_output=True, text=True, encoding="utf-8",
        env={**os.environ, "TZ": tz}, timeout=30,
    )


@pytest.mark.parametrize(
    "tz,value",
    [
        ("America/New_York", "2026-03-08 10:00 EST"),
        ("Asia/Taipei", "2026-07-01 10:00 CST"),
    ],
)
def test_dateutil_timezone_abbreviation_never_claims_machine_offset_is_fixed(tz, value):
    proc = cli_in_timezone(tz, value, "--libs", "fromisoformat,dateutil", "--json")
    assert proc.returncode == 1 and proc.stderr == ""
    group = next(g for g in json.loads(proc.stdout)["inputs"][0]["groups"] if "dateutil" in g["libraries"])
    assert group["reading"]["zone"] == "none"
    expected = "2026-03-08T10:00:00" if "EST" in value else "2026-07-01T10:00:00"
    assert group["reading"]["value"] == expected


@pytest.mark.parametrize(
    "tz,value,expected",
    [
        ("Asia/Tokyo", "10:00 JST 15-Jan-00", "2000-01-15T10:00:00"),
        ("America/New_York", "10:00 EST 01-15-00", "2000-01-15T10:00:00"),
    ],
)
def test_dateutil_year_00_suffix_does_not_turn_machine_abbreviation_into_utc(tz, value, expected):
    proc = cli_in_timezone(tz, value, "--libs", "dateutil,fromisoformat", "--json")
    assert proc.returncode == 1 and proc.stderr == ""
    group = next(g for g in json.loads(proc.stdout)["inputs"][0]["groups"] if "dateutil" in g["libraries"])
    assert group["reading"]["zone"] == "none"
    assert group["reading"]["value"] == expected


@pytest.mark.parametrize(
    "tz,value",
    [
        ("Europe/London", "2026-01-15 10:00 BST"),
    ],
)
def test_dateutil_other_season_abbreviation_is_not_utc(tz, value):
    proc = cli_in_timezone(tz, value, "--libs", "dateutil,pandas", "--json")
    assert proc.returncode == 1 and proc.stderr == ""
    group = next(g for g in json.loads(proc.stdout)["inputs"][0]["groups"] if "dateutil" in g["libraries"])
    assert group["reading"]["zone"] == "none"
    assert group["reading"]["value"] == "2026-01-15T10:00:00"


@pytest.mark.parametrize(
    "tz,value",
    [
        ("UTC", "Thu Jan 15 10:00:00 UTC 2026"),
        ("Europe/London", "2026-01-15 10:00 GMT"),
    ],
)
def test_dateutil_utc_names_match_pandas_across_machine_timezones(tz, value):
    proc = cli_in_timezone(tz, value, "--libs", "dateutil,pandas", "--json")
    assert proc.returncode == 0 and proc.stderr == ""
    doc = json.loads(proc.stdout)
    assert doc["summary"] == {"inputs": 1, "differ": 0, "exit_code": 0}
    assert doc["inputs"][0]["status"] == "same"
    assert doc["inputs"][0]["groups"][0]["libraries"] == ["dateutil", "pandas"]
    assert doc["inputs"][0]["groups"][0]["reading"] == {
        "zone": "fixed", "value": "2026-01-15T10:00:00+00:00", "in_tz": None,
    }


@pytest.mark.parametrize(
    "tz,suffix",
    [
        ("UTC", "UTC"),
        ("GMT", "GMT"),
        ("UTC", "Z"),
        ("UTC", "+00:00"),
    ],
)
def test_dateutil_explicit_zero_offset_is_fixed_in_every_machine_timezone(tz, suffix):
    value = f"2026-03-08 10:00 {suffix}"
    proc = cli_in_timezone(tz, value, "--libs", "fromisoformat,dateutil", "--json")
    assert proc.returncode in (0, 1) and proc.stderr == ""
    group = next(g for g in json.loads(proc.stdout)["inputs"][0]["groups"] if "dateutil" in g["libraries"])
    assert group["reading"]["zone"] == "fixed"
    assert group["reading"]["value"] == "2026-03-08T10:00:00+00:00"


@pytest.mark.parametrize(
    "tz,value,libraries",
    [
        ("UTC", "Thu Jan 15 10:00:00 +0000 2026", "dateutil,pandas,Date"),
        ("Etc/UTC", "Thu Jan 15 10:00:00 +0000 2026", "dateutil,pandas,Date"),
        ("UTC", "1/15/2026 10:00:00 AM +00:00", "dateutil,pandas"),
        ("Asia/Taipei", "Thu Jan 15 10:00:00 +0000 2026", "dateutil,pandas,Date"),
    ],
)
def test_reported_zero_offset_commands_agree(tz, value, libraries):
    proc = cli_in_timezone(tz, value, "--libs", libraries)
    assert proc.returncode == 0 and proc.stderr == ""
    assert f"SAME  {value}\n     Thu 2026-01-15 10:00 UTC\n" in proc.stdout
    assert "0 of 1 inputs read differently.\n" in proc.stdout


@pytest.mark.parametrize(
    "value",
    [
        "Jan 15 2026 10:00 AM +00:00",
        "10:00 +00:00 15 Jan 2026",
        "Thu Jan 15 10:00:00 -0000 2026",
        "10:00 -00:00 15 Jan 2026",
        "10:00 +00 15 Jan 2026",
    ],
)
def test_dateutil_zero_offset_with_trailing_date_or_meridiem(value):
    proc = cli_in_timezone("UTC", value, "--libs", "dateutil,fromisoformat", "--json")
    assert proc.returncode in (0, 1) and proc.stderr == ""
    group = next(g for g in json.loads(proc.stdout)["inputs"][0]["groups"] if "dateutil" in g["libraries"])
    assert group["reading"]["zone"] == "fixed"
    assert group["reading"]["value"] == "2026-01-15T10:00:00+00:00"


def test_luxon_error_truncation_keeps_json_utf8_encodable():
    value = "a" * 176 + "😀"
    proc = cli_in_timezone("UTC", value, "--libs", "fromisoformat,luxon", "--json")
    assert proc.returncode == 0 and proc.stderr == ""
    item = json.loads(proc.stdout)["inputs"][0]
    assert item["status"] == "same"
    assert item["input"] == value
    error = item["groups"][0]["errors"]["luxon"]
    assert len(error) <= 200
    assert not any(0xD800 <= ord(char) <= 0xDFFF for char in error)


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:00:00-05:00"])
def test_accepted_date_outside_python_utc_range_is_not_rejected(capsys, value):
    code, doc, err = report(capsys, "--libs", "fromisoformat,dateutil,pandas,Date", value)
    assert code == 0 and err == ""
    item = doc["inputs"][0]
    assert item["status"] == "same"
    assert len(item["groups"]) == 1
    group = item["groups"][0]
    assert group["libraries"] == ["fromisoformat", "dateutil", "pandas", "Date"]
    assert group["errors"] == {}
    assert group["reading"]["zone"] == "fixed"
    assert group["reading"]["value"] is None
    assert "outside Python datetime range" in group["reading"]["display_error"]


@pytest.mark.parametrize(
    "value,tz,expected",
    [
        ("0001-01-01T00:00:00+01:00", "Asia/Tokyo", "0001-01-01T08:18:59+09:18:59"),
        ("9999-12-31T23:00:00-05:00", "America/New_York", "9999-12-31T23:00:00-05:00"),
    ],
)
def test_out_of_range_utc_instant_still_has_displayable_local_time(capsys, value, tz, expected):
    code, doc, err = report(capsys, "--libs", "fromisoformat,Date", "--tz", tz, value)
    assert code == 0 and err == ""
    assert doc["inputs"][0]["groups"][0]["reading"]["in_tz"] == expected


def test_out_of_range_readings_show_distinct_instants_in_text_and_json(capsys):
    value = "0001-01-01T00:00:00.0001+01:00"
    code, doc, err = report(capsys, "--libs", "fromisoformat,Date", value)
    assert code == 1 and err == ""
    groups = doc["inputs"][0]["groups"]
    assert [group["libraries"] for group in groups] == [["fromisoformat"], ["Date"]]
    assert groups[0]["reading"]["display_error"] != groups[1]["reading"]["display_error"]
    assert all("epoch microseconds" in group["reading"]["display_error"] for group in groups)

    code = run(["--libs", "fromisoformat,Date", value])
    out, err = capsys.readouterr()
    assert code == 1 and err == ""
    assert "DIFF" in out and "2 different readings" in out
    assert out.count("epoch microseconds") == 2


def test_out_of_range_local_readings_show_distinct_instants_in_text_and_json(capsys):
    value = "0000-06-01T00:00:00.0001"
    code, doc, err = report(capsys, "--libs", "Date,luxon,date-fns", value)
    assert code == 1 and err == ""
    groups = doc["inputs"][0]["groups"]
    assert [group["libraries"] for group in groups] == [["Date", "luxon"], ["date-fns"]]
    assert [group["reading"]["zone"] for group in groups] == ["local", "local"]
    assert all("epoch microseconds" in group["reading"]["display_error"] for group in groups)
    assert groups[0]["reading"]["display_error"] != groups[1]["reading"]["display_error"]

    code = run(["--libs", "Date,luxon,date-fns", value])
    out, err = capsys.readouterr()
    assert code == 1 and err == ""
    assert "DIFF" in out and "2 different readings" in out
    assert out.count("epoch microseconds") == 2


@pytest.mark.parametrize("value", ["", " \t ", "NaN", "null"])
def test_empty_blank_and_null_like_strings_are_reported_as_rejected(capsys, value):
    code, doc, err = report(capsys, "--libs", "fromisoformat,Date", value)
    assert code == 0 and err == ""
    assert doc["summary"] == {"inputs": 1, "differ": 0, "exit_code": 0}
    assert doc["inputs"][0]["input"] == value
    assert doc["inputs"][0]["status"] == "same"
    assert doc["inputs"][0]["groups"][0]["libraries"] == ["fromisoformat", "Date"]
    assert doc["inputs"][0]["groups"][0]["reading"] is None
    assert all(doc["inputs"][0]["groups"][0]["errors"].values())


def test_file_keeps_whitespace_and_bom_only_at_start(capsys, tmp_path):
    path = tmp_path / "dates.txt"
    path.write_text("\ufeff2026-03-08T10:00:00Z\r\n\r\n   \r\n\ufeff2026-03-08\n", encoding="utf-8")
    code, doc, err = report(capsys, "--libs", "fromisoformat,Date", "first", "--file", str(path))
    assert code == 1 and err == ""
    assert [item["input"] for item in doc["inputs"]] == [
        "first", "2026-03-08T10:00:00Z", "   ", "\ufeff2026-03-08",
    ]
    assert doc["summary"] == {"inputs": 4, "differ": 1, "exit_code": 1}
    assert all(item["groups"][0]["reading"] is None for item in (doc["inputs"][0], doc["inputs"][2]))
    assert doc["inputs"][3]["groups"][0]["libraries"] == ["fromisoformat"]
    assert doc["inputs"][3]["groups"][1]["reading"] == {
        "zone": "local", "value": "2026-03-08T00:00:00", "in_tz": None,
    }
    assert doc["inputs"][1]["groups"][0]["reading"]["value"] == "2026-03-08T10:00:00+00:00"


def test_invalid_utf8_file_is_usage_error(capsys, tmp_path):
    path = tmp_path / "invalid.txt"
    path.write_bytes(b"2026-03-08\n\xff\n")
    code = run(["--file", str(path), "--json"])
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert "cannot read --file" in err and "utf-8" in err


def test_empty_file_without_positional_input_is_usage_error(capsys, tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("\n\r\n", encoding="utf-8")
    code = run(["--file", str(path), "--json"])
    out, err = capsys.readouterr()
    assert code == 3 and out == ""
    assert "no date strings given" in err


def test_very_long_invalid_input_is_preserved_and_errors_are_bounded(capsys):
    value = "x" * 10000
    code, doc, err = report(capsys, "--libs", "fromisoformat,dateutil,pandas,Date", value)
    assert code == 0 and err == ""
    assert doc["inputs"][0]["input"] == value
    assert doc["inputs"][0]["status"] == "same"
    errors = doc["inputs"][0]["groups"][0]["errors"]
    assert set(errors) == {"fromisoformat", "dateutil", "pandas", "Date"}
    assert all(0 < len(message) <= 200 and "\n" not in message for message in errors.values())


def test_fullwidth_digits_expose_python_js_disagreement(capsys):
    value = "２０２６-０３-０８"
    code, doc, err = report(capsys, value)
    missing = [
        lib for lib in doc["libraries"]
        if lib["name"] in {"dayjs", "luxon", "date-fns"} and lib["status"] != "ok"
    ]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    assert code == 1 and err == ""
    assert doc["summary"] == {"inputs": 1, "differ": 1, "exit_code": 1}
    item = doc["inputs"][0]
    assert item["input"] == value
    accepted = [group for group in item["groups"] if group["reading"] is not None]
    rejected = [group for group in item["groups"] if group["reading"] is None]
    assert len(accepted) == len(rejected) == 1
    assert accepted[0]["libraries"] == ["dateutil", "pandas"]
    assert accepted[0]["reading"]["value"] == "2026-03-08T00:00:00"
    assert rejected[0]["libraries"] == ["fromisoformat", "Date", "dayjs", "luxon", "date-fns"]
    assert set(rejected[0]["errors"]) == set(rejected[0]["libraries"])


@pytest.mark.parametrize("value", ["2026－03－08", "2026-03-08T10:00:00＋08:00"])
def test_fullwidth_punctuation_is_not_silently_normalized(capsys, value):
    code, doc, err = report(capsys, "--libs", "fromisoformat,dateutil,Date", value)
    assert code == 0 and err == ""
    assert doc["inputs"][0]["input"] == value
    assert doc["inputs"][0]["groups"][0]["reading"] is None
    assert set(doc["inputs"][0]["groups"][0]["errors"]) == {"fromisoformat", "dateutil", "Date"}


def test_timezone_display_distinguishes_fall_dst_fold(capsys):
    values = ["2026-11-01T05:30:00Z", "2026-11-01T06:30:00Z"]
    code, doc, err = report(capsys, "--libs", "Date,fromisoformat", "--tz", "America/New_York", *values)
    assert code == 0 and err == ""
    assert [lib["name"] for lib in doc["libraries"]] == ["fromisoformat", "Date"]
    assert doc["summary"] == {"inputs": 2, "differ": 0, "exit_code": 0}
    assert [item["groups"][0]["reading"]["in_tz"] for item in doc["inputs"]] == [
        "2026-11-01T01:30:00-04:00", "2026-11-01T01:30:00-05:00",
    ]
    assert [item["groups"][0]["reading"]["value"] for item in doc["inputs"]] == [
        "2026-11-01T05:30:00+00:00", "2026-11-01T06:30:00+00:00",
    ]


def test_invalid_offset_is_rejected_but_valid_near_limit_is_converted(capsys):
    code, doc, err = report(
        capsys, "--libs", "fromisoformat,Date",
        "2026-03-08T10:00:00+99:99", "2026-03-08T10:00:00+23:59",
    )
    assert code == 0 and err == ""
    bad, good = doc["inputs"]
    assert bad["groups"][0]["reading"] is None
    assert set(bad["groups"][0]["errors"]) == {"fromisoformat", "Date"}
    assert good["groups"][0]["reading"]["value"] == "2026-03-07T10:01:00+00:00"
    assert doc["summary"] == {"inputs": 2, "differ": 0, "exit_code": 0}


def test_case_sensitive_flags_report_the_offending_value(capsys):
    for args, expected in [
        (["--libs", "fromisoformat,DATE", "2026-03-08"], "DATE"),
        (["--tz", "asia/taipei", "2026-03-08"], "asia/taipei"),
    ]:
        code = run(args)
        out, err = capsys.readouterr()
        assert code == 3 and out == ""
        assert expected in err


def test_parse_tz_requires_exact_iana_case_even_if_zoneinfo_accepts_alias(monkeypatch):
    monkeypatch.setattr(cli, "ZoneInfo", lambda name: ZoneInfo("Asia/Taipei"))
    with pytest.raises(UsageError, match="^unknown time zone: asia/taipei$"):
        parse_tz("asia/taipei")
    assert parse_tz("Asia/Taipei").key == "Asia/Taipei"


@pytest.mark.parametrize("layout", ["{y}-{m}-{d}", "{y}{m}{d}", "{y}/{m}/{d}", "{m}/{d}/{y}"])
@pytest.mark.parametrize(
    "y,m,d,rolled",
    [("2023", "02", "29", "2023-03-01"), ("2026", "04", "31", "2026-05-01"), ("2024", "02", "29", None)],
)
def test_rolled_over_date_is_marked_nonexistent_in_every_layout(capsys, layout, y, m, d, rolled):
    code, doc, err = report(capsys, "--libs", "dateutil,pandas,dayjs", layout.format(y=y, m=m, d=d))
    dayjs = next(lib for lib in doc["libraries"] if lib["name"] == "dayjs")
    if dayjs["status"] != "ok":
        skip_or_fail(f"dayjs: {dayjs['reason']}")
    assert code == 1 and err == ""
    item = doc["inputs"][0]
    readings = {name: group["reading"] for group in item["groups"] for name in group["libraries"]}
    marked = "nonexistent_date" in [note["code"] for note in item["notes"]]
    if rolled:
        assert readings["dateutil"] is None and readings["pandas"] is None
        assert readings["dayjs"]["value"] == f"{rolled}T00:00:00"
        assert marked
    else:
        assert all(reading["value"] == f"{y}-{m}-{d}T00:00:00" for reading in readings.values())
        assert not marked


@pytest.mark.parametrize(
    "value,expected,codes",
    [
        ("01/02/2026", {"dateutil": ("none", "2026-01-02T00:00:00"), "Date": ("local", "2026-01-02T00:00:00")},
         ["slash_date"]),
        ("13/02/2026", {"dateutil": ("none", "2026-02-13T00:00:00"), "Date": None}, ["day_first_date"]),
        ("2026-03-08T00:00:00",
         {"dateutil": ("none", "2026-03-08T00:00:00"), "Date": ("local", "2026-03-08T00:00:00")}, ["no_offset"]),
        ("2026-03-08T00", {"dateutil": ("none", "2026-03-08T00:00:00"), "Date": None}, ["no_offset"]),
        # -05:00 moves both to the next UTC day; the readings agree, so there is no note
        ("2026-03-07T23:30:00-05:00",
         {"dateutil": ("fixed", "2026-03-08T04:30:00+00:00"), "Date": ("fixed", "2026-03-08T04:30:00+00:00")}, []),
        ("Sat Mar 07 2026 23:30:00 GMT-0500 (Eastern Standard Time)",
         {"dateutil": None, "Date": ("fixed", "2026-03-08T04:30:00+00:00")}, []),
    ],
)
def test_python_and_js_readings_with_matching_notes(capsys, value, expected, codes):
    code, doc, err = report(capsys, "--libs", "dateutil,Date", value)
    if code == 2:
        skip_or_fail("node not found")
    item = doc["inputs"][0]
    readings = {
        name: group["reading"] and (group["reading"]["zone"], group["reading"]["value"])
        for group in item["groups"] for name in group["libraries"]
    }
    assert err == "" and readings == expected
    assert [note["code"] for note in item["notes"]] == codes


@pytest.mark.parametrize(
    "value,expected,codes",
    [
        # no parser reads a timestamp string as one; dayjs takes the digits for year, month, day and hour
        ("1772964000", {"dateutil": None, "Date": None, "dayjs": ("local", "1780-01-09T00:00:00")},
         ["unix_timestamp"]),
        ("1772964000000", {"dateutil": None, "Date": None, "dayjs": ("local", "1780-01-09T00:00:00")},
         ["unix_timestamp"]),
        ("2026-03-08T10:00:00.123456Z",
         {"dateutil": ("fixed", "2026-03-08T10:00:00.123456+00:00"), "Date": ("fixed", "2026-03-08T10:00:00.123000+00:00"),
          "dayjs": ("fixed", "2026-03-08T10:00:00.123000+00:00")}, ["sub_millisecond"]),
        ("20260308T100000.123456Z",
         {"dateutil": ("fixed", "2026-03-08T10:00:00.123456+00:00"), "Date": None, "dayjs": None}, ["sub_millisecond"]),
        # dateutil takes the last number for the year
        ("26-03-08", {"dateutil": ("none", "2008-03-26T00:00:00"), "Date": None, "dayjs": None}, ["two_digit_year"]),
        ("Mar 8 26", {"dateutil": ("none", "2026-03-08T00:00:00"), "Date": ("local", "2026-03-08T00:00:00"),
                      "dayjs": ("local", "2026-03-08T00:00:00")}, []),
    ],
)
def test_timestamp_microsecond_and_two_digit_year_readings(capsys, value, expected, codes):
    code, doc, err = report(capsys, "--libs", "dateutil,Date,dayjs", value)
    missing = [lib for lib in doc["libraries"] if lib["status"] != "ok"]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    item = doc["inputs"][0]
    readings = {
        name: group["reading"] and (group["reading"]["zone"], group["reading"]["value"])
        for group in item["groups"] for name in group["libraries"]
    }
    assert code == 1 and err == "" and readings == expected
    assert [note["code"] for note in item["notes"]] == codes


def test_timestamp_note_shows_the_moment_in_text_and_json(capsys):
    args = ["--libs", "fromisoformat,dayjs", "1772964000", "1772964000123"]
    code, doc, _ = report(capsys, *args)
    if code == 2:
        skip_or_fail("dayjs not available")
    texts = [item["notes"][0]["text"] for item in doc["inputs"]]
    assert "2026-03-08T10:00:00Z" in texts[0] and "2026-03-08T10:00:00.123Z" in texts[1]
    run(args)
    out, _ = capsys.readouterr()
    assert all(f"  note: {text}\n" in out for text in texts)


@pytest.mark.parametrize(
    "value,expected,codes",
    [
        # the end of the day is the next midnight, here in the next year
        ("2026-12-31T24:00:00", {"dateutil": None, "dayjs": ("local", "2027-01-01T00:00:00"),
                                 "luxon": ("local", "2027-01-01T00:00:00")}, ["no_offset", "hour_24"]),
        ("20261231T240000", {"dateutil": None, "dayjs": ("local", "2027-01-01T00:00:00"),
                             "luxon": ("local", "2027-01-01T00:00:00")}, ["no_offset", "hour_24"]),
        ("20261231T240000Z", {"dateutil": None, "dayjs": None, "luxon": ("fixed", "2027-01-01T00:00:00+00:00")},
         ["hour_24"]),
        ("2016-12-31T23:59:60", {"dateutil": None, "dayjs": ("local", "2017-01-01T00:00:00"), "luxon": None},
         ["no_offset", "leap_second"]),
        ("99-12-31", {"dateutil": ("none", "1999-12-31T00:00:00"), "dayjs": ("local", "1999-12-31T00:00:00"),
                      "luxon": None}, ["two_digit_year"]),
        ("99-02-30", {"dateutil": None, "dayjs": ("local", "1999-03-02T00:00:00"), "luxon": None},
         ["nonexistent_date", "two_digit_year"]),
    ],
)
def test_midnight_leap_second_and_two_digit_year_readings(capsys, value, expected, codes):
    code, doc, err = report(capsys, "--libs", "dateutil,dayjs,luxon", value)
    missing = [lib for lib in doc["libraries"] if lib["status"] != "ok"]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    item = doc["inputs"][0]
    readings = {
        name: group["reading"] and (group["reading"]["zone"], group["reading"]["value"])
        for group in item["groups"] for name in group["libraries"]
    }
    assert code == 1 and err == "" and readings == expected
    assert [note["code"] for note in item["notes"]] == codes


NO_ZONE_AND_LOCAL = {"fromisoformat": "none", "Date": "fixed", "dayjs": "local", "luxon": "local", "date-fns": "local"}


@pytest.mark.parametrize(
    "value,expected,codes",
    [
        # Date and dayjs take the digits for the year 86400
        ("-86400", {"fromisoformat": None, "Date": ("local", None), "dayjs": ("local", None),
                    "luxon": None, "date-fns": None}, ["unix_timestamp"]),
        ("2026-W01-1", {"fromisoformat": ("none", "2025-12-29T00:00:00"), "Date": None, "dayjs": None,
                        "luxon": ("local", "2025-12-29T00:00:00"), "date-fns": ("local", "2025-12-29T00:00:00")},
         ["date_only"]),
        # 2025 has 52 weeks: date-fns rolls over into 2026-W01
        ("2025-W53-1", {"fromisoformat": None, "Date": None, "dayjs": None, "luxon": None,
                        "date-fns": ("local", "2025-12-29T00:00:00")}, ["date_only", "nonexistent_date"]),
        ("0001-01-01", {"fromisoformat": ("none", "0001-01-01T00:00:00"), "Date": ("fixed", "0001-01-01T00:00:00+00:00"),
                        "dayjs": ("local", "1901-01-01T00:00:00"), "luxon": ("local", "0001-01-01T00:00:00"),
                        "date-fns": ("local", "0001-01-01T00:00:00")}, ["date_only", "early_year"]),
        ("9999-12-31", {name: (zone, "9999-12-31T00:00:00" + ("+00:00" if zone == "fixed" else ""))
                        for name, zone in NO_ZONE_AND_LOCAL.items()}, ["date_only"]),
    ],
)
def test_negative_timestamp_week_date_and_extreme_year_readings(capsys, value, expected, codes):
    args = ["--libs", ",".join(NO_ZONE_AND_LOCAL), value]
    code, doc, err = report(capsys, *args)
    missing = [lib for lib in doc["libraries"] if lib["status"] != "ok"]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    item = doc["inputs"][0]
    readings = {
        name: group["reading"] and (group["reading"]["zone"], group["reading"]["value"])
        for group in item["groups"] for name in group["libraries"]
    }
    assert code == 1 and err == "" and readings == expected
    assert [note["code"] for note in item["notes"]] == codes
    # the text report shows the same groups and notes
    assert run(args) == 1
    out, _ = capsys.readouterr()
    assert f"DIFF  {value}  {len(item['groups'])} different readings\n" in out
    assert all(f"  {group['label']}  {', '.join(group['libraries'])}" in out for group in item["groups"])
    assert all(f"  note: {note['text']}\n" in out for note in item["notes"])


@pytest.mark.parametrize(
    "value,expected,codes",
    [
        ("20260401T120000Z",
         {**dict.fromkeys(["fromisoformat", "dateutil", "pandas", "luxon", "date-fns"], "2026-04-01T12:00:00+00:00"),
          "Date": None, "dayjs": None}, ["basic_format"]),
        # date-fns reads the seconds as a float: enough nines become the next second, here the next day
        ("2026-04-01T23:59:59.9999999Z",
         {**dict.fromkeys(["fromisoformat", "dateutil", "pandas"], "2026-04-01T23:59:59.999999+00:00"),
          **dict.fromkeys(["Date", "dayjs", "luxon"], "2026-04-01T23:59:59.999000+00:00"),
          "date-fns": "2026-04-02T00:00:00+00:00"}, ["sub_millisecond", "rounded_up"]),
        # with six nines it does so only before 1970
        ("1969-12-31T23:59:59.999999Z",
         {**dict.fromkeys(["fromisoformat", "dateutil", "pandas"], "1969-12-31T23:59:59.999999+00:00"),
          **dict.fromkeys(["Date", "dayjs", "luxon"], "1969-12-31T23:59:59.999000+00:00"),
          "date-fns": "1970-01-01T00:00:00+00:00"}, ["sub_millisecond", "rounded_up"]),
        ("2026-04-01T23:59:59.999999Z",
         {**dict.fromkeys(["fromisoformat", "dateutil", "pandas"], "2026-04-01T23:59:59.999999+00:00"),
          **dict.fromkeys(["Date", "dayjs", "luxon", "date-fns"], "2026-04-01T23:59:59.999000+00:00")},
         ["sub_millisecond"]),
        # a Wednesday: every parser that accepts it ignores the "Mon"
        ("Mon, 01 Apr 2026 12:00:00 GMT",
         {**dict.fromkeys(["dateutil", "pandas", "Date", "dayjs"], "2026-04-01T12:00:00+00:00"),
          "fromisoformat": None, "luxon": None, "date-fns": None}, ["weekday_mismatch"]),
    ],
)
def test_basic_format_rounded_fraction_and_weekday_readings(capsys, value, expected, codes):
    code, doc, err = report(capsys, value)
    missing = [lib for lib in doc["libraries"] if lib["status"] != "ok"]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    item = doc["inputs"][0]
    readings = {name: group["reading"] and group["reading"]["value"]
                for group in item["groups"] for name in group["libraries"]}
    assert code == 1 and err == "" and readings == expected
    assert [note["code"] for note in item["notes"]] == codes


PYTHON = ["fromisoformat", "dateutil", "pandas"]


@pytest.mark.parametrize(
    "value,expected,codes",
    [
        # second 60 moves dayjs, which already moved the year by 1900, into the next year
        ("0099-12-31T23:59:60", {"dayjs": ("local", "2000-01-01T00:00:00")},
         ["no_offset", "leap_second", "early_year"]),
        ("20161231235960", {"dayjs": ("local", "2017-01-01T00:00:00")}, ["leap_second"]),
        ("0000-01-01T00:00:00Z", dict.fromkeys(["Date", "dayjs", "luxon", "date-fns"], ("fixed", None)),
         ["year_zero"]),
        ("+010000-01-01T00:00:00Z", dict.fromkeys(["Date", "dayjs", "luxon", "date-fns"], ("fixed", None)),
         ["expanded_year"]),
        # year 10000 is a leap year: rolls over to March 1
        ("+010000-02-30", dict.fromkeys(["Date", "dayjs"], ("fixed", None)),
         ["date_only", "nonexistent_date", "expanded_year"]),
        ("+002026-03-08T10:00:00",
         dict.fromkeys(["Date", "dayjs", "luxon", "date-fns"], ("local", "2026-03-08T10:00:00")),
         ["no_offset", "expanded_year"]),
        # pandas drops the lowercase z
        ("2026-03-08t10:00:00z",
         {**dict.fromkeys(["dateutil", "Date", "dayjs", "luxon"], ("fixed", "2026-03-08T10:00:00+00:00")),
          "pandas": ("none", "2026-03-08T10:00:00")}, ["lowercase_tz"]),
        ("2026-03-08t10:00:00Z",
         dict.fromkeys([*PYTHON, "Date", "dayjs", "luxon"], ("fixed", "2026-03-08T10:00:00+00:00")),
         ["lowercase_tz"]),
    ],
)
def test_leap_second_extreme_year_and_lowercase_readings(capsys, value, expected, codes):
    code, doc, err = report(capsys, value)
    missing = [lib for lib in doc["libraries"] if lib["status"] != "ok"]
    if missing:
        skip_or_fail(", ".join(f"{lib['name']}: {lib['reason']}" for lib in missing))
    item = doc["inputs"][0]
    accepted = {
        name: (group["reading"]["zone"], group["reading"]["value"])
        for group in item["groups"] if group["reading"] for name in group["libraries"]
    }
    assert code == 1 and err == "" and accepted == expected
    assert [note["code"] for note in item["notes"]] == codes
