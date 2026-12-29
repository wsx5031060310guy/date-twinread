"""End-to-end batch reports across the Python and JavaScript parser matrix."""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
LIBRARIES = ["fromisoformat", "dateutil", "pandas", "Date", "dayjs", "luxon", "date-fns"]
ISO = "2026-03-08T10:00:00Z"
SLASH = "03/08/2026"
RFC = "Sun, 08 Mar 2026 10:00:00 GMT"
INVALID = "not a date"
ROLLOVER = "2026-02-30"


def cli(tmp_path, *args, stdin=None):
    env = os.environ.copy()
    env.update(TZ="UTC", LC_ALL="C", XDG_CACHE_HOME=str(tmp_path / "cache"))
    return subprocess.run(
        [sys.executable, "-m", "date_twinread.cli", *args],
        input=stdin, capture_output=True, cwd=ROOT / "tests", env=env, timeout=25,
    )


def groups(item):
    return {name: group["reading"] for group in item["groups"] for name in group["libraries"]}


def require_all_libraries(out):
    skipped = next(line for line in out.splitlines() if line.startswith("skipped: "))
    if skipped != "skipped: none":
        if os.environ.get("CI"):
            pytest.fail(f"CI is set, so this is a failure, not a skip: {skipped}")
        pytest.skip(skipped)


@pytest.mark.parametrize("mode", ["file", "stdin"])
def test_mixed_batch_file_and_stdin(tmp_path, mode):
    """Every parser is represented, and both renderers preserve the same ordered inputs."""
    values = [ISO, SLASH, RFC, INVALID, ROLLOVER]
    content = ("\ufeff" + "\r\n".join(values[1:3]) + "\r\n\r\n"
               + "\r\n".join(values[3:]) + "\r\n").encode("utf-8")
    path = tmp_path / "dates.txt"
    path.write_bytes(content)
    args = [ISO, "--file", str(path) if mode == "file" else "-", "--libs", ",".join(LIBRARIES)]
    stdin = content if mode == "stdin" else None
    reports = {}
    for fmt in ("text", "json"):
        argv = [*args, *(["--json"] if fmt == "json" else [])]
        first = cli(tmp_path, *argv, stdin=stdin)
        if fmt == "text":
            require_all_libraries(first.stdout.decode("utf-8"))
        second = cli(tmp_path, *argv, stdin=stdin)
        assert (first.returncode, first.stdout, first.stderr) == (second.returncode, second.stdout, second.stderr)
        assert first.returncode == 1 and first.stderr == b""
        reports[fmt] = first.stdout.decode("utf-8")

    doc = json.loads(reports["json"])
    assert list(doc) == ["tool", "version", "tz", "libraries", "inputs", "summary"]
    assert [lib["name"] for lib in doc["libraries"]] == LIBRARIES
    assert all(lib["status"] == "ok" and lib["version"] and lib["reason"] is None
               for lib in doc["libraries"])
    assert [item["input"] for item in doc["inputs"]] == values
    assert [item["status"] for item in doc["inputs"]] == ["same", "differ", "differ", "same", "differ"]
    assert doc["summary"] == {"inputs": len(values), "differ": 3, "exit_code": 1}

    for item in doc["inputs"]:
        assert set(item) == {"input", "status", "notes", "groups"}
        assert [group["label"] for group in item["groups"]] == [chr(65 + n) for n in range(len(item["groups"]))]
        assert all(set(group) == {"label", "libraries", "kind", "kind_text", "reading", "errors"}
                   for group in item["groups"])
        assert set(groups(item)) == set(LIBRARIES)
        assert sum(len(group["libraries"]) for group in item["groups"]) == len(LIBRARIES)

    iso, slash, rfc, invalid, rollover = map(groups, doc["inputs"])
    assert all(reading == {"zone": "fixed", "value": ISO.replace("Z", "+00:00"), "in_tz": None}
               for reading in iso.values())
    assert {name for name, reading in slash.items() if reading is not None} == {"dateutil", "pandas", "Date", "dayjs"}
    assert {slash[name]["zone"] for name in ("dateutil", "pandas")} == {"none"}
    assert {slash[name]["zone"] for name in ("Date", "dayjs")} == {"local"}
    assert {name for name, reading in rfc.items() if reading is not None} == {"dateutil", "pandas", "Date", "dayjs"}
    assert {rfc[name]["value"] for name in ("dateutil", "pandas", "Date", "dayjs")} == {
        ISO.replace("Z", "+00:00")
    }
    assert all(reading is None for reading in invalid.values())
    assert {name for name, reading in rollover.items() if reading is not None} == {"Date", "dayjs"}
    assert rollover["Date"]["value"] == "2026-03-02T00:00:00+00:00"
    assert rollover["dayjs"]["value"] == "2026-03-02T00:00:00"
    assert {note["code"] for note in doc["inputs"][1]["notes"]} == {"slash_date"}
    assert "nonexistent_date" in {note["code"] for note in doc["inputs"][4]["notes"]}

    text = reports["text"]
    assert "skipped: none\n" in text
    assert re.findall(r"^(SAME|DIFF)  (.+?)(?:  \d+ different readings)?$", text, re.MULTILINE) == [
        ("SAME" if item["status"] == "same" else "DIFF", item["input"]) for item in doc["inputs"]
    ]
    assert text.endswith("3 of 5 inputs read differently.\n")


@pytest.mark.parametrize(("lines", "libs", "code", "differ"), [
    ([ISO, INVALID], ",".join(LIBRARIES), 0, 0),
    ([ISO, INVALID], "dateutil", 2, 0),
    ([ISO, "10:30"], "fromisoformat,dateutil", 3, None),
    ([], "fromisoformat,dateutil", 3, None),
])
def test_batch_exit_codes(tmp_path, lines, libs, code, differ):
    path = tmp_path / "dates.txt"
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    for fmt in ("text", "json"):
        result = cli(tmp_path, "--file", str(path), "--libs", libs, *(["--json"] if fmt == "json" else []))
        if libs == ",".join(LIBRARIES) and fmt == "text":
            require_all_libraries(result.stdout.decode("utf-8"))
        assert result.returncode == code
        if code == 3:
            assert result.stdout == b"" and b"error:" in result.stderr
        else:
            assert result.stderr == b""
            if fmt == "json":
                doc = json.loads(result.stdout)
                assert doc["summary"] == {"inputs": len(lines), "differ": differ, "exit_code": code}
                assert len(doc["inputs"]) == (0 if code == 2 else len(lines))
            else:
                assert (b"parser(s) available" in result.stdout) == (code == 2)


@pytest.mark.parametrize("path_name", [
    "dates with 'quote' \\ backslash.txt",
    'dates with "quote" \\ backslash.txt',
])
def test_readme_batch_examples(tmp_path, path_name):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("### Check a list of dates\n", 1)[1].split("\n### ", 1)[0]
    assert all(value in section for value in (ISO, SLASH, RFC, INVALID))
    path = tmp_path / path_name
    path.write_text("\n".join((ISO, SLASH, RFC, INVALID)) + "\n", encoding="utf-8")
    commands = re.findall(r"^date-twinread (.+)$", section, re.MULTILINE)
    assert len(commands) == 2
    text_args, json_args = (
        [str(path) if arg == "dates.txt" else arg for arg in shlex.split(command)]
        for command in commands
    )
    assert "--json" not in text_args and "--json" in json_args
    text = cli(tmp_path, *text_args)
    report = cli(tmp_path, *json_args)
    pipe_args = shlex.split(re.search(r"cat dates\.txt \| date-twinread (.+?)`", section).group(1))
    pipe = cli(tmp_path, *pipe_args, stdin=path.read_bytes())
    assert text.returncode == report.returncode == pipe.returncode == 1
    assert text.stderr == report.stderr == pipe.stderr == b""
    assert json.loads(report.stdout) == json.loads(pipe.stdout)
    assert [item["input"] for item in json.loads(report.stdout)["inputs"]] == [ISO, SLASH, RFC, INVALID]
    assert [item["status"] for item in json.loads(report.stdout)["inputs"]] == ["same", "differ", "differ", "same"]
    assert "2 of 4 inputs read differently." in text.stdout.decode("utf-8")
