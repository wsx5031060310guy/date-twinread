"""--csv: reading one column, grouping by spelling, limits, usage errors, and the older modes staying the same."""

import csv
import io
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import pytest

from date_twinread import __version__
from date_twinread.cli import run
from date_twinread.csv_input import pattern_of

PYTHON_LIBS = "fromisoformat,dateutil,pandas"
BASELINE = json.loads((Path(__file__).parent / "baseline_outputs.json").read_text(encoding="utf-8"))


@pytest.fixture
def check(capsys, tmp_path):
    """Run --csv on the given content; returns (exit code, stdout, stderr)."""
    def call(content, *argv, libs="fromisoformat,dateutil"):
        path = tmp_path / "input.csv"
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        code = run(["--csv", str(path), "--libs", libs, *argv])
        out, err = capsys.readouterr()
        return code, out, err
    return call


@pytest.fixture
def block(check):
    """Like check, but returns (exit code, the csv block of the JSON report)."""
    def call(content, *argv, **kwargs):
        code, out, err = check(content, "--json", *argv, **kwargs)
        assert err == ""
        return code, json.loads(out)["csv"]
    return call


def by_pattern(data):
    return {group["pattern"]: group for group in data["groups"]}


# --- the report --------------------------------------------------------------


THREE_LINES = "id,created_at\n1,2026-03-08\n2,03/08/2026\n"


def test_reads_the_column_and_marks_the_line(check, block):
    code, out, err = check(THREE_LINES, "--column", "created_at")
    assert code == 1 and err == ""
    assert out.split("\n", 3)[3] == """\

column 'created_at': 2 rows, 2 distinct values, 0 blank

DIFF  99/99/9999  1 of 1 row read differently
  DIFF  1 row (line 3), for example 03/08/2026
    A  fromisoformat
       fromisoformat: Invalid isoformat string: '03/08/2026'
    B  dateutil  -- accepts it where A rejects
       Sun 2026-03-08 00:00, no time zone
    note: slash dates are ambiguous: month/day in the US, day/month in most other places

SAME  9999-99-99  0 of 1 row read differently
  SAME  1 row (line 2), for example 2026-03-08
       Sun 2026-03-08 00:00, no time zone

1 of 2 rows read differently.
"""
    code, data = block(THREE_LINES, "--column", "created_at")
    assert code == 1
    assert (data["rows"], data["differ_rows"], data["column_number"]) == (2, 1, 2)
    slash = by_pattern(data)["99/99/9999"]
    assert slash["lines"] == [3] and slash["outcomes"][0]["example"]["status"] == "differ"


def test_json_keeps_the_existing_fields(check):
    code, out, _ = check(THREE_LINES + "3,03/08/2026\n", "--column", "created_at", "--json")
    doc = json.loads(out)
    assert list(doc) == ["tool", "version", "tz", "libraries", "inputs", "summary", "csv"]
    assert [i["input"] for i in doc["inputs"]] == ["2026-03-08", "03/08/2026"]  # each distinct value once
    assert doc["summary"] == {"inputs": 2, "differ": 1, "exit_code": 1} and code == 1


def test_values_of_one_spelling_can_differ_or_agree(block, check):
    # one spelling: pandas drops a lowercase z, dateutil reads it as UTC
    rows = ["2026-03-08T10:00:00Z", "2026-03-08T10:00:00z", "2026-03-08T11:00:00Z",
            "2026-03-08T10:00:00z", "2026-03-08T10:00:00Z", "2026-03-08t12:00:00z"]
    content = "at\n" + "\n".join(rows) + "\n"
    code, data = block(content, "--column", "at", libs="dateutil,pandas")
    [group] = data["groups"]
    assert code == 1
    assert (group["rows"], group["distinct_values"], group["differ_rows"]) == (6, 4, 3)
    assert [(o["example"]["status"], o["rows"], o["lines"]) for o in group["outcomes"]] == [
        ("differ", 3, [3, 5, 7]), ("same", 3, [2, 4, 6])]
    _, out, _ = check(content, "--column", "at", libs="dateutil,pandas")
    assert "DIFF  9999-99-99A99:99:99A  3 of 6 rows read differently\n" in out
    assert "  SAME  3 rows (lines 2, 4, 6), for example 2026-03-08T10:00:00Z\n" in out


def test_different_splits_of_one_spelling_are_listed_apart(block):
    _, data = block("at\n03/08/2026\n25/08/2026\n04/08/2026\n", "--column", "at")
    [group] = data["groups"]
    assert [(o["lines"], o["example"]["notes"][0]["code"]) for o in group["outcomes"]] == [
        ([2, 4], "slash_date"), ([3], "day_first_date")]


def test_only_the_first_five_lines_are_listed(check, block):
    content = "at\n" + "03/08/2026\n04/08/2026\n" * 4
    _, data = block(content, "--column", "at")
    assert data["groups"][0]["lines"] == [2, 3, 4, 5, 6] and data["groups"][0]["rows"] == 8
    assert "8 rows (lines 2, 3, 4, 5, 6, ...)" in check(content, "--column", "at")[1]


def test_pattern_replaces_only_ascii_digits_and_letters():
    assert pattern_of("03/08/2026") == "99/99/9999"
    assert pattern_of("8 Mar 2026 10:00Z") == "9 AAA 9999 99:99A"
    assert pattern_of("２026年") == "２999年"


@pytest.mark.parametrize(
    "values,hinted",
    [
        (["25/08/2026", "08/25/2026"], True),
        (["25-08-26 10:00", "08-25-26 11:00"], True),
        (["25/08/2026", "03/08/2026"], False),
        (["08/25/2026", "03/08/2026"], False),
        (["25/08/2026", "08-25-2026"], False),  # two spellings
        (["25/25/2026", "03/08/2026"], False),  # no date in either order
        (["2026-08-25", "2026-25-08"], False),
    ],
)
def test_mixed_day_and_month_hint(check, block, values, hinted):
    content = "at\n" + "\n".join(values) + "\n"
    _, out, _ = check(content, "--column", "at")
    assert ("hint: this column may mix day/month and month/day" in out) == hinted
    _, data = block(content, "--column", "at")
    assert any(g["hints"] for g in data["groups"]) == hinted
    if hinted:
        assert f"over 12 in {values[0]} (line 2), the second in {values[1]} (line 3)" in out


# --- CSV details -------------------------------------------------------------


def test_commas_quotes_and_line_breaks_in_fields(block):
    content = ('note,at\n"a, ""b""\nsecond line\r\nthird",2026-03-08\n'
               'x,"Mar 8, 2026"\ny,"8 ""Mar"" 2026"\nz,"2026-03-08\n10:00"\nw,03/08/2026\n')
    _, data = block(content, "--column", "at")
    assert data["rows"] == 5
    lines = {o["example"]["input"]: o["lines"] for g in data["groups"] for o in g["outcomes"]}
    # the file's own lines: a record is reported on the line it starts on
    assert lines == {"2026-03-08": [2], "Mar 8, 2026": [5], '8 "Mar" 2026': [6], "2026-03-08\n10:00": [7],
                     "03/08/2026": [9]}


def test_text_escapes_line_breaks_and_outer_spaces(check):
    _, out, _ = check('at\n"2026-03-08\n10:00"\n" 2026-03-08"\n', "--column", "at")
    assert "for example '2026-03-08\\n10:00'\n" in out
    assert "for example ' 2026-03-08'\n" in out


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_bom_and_line_endings(block, end):
    content = "\ufeff" + end.join(['"at",id', "2026-03-08,1", "", "03/08/2026,2"]) + end
    code, data = block(content, "--column", "at")
    assert code == 1 and data["rows"] == 2
    assert by_pattern(data)["9999-99-99"]["lines"] == [2]
    assert by_pattern(data)["99/99/9999"]["lines"] == [4]  # the empty line counts as a line, not as a row


def test_blank_values_and_short_rows_are_counted_apart(check, block):
    content = "id,at\n1,2026-03-08\n2,\n3,  \n4\n5,2026-03-08,extra\n"
    code, data = block(content, "--column", "at")
    assert code == 0
    assert (data["rows"], data["blank_rows"], data["short_rows"], data["differ_rows"]) == (5, 3, 1, 0)
    assert data["groups"][0]["lines"] == [2, 6]
    assert "5 rows, 1 distinct value, 3 blank (1 in rows with too few columns)" in check(content, "--column", "at")[1]


def test_repeated_column_name_is_not_guessed(check, block):
    content = "at,id,at\n2026-03-08,7,03/08/2026\n"
    code, out, err = check(content, "--column", "at")
    assert (code, out) == (3, "") and "'at' is used more than once (columns 1, 3)" in err
    assert block(content, "--column", "id")[1]["column_number"] == 2


def test_column_name_with_spaces_must_match_exactly(check, block):
    content = "id, created at \n1,03/08/2026\n"
    assert block(content, "--column", " created at ")[1]["differ_rows"] == 1
    code, _, err = check(content, "--column", "created at")
    assert code == 3 and "no column named 'created at' (columns: 'id', ' created at ')" in err


def test_no_header_and_delimiters(block):
    code, data = block("1\t2026-03-08\n2\t03/08/2026\n", "--column", "2", "--no-header", "--delimiter", "tab")
    assert code == 1
    assert (data["column"], data["column_number"], data["rows"]) == (None, 2, 2)
    assert by_pattern(data)["9999-99-99"]["lines"] == [1]
    assert block("id;at\n1;03/08/2026\n", "--column", "at", "--delimiter", ";")[1]["differ_rows"] == 1


def test_reads_stdin(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(THREE_LINES.encode())))
    assert run(["--csv", "-", "--column", "created_at", "--libs", "fromisoformat,dateutil"]) == 1
    assert "1 of 2 rows read differently." in capsys.readouterr().out


def test_large_field_in_another_column(block):
    limit = csv.field_size_limit()
    assert block("note,at\n" + "x" * 200_000 + ",03/08/2026\n", "--column", "at")[1]["differ_rows"] == 1
    assert csv.field_size_limit() == limit


# --- usage errors ------------------------------------------------------------


@pytest.mark.parametrize(
    "content,argv,message",
    [
        (THREE_LINES, ["--column", "Created_At"], "no column named 'Created_At' (columns: 'id', 'created_at')"),
        (THREE_LINES, ["--column", "2"], "column numbers need --no-header"),
        (THREE_LINES, ["--column", "created_at", "--no-header"], "must be a column number, counted from 1: 'created_at'"),
        (THREE_LINES, ["--column", "0", "--no-header"], "must be a column number, counted from 1: '0'"),
        (THREE_LINES, ["--column", "3", "--no-header"], "there is no column 3: the longest row has 2 column(s)"),
        (THREE_LINES, ["--column", "created_at", "--delimiter", "::"], "--delimiter must be one character"),
        (THREE_LINES, ["--column", "created_at", "--delimiter", ""], "--delimiter must be one character"),
        (THREE_LINES, ["--column", "created_at", "--delimiter", '"'], "--delimiter must be one character"),
        (THREE_LINES, [], "--csv needs --column"),
        (THREE_LINES, ["--column", "created_at", "2026-03-08"], "cannot be combined"),
        (THREE_LINES, ["--column", "created_at", "--file", "missing.txt"], "cannot be combined"),
        ("", ["--column", "at"], "the file is empty"),
        ("id,at\n", ["--column", "at"], "no data rows"),
        ("id,at\n1,\n2, \n3\n", ["--column", "at"],
         "column 'at' has no values: all 3 data row(s) are blank (1 because the row has too few columns)"),
        ('id,at\n1,2026-03-08\n2,"03/08/2026\n3,2026-03-08\n', ["--column", "at"], "record that starts on line 3"),
        ("id,at\n1,2026-03-08\n2,10:30\n", ["--column", "at"], "time without a date is not supported: '10:30' (line 3)"),
        (b"at\n\xff\n", ["--column", "at"], "cannot read --csv"),
    ],
)
def test_usage_errors(check, content, argv, message):
    code, out, err = check(content, *argv)
    assert (code, out) == (3, "")
    assert message in err


@pytest.mark.parametrize("option", [["--column", "at"], ["--no-header"], ["--delimiter", ";"]])
def test_csv_options_need_csv(capsys, option):
    assert run(["2026-03-08", *option]) == 3
    assert "need --csv" in capsys.readouterr().err


# --- size --------------------------------------------------------------------


def moments(number):
    return [f"2026-03-{1 + i // 1440:02d}T{i // 60 % 24:02d}:{i % 60:02d}:00Z" for i in range(number)]


def test_100_000_rows_with_50_distinct_values(tmp_path, capsys):
    values = moments(49) + ["03/08/2026"]
    path = tmp_path / "large.csv"
    path.write_text("id,at\n" + "".join(f"{i},{values[i % 50]}\n" for i in range(100_000)))
    start = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", "date_twinread.cli", "--csv", str(path), "--column", "at",
                           "--libs", PYTHON_LIBS, "--json"], capture_output=True, timeout=60)
    seconds = time.perf_counter() - start
    data = json.loads(proc.stdout)["csv"]
    assert proc.returncode == 1
    assert (data["rows"], data["distinct_values"], data["differ_rows"]) == (100_000, 50, 2000)
    assert seconds < 20


def test_values_past_the_limit_are_reported_and_never_exit_0(check, block):
    values = moments(2000)
    assert block("at\n" + "\n".join(values) + "\n", "--column", "at")[0] == 0
    content = "at\n" + "\n".join([*values, "03/08/2026", "03/08/2026"]) + "\n"
    code, data = block(content, "--column", "at")
    assert code == 2
    assert (data["distinct_values"], data["skipped_values"], data["skipped_rows"]) == (2001, 1, 2)
    skipped = by_pattern(data)["99/99/9999"]
    assert (skipped["skipped_values"], skipped["outcomes"]) == (1, [])
    code, out, _ = check(content, "--column", "at")
    assert code == 2
    assert "not compared: 1 more spelling in 2 rows, for example 03/08/2026 (lines 2002, 2003)" in out
    assert out.endswith("Only the first 2000 distinct values were compared: 1 distinct value in 2 rows skipped.\n")


def test_a_difference_wins_over_skipped_values(block):
    code, data = block("at\n03/08/2026\n" + "\n".join(moments(2000)) + "\n", "--column", "at")
    assert code == 1 and data["skipped_values"] == 1
    assert by_pattern(data)["9999-99-99A99:99:99A"]["skipped_rows"] == 1


def test_one_parser_is_not_a_result(check, block):
    code, data = block(THREE_LINES, "--column", "created_at", libs="fromisoformat")
    assert code == 2 and data["differ_rows"] is None and data["skipped_values"] == 2
    code, out, _ = check(THREE_LINES, "--column", "created_at", libs="fromisoformat")
    assert code == 2 and "1 parser(s) available; at least 2 are needed to compare." in out


# --- the older modes ---------------------------------------------------------


@pytest.mark.parametrize("name", BASELINE)
def test_output_without_csv_is_unchanged(name, capsysbinary, monkeypatch):
    """baseline_outputs.json was recorded before --csv existed."""
    case = BASELINE[name]
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(case["stdin"].encode("utf-8"))))
    code = run(case["argv"])
    out, err = capsysbinary.readouterr()
    expected = case["stdout"].replace("{python}", platform.python_version()).replace("{version}", __version__)
    assert out == expected.encode("utf-8")
    assert (code, err) == (case["exit_code"], b"")
