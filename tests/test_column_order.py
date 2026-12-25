"""--csv: day/month evidence summed up over the whole column, whatever the spelling."""

import json
import warnings
from datetime import datetime

import pytest

from date_twinread.cli import run
from date_twinread.csv_input import ORDER_CLASSES, find_column_order, read_column

UNPADDED = ["25/8/2026", "8/25/2026", "3/8/2026", "4/8/2026"]
HEADING = "day/month order:"


@pytest.fixture
def report(capsys, tmp_path):
    """Run --csv on the content; returns (exit code, the column's text section, column_order)."""
    def call(content, *argv, libs="dateutil,pandas"):
        path = tmp_path / "input.csv"
        path.write_bytes(content.encode("utf-8"))
        argv = ["--csv", str(path), "--libs", libs, *(argv or ["--column", "at"])]
        code = run(argv)
        out, err = capsys.readouterr()
        assert err == ""
        assert run([*argv, "--json"]) == code
        data = json.loads(capsys.readouterr().out)["csv"]
        assert path.read_bytes() == content.encode("utf-8")
        blocks = out.split("\n\n")
        assert blocks[1].startswith("column ")
        assert out.count(HEADING) == blocks[2].startswith(HEADING)  # right after the column's title, or nowhere
        section = blocks[2] if HEADING in out else ""
        check_agreement(section, data)
        return code, section, data["column_order"]
    return call


def check_agreement(section, data):
    """The text and the JSON give the same numbers, and the classes add up."""
    order = data["column_order"]
    if order is None:
        assert section == ""
        return
    assert sum(order[name]["rows"] for name in ORDER_CLASSES) == order["counted_rows"]
    assert order["counted_rows"] + order["other_rows"] + data["blank_rows"] == data["rows"]
    texts = ("only day first works", "only month first works", "either order works", "same date in either order",
             "not a date in either order")
    for name, text in zip(ORDER_CLASSES, texts, strict=True):
        found = order[name]
        rows = f"{found['rows']} row{'' if found['rows'] == 1 else 's'}"
        line = f"  {text}: {rows}, first {found['example']} (line {found['line']})"
        assert (line in section) == bool(found["rows"]), section
    if order["format"]:
        assert f"strptime format {order['format']}" in section


def column(*values):
    return "id,at\n" + "".join(f'{i},"{value}"\n' for i, value in enumerate(values, 1))


def order_of(*values):
    return find_column_order(read_column(column(*values), "at"))


def rows_of(order):
    return {name: count.rows for name, count in order.counts.items() if count.rows}


# --- the whole column --------------------------------------------------------


def test_unpadded_mixed_column_is_a_warning(report):
    code, section, order = report(column(*UNPADDED))
    assert code == 0  # the parsers agree: the warning does not change that
    assert section == """\
day/month order: WARNING, both orders are used, so no single format reads every row correctly
  only day first works: 1 row, first 25/8/2026 (line 2)
  only month first works: 1 row, first 8/25/2026 (line 3)
  either order works: 2 rows, first 3/8/2026 (line 4); ask the data source which order these use"""
    assert order == {
        "status": "mixed", "counted_rows": 4, "other_rows": 0,
        "day_first": {"rows": 1, "example": "25/8/2026", "line": 2},
        "month_first": {"rows": 1, "example": "8/25/2026", "line": 3},
        "either": {"rows": 2, "example": "3/8/2026", "line": 4},
        "same_date": {"rows": 0, "example": None, "line": None},
        "invalid": {"rows": 0, "example": None, "line": None},
        "format": None, "formats": [],
    }


@pytest.mark.parametrize("values,status,words,format", [
    (["3/8/2026", "25/8/2026", "4/8/2026"], "day_first", "day first", "%d/%m/%Y"),
    (["3/8/2026", "8/25/2026", "4/8/2026"], "month_first", "month first", "%m/%d/%Y"),
])
def test_one_kind_of_evidence_gives_the_format(report, values, status, words, format):
    _, section, order = report(column(*values))
    assert (order["status"], order["format"]) == (status, format)
    assert section.startswith(f"day/month order: probably {words} in every row, strptime format {format}\n")
    assert f"either order works: 2 rows, first 3/8/2026 (line 2); {words} is inferred from the other rows" in section
    assert [datetime.strptime(v, format).year for v in values] == [2026] * 3


def test_no_evidence(report):
    _, section, order = report(column("3/8/2026", "4/8/2026", "8/8/2026"))
    assert (order["status"], order["format"], order["formats"]) == ("undecided", None, [])
    assert section.startswith("day/month order: cannot be told from this column\n")
    assert "either order works: 2 rows, first 3/8/2026 (line 2); ask the data source" in section
    assert "same date in either order: 1 row, first 8/8/2026 (line 4)" in section


@pytest.mark.parametrize("values", [["2026-08-25", "2026-03-08T10:00:00Z"], ["Mar 8, 2026", "20260308"]])
def test_other_spellings_have_no_section(report, values):
    assert report(column(*values))[1:] == ("", None)


def test_blank_values_are_not_counted(report):
    _, section, order = report(column("", "25/8/2026", "  ", "3/8/2026"))
    assert (order["counted_rows"], order["other_rows"], order["day_first"]["line"]) == (2, 0, 3)
    assert order["format"] == "%d/%m/%Y"


def test_only_equal_or_invalid_dates_make_no_difference(report):
    _, section, order = report(column("8/8/2026", "31/4/2026"))
    assert order["status"] == "no_effect"
    assert section.startswith("day/month order: makes no difference in this column\n")


def test_one_stray_date_among_other_spellings_is_json_only(capsys, tmp_path):
    path = tmp_path / "input.csv"
    path.write_text(column("2026-03-08", "3/8/2026"))
    argv = ["--csv", str(path), "--column", "at", "--libs", "dateutil,pandas"]
    assert run(argv) == 0 and HEADING not in capsys.readouterr().out
    assert run([*argv, "--json"]) == 0
    order = json.loads(capsys.readouterr().out)["csv"]["column_order"]
    assert (order["status"], order["either"]["rows"], order["other_rows"]) == ("undecided", 1, 1)
    path.write_text(column("2026-03-08", "3/8/2026", "4/8/2026"))
    assert run(argv) == 0 and "day/month order: cannot be told" in capsys.readouterr().out


def test_a_single_ambiguous_row_alone_is_reported(report):
    assert "cannot be told" in report(column("3/8/2026"))[1]


def test_other_rows_are_named_next_to_the_format(report):
    _, section, order = report(column("25/8/2026", "2026-08-25", "2026-08-26"))
    assert (order["format"], order["other_rows"]) == ("%d/%m/%Y", 2)
    assert "written another way, not counted here: 2 rows; the format above does not read these" in section


def test_repeated_values_count_as_rows():
    order = order_of("3/8/2026", "25/8/2026", "3/8/2026", "25/8/2026", "25/8/2026")
    assert rows_of(order) == {"day_first": 3, "either": 2}


# --- one value ---------------------------------------------------------------


@pytest.mark.parametrize("value,name", [
    ("25/08/2026", "day_first"), ("25/8/2026", "day_first"), ("25-8-2026", "day_first"), ("25.08.2026", "day_first"),
    ("25/8/26", "day_first"), ("29/2/2024", "day_first"), ("29/2/24", "day_first"), ("31/12/9999", "day_first"),
    ("08/25/2026", "month_first"), ("8-25-2026", "month_first"), ("8.25.26", "month_first"),
    ("2/29/2024", "month_first"),
    ("3/8/2026", "either"), ("03-08-26", "either"), ("12/11/2026", "either"),
    ("8/8/2026", "same_date"), ("08.08.26", "same_date"), ("12-12-2026", "same_date"),
    ("25/25/2026", "invalid"), ("0/5/2026", "invalid"), ("5/0/2026", "invalid"), ("31/4/2026", "invalid"),
    ("4/31/2026", "invalid"), ("29/2/2026", "invalid"), ("2/30/2026", "invalid"), ("32/1/2026", "invalid"),
    ("25/8/0000", "invalid"),
    ("25/8/2026 10:00", "day_first"), ("8/25/2026, 10:00:00 AM", "month_first"), ("25.8.2026T10:00:00Z", "day_first"),
    ("25.8.2026 10.30", "day_first"), ("8/25/2026 9 PM", "month_first"), ("8/8/2026 09:30", "same_date"),
    (" 25/8/2026 ", "day_first"),
])
def test_class_of_a_value(value, name):
    order = order_of(value)
    assert rows_of(order) == {name: 1} and order.counts[name].example == value


@pytest.mark.parametrize("value", [
    "2026-08-25", "2026/8/25", "25/8-2026", "25/8/202", "25/8/20266", "25/8/2026/1", "25.8.26.1", "125/8/2026",
    "25/8", "25 8 2026", "25/8/2026 or later", "Tue 25/8/2026", "２５/8/2026",
])
def test_values_written_another_way_are_not_counted(value):
    assert order_of(value) is None
    assert order_of(value, "25/8/2026").other_rows == 1


def test_padding_and_separators_are_counted_together():
    order = order_of("25/08/2026", "8/25/2026", "25-8-26", "08.25.2026 10:00", "3.8.2026")
    assert (order.status, rows_of(order)) == ("mixed", {"day_first": 2, "month_first": 2, "either": 1})


# --- formats -----------------------------------------------------------------


@pytest.mark.parametrize("values,format", [
    (["25/08/2026", "3/8/2026"], "%d/%m/%Y"),
    (["25-08-26", "3-8-26"], "%d-%m-%y"),
    (["8.25.2026", "03.08.2026"], "%m.%d.%Y"),
    (["25/8/2026 10:00", "3/8/2026  9:05"], "%d/%m/%Y %H:%M"),
    (["25.8.2026 10.30", "3.8.2026 09.05"], "%d.%m.%Y %H.%M"),
    (["8/25/2026, 10:00:00 AM", "3/8/2026, 1:02:03 pm"], "%m/%d/%Y, %I:%M:%S %p"),
    (["8/25/2026, 10:00:00 AM", "3/8/2026, 1:02:03 PM"], "%m/%d/%Y, %I:%M:%S %p"),
    (["25/8/2026T10:00:00.123Z", "3/8/2026T10:00:00.5+08:00"], "%d/%m/%YT%H:%M:%S.%f%z"),
    ([" 25/8/2026", " 3/8/2026"], " %d/%m/%Y"),
])
def test_the_format_reads_every_row(values, format):
    order = order_of(*values)
    assert order.format == format
    for value in values:
        read = datetime.strptime(value, order.format)
        numbers = [int(n) for n in value.replace("-", "/").replace(".", "/").split("/")[:2]]
        assert numbers == ([read.day, read.month] if format.strip().startswith("%d") else [read.month, read.day])


def test_no_single_format_for_several_separators_or_year_lengths(report):
    _, section, order = report(column("25/8/2026", "3/8/2026", "25-8-2026", "25/8/26"))
    assert (order["status"], order["format"]) == ("day_first", None)
    assert ("probably day first in every row, but no single format fits: "
            "%d/%m/%Y (2 rows), %d-%m-%Y (1 row), %d/%m/%y (1 row)\n") in section
    assert "two-digit years: the last number is taken as the year" in section
    assert sum(f["rows"] for f in order["formats"]) == 4


@pytest.mark.parametrize("value", ["25/8/2026 25:99", "25/8/2026 10:00 EST", "25/8/2026 13:00 PM", "25/8/2026 1030"])
def test_a_time_strptime_cannot_read_gives_no_format(value):
    order = order_of(value, "3/8/2026")
    assert (order.status, order.format) == ("day_first", None)
    assert [(f.format, f.whole_value) for f in order.formats] == [("%d/%m/%Y", False), ("%d/%m/%Y", True)]


def test_a_part_format_is_marked_in_the_text(report):
    _, section, _ = report(column("25/8/2026 10:00 UTC"))
    assert "no single format fits: %d/%m/%Y and more text (1 row)" in section


# --- lines, exit codes, limits -----------------------------------------------


@pytest.mark.parametrize("bom", ["", "﻿"])
def test_lines_are_lines_of_the_file(report, bom):
    content = bom + 'note,at\n\n"two\nlines",3/8/2026\n\nx,25/8/2026\n"a\r\nb\nc",8/25/2026\n,8/8/2026\n'
    _, _, order = report(content)
    assert [order[n]["line"] for n in ("either", "day_first", "month_first", "same_date")] == [3, 6, 7, 10]


def test_lines_without_a_header(report):
    _, _, order = report("25/8/2026,x\n\n8/25/2026,y\n", "--column", "1", "--no-header")
    assert (order["day_first"]["line"], order["month_first"]["line"]) == (1, 3)


@pytest.mark.parametrize("values,libs,code", [
    (UNPADDED, "dateutil,pandas", 0),
    (UNPADDED, "fromisoformat,dateutil", 1),
    (["2026-08-25"], "fromisoformat,dateutil", 0),
])
def test_exit_code_follows_the_parsers_only(report, values, libs, code):
    assert report(column(*values), libs=libs)[0] == code


def test_values_past_the_comparison_limit_still_count(report):
    moments = [f"2026-03-01T{i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d}Z" for i in range(2000)]
    code, _, order = report(column(*moments, "25/8/2026", "8/25/2026"))
    assert code == 2
    assert (order["status"], order["other_rows"], order["month_first"]["line"]) == ("mixed", 2000, 2003)


def test_json_has_the_order_even_when_nothing_is_compared(capsys, tmp_path):
    path = tmp_path / "input.csv"
    path.write_text(column(*UNPADDED))
    assert run(["--csv", str(path), "--column", "at", "--libs", "dateutil", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["csv"]["column_order"]["status"] == "mixed"


def test_the_spelling_hint_keeps_its_own_words(report, capsys, tmp_path):
    _, section, _ = report(column("25/08/2026", "08/25/2026"))
    assert "this column may mix" not in section
    assert run(["--csv", str(tmp_path / "input.csv"), "--column", "at", "--libs", "dateutil,pandas"]) == 0
    assert capsys.readouterr().out.count("hint: this column may mix day/month and month/day") == 1


def test_nothing_is_printed_without_csv(capsys):
    run(["25/8/2026", "8/25/2026", "--libs", "dateutil,pandas"])
    assert HEADING not in capsys.readouterr().out


def test_no_warnings_from_strptime():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert order_of("29/2/2024 10:00").format == "%d/%m/%Y %H:%M"
