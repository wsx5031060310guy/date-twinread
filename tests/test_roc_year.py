"""Dates that may have an ROC (Minguo) calendar year: 115/12/25 is 2026-12-25. All data is made up."""

import json
import re
from datetime import date, timedelta
from itertools import product

import pytest

from date_twinread.cli import run
from date_twinread.compare import Reading, compare, note_text, notes_for, roc_conversion, roc_date
from date_twinread.csv_input import ROC_PYTHON, find_roc_years, read_column

MAYBE = "this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year minus 1911"
HEADING = "possible ROC years:"


def roc_note(value):
    """The roc_year note of a value, also when every parser rejects it."""
    result = compare(value, {name: Reading(error="no") for name in ("dateutil", "pandas")})
    assert result.status == "same"
    texts = [note_text(code, value) for code in result.notes]
    assert result.notes == (["roc_year"] if texts else [])
    assert ("roc_year" in notes_for(value)) == bool(texts)
    return texts[0] if texts else None


def roc_to_date():
    names = {}
    exec(ROC_PYTHON, names)
    return names["roc_to_date"]


# --- one string --------------------------------------------------------------


@pytest.mark.parametrize("value,gregorian", [
    ("115/12/25", "2026-12-25"), ("115-12-25", "2026-12-25"), ("115.1.5", "2026-01-05"), ("115/01/05", "2026-01-05"),
    ("115/1/15", "2026-01-15"), ("113/2/29", "2024-02-29"), ("100/1/1", "2011-01-01"), ("199/12/31", "2110-12-31"),
    (" 115/12/25 ", "2026-12-25"), ("0115/12/25", "2026-12-25"), ("0115-01-05", "2026-01-05"), ("民國0115年1月5日", "2026-01-05"),
    ("民國115年12月25日", "2026-12-25"), ("民國 115 年 1 月 5 日", "2026-01-05"), ("中華民國99年1月5日", "2010-01-05"),
    ("民國115/12/25", "2026-12-25"), ("民國099-01-05", "2010-01-05"),
])
def test_note_gives_the_gregorian_date(value, gregorian):
    assert roc_note(value) == f"{MAYBE}; if so, it is {gregorian} in the Gregorian calendar"
    assert roc_to_date()(value).isoformat() == gregorian


# 104 is a leap year, but 104 + 1911 is not: parsers accept 104/2/29
@pytest.mark.parametrize("value,missing", [
    ("114/2/29", "2025-02-29"), ("104/2/29", "2015-02-29"), ("115/4/31", "2026-04-31"), ("民國114年2月29日", "2025-02-29"),
])
def test_a_date_that_does_not_exist_is_not_converted(value, missing):
    assert roc_note(value) == f"{MAYBE}; if so, the date does not exist: there is no {missing} in the Gregorian calendar"
    with pytest.raises(ValueError):
        roc_to_date()(value)


@pytest.mark.parametrize("value", [
    "2026-12-25", "12/25/2026", "99/12/25", "200/1/1", "115/13/1", "192.168.1.1", "115/12/25/3",
    "099/12/25", "115/0/5", "115/12/0", "115/12/32", "115/12-25", "115/01/5", "115/1/05", "0099/12/25", "00115/12/25", "1115/12/25",
    "115/12", "115/12/251", "-115/12/25", "115/12/25 10:30", "１１５/12/25", "115年12月25日",
    "民國0年1月1日", "民國115年13月1日", "民國2026年12月25日", "民國前1年1月1日", "", " ",
])
def test_no_note(value):
    assert roc_note(value) is None


def test_two_digit_year_keeps_its_own_note():
    assert notes_for("99-12-25") == ["two_digit_year"]
    assert notes_for("99/12/25") == ["slash_date"]


def test_text_and_json_of_single_strings(capsys):
    argv = ["115/12/25", "民國115年12月25日", "2026-12-25", "--libs", "dateutil,pandas"]
    line = f"  note: {MAYBE}; if so, it is 2026-12-25 in the Gregorian calendar\n"
    assert run(argv) == 0  # the parsers agree: the note does not change that
    out = capsys.readouterr().out
    assert f"SAME  115/12/25\n     Wed 0115-12-25 00:00, no time zone\n{line}\n" in out
    assert f"SAME  民國115年12月25日\n     rejected by every parser\n{line}\n" in out
    assert out.count("note:") == 2
    assert run([*argv, "--json"]) == 0
    inputs = json.loads(capsys.readouterr().out)["inputs"]
    note = {"code": "roc_year", "text": line.removeprefix("  note: ").strip()}
    assert [i["notes"] for i in inputs] == [[note], [note], []]
    assert run(["115/12/25", "--libs", "fromisoformat,dateutil"]) == 1
    assert line in capsys.readouterr().out


# --- a CSV column ------------------------------------------------------------


@pytest.fixture
def report(capsys, tmp_path):
    """Run --csv on the values; returns (exit code, text, the csv block of the JSON report)."""
    def call(values, libs="dateutil,pandas"):
        path = tmp_path / "input.csv"
        path.write_text("id,at\n" + "".join(f"{i},{v}\n" for i, v in enumerate(values, 1)), encoding="utf-8")
        argv = ["--csv", str(path), "--column", "at", "--libs", libs]
        code = run(argv)
        out = capsys.readouterr().out
        assert run([*argv, "--json"]) == code
        return code, out, json.loads(capsys.readouterr().out)["csv"]
    return call


def roc_days(number, separator="/"):
    days = (date(2024, 1, 1) + timedelta(days=i) for i in range(number))
    return [separator.join((str(d.year - 1911), str(d.month), str(d.day))) for d in days]


def test_1000_rows_are_reported_once(report):
    code, out, data = report(roc_days(1000))
    assert code == 0
    assert (out.count(HEADING), out.count(MAYBE), out.count("def roc_to_date")) == (1, 1, 1)
    assert f"{HEADING} every value looks like one (1000 of 1000 rows, lines 2, 3, 4, 5, 6, ...)\n" in out
    assert "  113/1/1 (line 2) would be 2024-01-01\n  113/1/2 (line 3) would be 2024-01-02\n" in out
    assert "WARNING" not in out and "note:" not in out
    roc = data["roc_year"]
    assert (roc["status"], roc["rows"], roc["lines"]) == ("all", 1000, [2, 3, 4, 5, 6])
    assert roc["examples"][2] == {"input": "113/1/3", "line": 4, "gregorian": "2024-01-03", "exists": True}
    assert roc["four_digit_year"] == {"rows": 0, "lines": [], "example": None}


def test_rows_with_four_digit_years_are_pointed_out(report):
    values = roc_days(995)
    for index, value in ((10, "2026-12-25"), (200, "2026/1/5"), (300, "12/25/2026"), (400, "20261225"),
                         (990, "2026年12月25日")):
        values.insert(index, value)
    _, out, data = report(values)
    assert f"{HEADING} most values look like one (995 of 1000 rows, " in out
    assert ("  WARNING, the column also has four-digit years: 5 rows (lines 12, 202, 302, 402, 992), "
            "for example 2026-12-25; do not add 1911 to these\n") in out
    assert out.count(MAYBE) == 1
    assert data["roc_year"]["four_digit_year"] == {"rows": 5, "lines": [12, 202, 302, 402, 992], "example": "2026-12-25"}
    assert data["roc_year"]["other"]["rows"] == 0


def test_zero_padded_years_are_the_same_years(report):
    _, out, data = report(["0115/12/25", "115/12/25", "0099/12/25", "12/25/0115", "01151225"])
    roc = data["roc_year"]
    assert [e["gregorian"] for e in roc["examples"]] == ["2026-12-25", "2026-12-25"]
    assert (roc["rows"], roc["four_digit_year"]["rows"], roc["other"]["rows"]) == (2, 0, 3)
    assert "do not add 1911" not in out


def test_one_odd_row_does_not_make_an_roc_column(report):
    values = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(999)]
    values.insert(500, "115/12/25")
    _, out, data = report(values)
    assert f"{HEADING} only some values look like one, not the column as a whole (1 of 1000 rows, line 502)\n" in out
    assert "every value" not in out and "most values" not in out and "def roc_to_date" not in out
    assert (data["roc_year"]["status"], data["roc_year"]["python"]) == ("some", None)


@pytest.mark.parametrize("values,status", [
    (["115/12/25", "2026-12-25"], "some"), (["115/12/25", "115/12/25", "2026-12-25"], "most"),
    (["115/12/25", "", "  "], "all"), (["115/12/25", "99/12/25", "115-1-5"], "most"),
])
def test_status_counts_rows_that_are_not_blank(report, values, status):
    assert report(values)[2]["roc_year"]["status"] == status


def test_dates_that_do_not_exist_and_other_rows(report):
    _, out, data = report(["115/12/25", "115/1/5", "115/1/6", "115/1/7", "114/2/29", "99/12/25"])
    assert "  not a real date after conversion: 1 row (line 6), for example 114/2/29: there is no 2025-02-29\n" in out
    assert "  written another way: 1 row (line 7)\n" in out
    roc = data["roc_year"]
    assert roc["nonexistent"] == {"rows": 1, "lines": [6], "example": "114/2/29"}
    assert roc["other"] == {"rows": 1, "lines": [7]}


def test_other_notes_stay_with_their_spelling(report):
    _, out, data = report(["115/12/25", "115/12/26", "2026-12-25"], libs="fromisoformat,dateutil,Date")
    assert out.count(MAYBE) == 1
    codes = [n["code"] for g in data["groups"] for o in g["outcomes"] for n in o["example"]["notes"]]
    assert "roc_year" in codes


@pytest.mark.parametrize("values", [["2026-12-25", "12/25/2026"], ["99/12/25"], ["115/13/1", "192.168.1.1"]])
def test_columns_without_such_dates_are_unchanged(report, values):
    _, out, data = report(values)
    assert "ROC" not in out and "roc_year" not in data


def test_values_past_the_comparison_limit_still_count():
    column = read_column("at\n" + "\n".join([*(f"2026-12-25T00:00:00.{i:04d}Z" for i in range(2000)), "115/12/25"]), "at")
    assert find_roc_years(column).found.lines == [2002]


# --- the printed Python code -------------------------------------------------


def test_the_printed_code_agrees_with_the_report(report):
    values = ["115/12/25", "115-01-05", "民國113年2月29日", "114/2/29"]
    _, out, data = report(values)
    printed = out[out.index("# First confirm"):]
    printed = printed[:printed.index("\n\n") + 1]
    assert printed == data["roc_year"]["python"] and printed.isascii()
    names = {}
    exec(printed, names)
    converted = dict(re.findall(r"^  (\S+) \(line \d+\) would be (\S+)$", out, re.MULTILINE))
    assert converted == {"115/12/25": "2026-12-25", "115-01-05": "2026-01-05", "民國113年2月29日": "2024-02-29"}
    assert {value: names["roc_to_date"](value).isoformat() for value in converted} == converted
    with pytest.raises(ValueError, match="day"):
        names["roc_to_date"]("114/2/29")


@pytest.mark.parametrize("value", ["2026-12-25", "12/25/2026", "99/12/25", "200/1/1", "115/13/1", "115/12/25/3", "",
                                   "民國前1年1月1日", "115/12/25 10:30", "115/01/5", "115/1/05", "115年12月25日",
                                   "115/12-25", "民國115年12/25", "民國115年12月25", "115 / 12 / 25", "0099/12/25",
                                   "民國000年1月1日", "115/12/25\u3000"])
def test_the_printed_code_refuses_other_values(value):
    with pytest.raises(ValueError):
        roc_to_date()(value)


def test_the_printed_code_accepts_exactly_what_the_note_reports():
    convert = roc_to_date()
    fields = ("0", "00", "1", "01", "5", "05", "12", "13", "29", "31", "32", "005")
    marks = ("", "民國", "民國 ", "中華民國", "中華", "西元", "\u3000", " ")
    years = ("0", "000", "1", "99", "099", "100", "0115", "00115", "114", "115", "199", "200", "999", "2026", "１１５")
    shapes = ("{}/{}/{}", "{}-{}-{}", "{}.{}.{}", "{}/{}-{}", "{} / {} / {}", "{}年{}月{}日", "{} 年 {} 月 {} 日 ",
              "{}年{}月{}", "{}年{}/{}", "{}/{}/{}日", "{}\u3000年{}月{}日", "{}/{}/{} 10:30")
    accepted = 0
    for mark, year, shape, month, day in product(marks, years, shapes, fields, fields):
        value = mark + shape.format(year, month, day)
        converted = roc_date(value)
        expected = roc_conversion(converted) if converted else (None, False)
        try:
            result = convert(value).isoformat()
        except ValueError:
            result = None
        assert result == (expected[0] if expected[1] else None), value
        accepted += result is not None
    assert accepted > 1000


def test_every_day_of_a_century_is_converted():
    convert = roc_to_date()
    for days in range(0, 36_524, 7):
        day = date(2011, 1, 1) + timedelta(days=days)
        value = f"{day.year - 1911}/{day.month:02d}/{day.day:02d}"
        if day.year <= 2110:
            assert convert(value) == day and day.isoformat() in roc_note(value)
