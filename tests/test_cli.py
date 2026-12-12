"""Exit codes, the exact text output for 2026-03-08, JSON, --file, and usage errors."""

import io
import json
import os
import stat
import sys
from pathlib import Path

import pytest

from date_twinread import __version__
from date_twinread.cli import run

TESTS_DIR = Path(__file__).parent

EXPECTED_TEXT = """\
date-twinread 0.2.1
read by: fromisoformat (Python 3.13.13), dateutil 4.0.0, pandas 3.1.2, Date (Node 24.23.0), dayjs 1.11.23, luxon 3.7.2, date-fns 4.4.0
skipped: none

DIFF  2026-03-08  3 different readings
  A  fromisoformat, dateutil, pandas
     Sun 2026-03-08 00:00, no time zone
  B  dayjs, luxon, date-fns  -- same clock time, different time zone
     Sun 2026-03-08 00:00, machine local time
  C  Date  -- same clock time, different time zone
     Sun 2026-03-08 00:00 UTC
  note: date only: some parsers read it as UTC midnight, others as local midnight or with no time zone

1 of 1 inputs read differently.
"""

EXPECTED_TEXT_TZ = EXPECTED_TEXT.replace(
    "date-twinread 0.2.1\n", "date-twinread 0.2.1  UTC times also shown in America/New_York\n"
).replace(
    "     Sun 2026-03-08 00:00 UTC\n",
    "     Sun 2026-03-08 00:00 UTC = Sat 2026-03-07 19:00-05:00 America/New_York\n",
)


@pytest.fixture(autouse=True)
def in_tests_dir(monkeypatch, tmp_path):
    # The Node libraries are found from the current folder first; the cache is an empty temp folder.
    monkeypatch.chdir(TESTS_DIR)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def call(capsys, *argv):
    code = run(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def without_read_by(text):
    return [line for line in text.splitlines() if not line.startswith("read by: ")]


def require_all_libraries(out):
    skipped = next(line for line in out.splitlines() if line.startswith("skipped: "))
    if skipped != "skipped: none":
        if os.environ.get("CI"):
            pytest.fail(f"CI is set, so this is a failure, not a skip: {skipped}")
        pytest.skip(skipped)


def test_version_matches_metadata():
    assert __version__ == "0.2.1"


def test_help_describes_json_exit_code(capsys):
    with pytest.raises(SystemExit) as exc:
        run(["--help"])
    out, err = capsys.readouterr()
    assert exc.value.code == 0 and err == ""
    assert "summary.exit_code" in out


def test_text_output_exact(capsys):
    code, out, _ = call(capsys, "2026-03-08")
    require_all_libraries(out)
    assert without_read_by(out) == without_read_by(EXPECTED_TEXT)
    assert out.endswith("\n")
    assert code == 1


def test_text_output_exact_with_tz(capsys):
    code, out, _ = call(capsys, "2026-03-08", "--tz", "America/New_York")
    require_all_libraries(out)
    assert without_read_by(out) == without_read_by(EXPECTED_TEXT_TZ)
    assert code == 1


def test_read_by_line_lists_versions(capsys):
    _, out, _ = call(capsys, "2026-03-08")
    require_all_libraries(out)
    read_by = out.splitlines()[1]
    assert read_by.startswith("read by: fromisoformat (Python 3.")
    assert ", Date (Node " in read_by
    assert read_by.endswith("dayjs 1.11.23, luxon 3.7.2, date-fns 4.4.0")


def test_exit_0_when_all_agree(capsys):
    code, out, _ = call(capsys, "2026-03-08T10:00:00Z", "2026-03-08T10:00:00+08:00")
    require_all_libraries(out)
    assert code == 0
    assert "SAME  2026-03-08T10:00:00Z\n     Sun 2026-03-08 10:00 UTC\n" in out
    assert "SAME  2026-03-08T10:00:00+08:00\n     Sun 2026-03-08 02:00 UTC\n" in out
    assert out.endswith("0 of 2 inputs read differently.\n")


def test_exit_0_when_every_parser_rejects(capsys):
    code, out, _ = call(capsys, "--libs", "fromisoformat,pandas", "not a date")
    assert code == 0
    assert "SAME  not a date\n     rejected by every parser\n" in out


def test_exit_1_and_rejected_group_lines(capsys):
    code, out, _ = call(capsys, "--libs", "fromisoformat,dateutil,pandas", "2026-03-08T10:00:00 UTC")
    assert code == 1
    assert "  A  dateutil, pandas\n     Sun 2026-03-08 10:00 UTC\n" in out
    assert "  B  fromisoformat  -- rejects it\n     fromisoformat: Invalid isoformat string" in out


def test_exit_2_with_one_parser(capsys):
    code, out, _ = call(capsys, "--libs", "fromisoformat", "2026-03-08")
    assert code == 2
    assert "DIFF" not in out and "SAME" not in out


def test_exit_2_json(capsys):
    code, out, _ = call(capsys, "--libs", "dateutil", "--json", "2026-03-08")
    assert code == 2
    doc = json.loads(out)
    assert [lib["name"] for lib in doc["libraries"]] == ["dateutil"]
    assert doc["inputs"] == []


@pytest.mark.parametrize(
    ("libraries", "value", "expected_code", "expected_differ"),
    [
        ("fromisoformat,dateutil", "2026-03-08T10:00:00Z", 0, 0),
        ("fromisoformat,dateutil", " 2026-03-08T10:00:00Z", 1, 1),
        ("fromisoformat", "2026-03-08T10:00:00Z", 2, 0),
    ],
)
def test_json_summary_records_actual_exit_code(capsys, libraries, value, expected_code, expected_differ):
    code, out, err = call(capsys, "--json", "--libs", libraries, value)
    assert err == ""
    assert code == expected_code
    doc = json.loads(out)
    assert doc["summary"] == {"inputs": 1, "differ": expected_differ, "exit_code": code}
    assert [item["input"] for item in doc["inputs"]] == ([] if code == 2 else [value])


def test_json_with_unpaired_surrogate_is_utf8_encodable(capsys):
    value = "2026-03-08\ud800"
    code, out, err = call(capsys, "--libs", "fromisoformat,dateutil", "--json", value)
    assert code == 0 and err == ""
    assert json.loads(out)["inputs"][0]["input"] == value
    out.encode("utf-8")


def test_text_with_unpaired_surrogate_is_utf8_encodable(capsys):
    value = "2026-03-08\ud800"
    code, out, err = call(capsys, "--libs", "fromisoformat,dateutil", value)
    assert code == 0 and err == ""
    assert "SAME  2026-03-08\\ud800" in out
    out.encode("utf-8")


def test_file_with_cr_only_line_endings_has_separate_inputs(capsys, tmp_path):
    path = tmp_path / "dates.txt"
    path.write_bytes(b"2026-03-08\r2026-03-09\r")
    code, out, err = call(capsys, "--libs", "fromisoformat,dateutil", "--json", "--file", str(path))
    assert code == 0 and err == ""
    doc = json.loads(out)
    assert [item["input"] for item in doc["inputs"]] == ["2026-03-08", "2026-03-09"]
    assert doc["summary"]["inputs"] == 2


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--libs", "fromisoformat,moment", "2026-03-08"],
        ["--libs", ",", "2026-03-08"],
        ["--tz", "Mars/Olympus_Mons", "2026-03-08"],
        ["--tz", "", "2026-03-08"],
        ["--file", "no-such-file.txt"],
        ["--no-such-option", "2026-03-08"],
    ],
)
def test_exit_3_usage_errors(capsys, argv):
    code = None
    try:
        code = run(argv)
    except SystemExit as exc:  # argparse errors exit through SystemExit
        code = exc.code
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert "error" in err


@pytest.mark.parametrize("value", ["10:30", "T10:30:15Z", " 10:30 PM "])
def test_time_without_date_is_rejected_before_comparison(capsys, value):
    code, out, err = call(capsys, value)
    assert code == 3
    assert out == ""
    assert "time without a date" in err


def test_json_structure(capsys):
    code, out, _ = call(capsys, "--json", "--tz", "America/New_York", "2026-03-08", "2026-03-08T10:00:00Z")
    assert code == 1
    doc = json.loads(out)
    assert (doc["tool"], doc["version"], doc["tz"]) == ("date-twinread", "0.2.1", "America/New_York")
    assert [lib["name"] for lib in doc["libraries"]] == [
        "fromisoformat", "dateutil", "pandas", "Date", "dayjs", "luxon", "date-fns",
    ]
    if any(lib["status"] != "ok" for lib in doc["libraries"]):
        require_all_libraries("skipped: " + str([lib for lib in doc["libraries"] if lib["status"] != "ok"]))
    assert all(set(lib) == {"name", "status", "version", "reason"} for lib in doc["libraries"])
    assert doc["summary"] == {"inputs": 2, "differ": 1, "exit_code": 1}

    first, second = doc["inputs"]
    assert (first["input"], first["status"]) == ("2026-03-08", "differ")
    assert first["notes"] == [{
        "code": "date_only",
        "text": "date only: some parsers read it as UTC midnight, others as local midnight or with no time zone",
    }]
    assert [g["label"] for g in first["groups"]] == ["A", "B", "C"]
    a, b, c = first["groups"]
    assert a == {
        "label": "A", "libraries": ["fromisoformat", "dateutil", "pandas"], "kind": None, "kind_text": None,
        "reading": {"zone": "none", "value": "2026-03-08T00:00:00", "in_tz": None}, "errors": {},
    }
    assert b["reading"] == {"zone": "local", "value": "2026-03-08T00:00:00", "in_tz": None}
    assert c == {
        "label": "C", "libraries": ["Date"],
        "kind": "zone_assumption", "kind_text": "same clock time, different time zone",
        "reading": {"zone": "fixed", "value": "2026-03-08T00:00:00+00:00", "in_tz": "2026-03-07T19:00:00-05:00"},
        "errors": {},
    }
    assert second["status"] == "same" and second["notes"] == []
    assert len(second["groups"]) == 1


def test_json_rejected_group(capsys):
    code, out, _ = call(capsys, "--json", "--libs", "fromisoformat,dateutil,pandas", "2026-02-30")
    assert code == 0
    group = json.loads(out)["inputs"][0]["groups"][0]
    assert group["reading"] is None
    if sys.version_info >= (3, 14):
        assert group["errors"] == {
            "fromisoformat": "day 30 must be in range 1..28 for month 2 in year 2026",
            "dateutil": "day 30 must be in range 1..28 for month 2 in year 2026: 2026-02-30",
            "pandas": "day 30 must be in range 1..28 for month 2 in year 2026: 2026-02-30",
        }
    else:
        assert group["errors"] == {
            "fromisoformat": "day is out of range for month",
            "dateutil": "day is out of range for month: 2026-02-30",
            "pandas": "day is out of range for month: 2026-02-30",
        }


def test_file_from_stdin(capsys, monkeypatch):
    data = "2026-03-08T10:00:00Z\r\n\n 2026-03-08T10:00:00Z\nnot a date\n"
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data.encode("utf-8"))))
    code, out, _ = call(capsys, "--json", "--libs", "fromisoformat,dateutil", "first", "--file", "-")
    doc = json.loads(out)
    # positional strings first; only the line ending is stripped, blank lines are skipped
    assert [i["input"] for i in doc["inputs"]] == [
        "first", "2026-03-08T10:00:00Z", " 2026-03-08T10:00:00Z", "not a date",
    ]
    assert doc["summary"]["inputs"] == 4
    assert [i["status"] for i in doc["inputs"]] == ["same", "same", "differ", "same"]
    assert code == 1  # the leading space is kept: fromisoformat rejects it, dateutil does not


def test_file_from_path(capsys, tmp_path):
    path = tmp_path / "dates.txt"
    path.write_bytes(b"2026-03-08T10:00:00Z\r\n2026-03-08T10:00:00+00:00\n")
    code, out, _ = call(capsys, "--libs", "fromisoformat,dateutil", "--file", str(path))
    assert code == 0
    assert out.count("SAME  ") == 2


def _fake_npm(tmp_path, body):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    npm = bindir / "npm"
    npm.write_text("#!/bin/sh\n" + body + "\n")
    npm.chmod(npm.stat().st_mode | stat.S_IEXEC)
    return bindir


def test_install_js_failure_leaves_stdout_empty(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(_fake_npm(tmp_path, "echo npm is broken; exit 1")))
    code, out, err = call(capsys, "--install-js", "2026-03-08")
    assert code == 3
    assert out == ""
    assert "npm install --prefix " in err
    assert "--ignore-scripts --no-audit --no-fund dayjs@1.11.23 luxon@3.7.2 date-fns@4.4.0" in err
    assert "npm is broken" in err


def test_install_js_npm_missing(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    code, out, err = call(capsys, "--install-js")
    assert code == 3
    assert out == ""
    assert "npm not found" in err


def test_install_js_success_without_strings(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(_fake_npm(tmp_path, 'echo "installed $*"')))
    code, out, err = call(capsys, "--install-js")
    assert code == 0
    assert out == ""
    assert "installed install --prefix " + str(tmp_path / "cache" / "date-twinread" / "node") in err
