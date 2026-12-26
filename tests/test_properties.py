"""Bounded, offline CLI properties about our own input and report contract."""

import json

from hypothesis import HealthCheck, given, settings, strategies as st

from date_twinread.cli import run


FUZZ = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
UNICODE = st.one_of(
    st.text(max_size=60),
    st.lists(st.integers(0, 0x10FFFF).map(chr), min_size=1, max_size=20).map("".join),
    st.sampled_from(["", " \t", "null", "NULL", "NaN", "nan", "\x00", "\r", "\n", "\ud800"]),
)


def assert_report(code, out, value):
    assert code in {0, 1, 2, 3}
    doc = json.loads(out)
    assert set(doc) >= {"tool", "version", "tz", "libraries", "inputs", "summary"}
    assert doc["tool"] == "date-twinread"
    assert doc["summary"]["inputs"] == 1
    assert doc["inputs"][0]["input"] == value
    assert doc["inputs"][0]["status"] in {"same", "differ"}
    assert doc["inputs"][0]["groups"]
    assert doc["summary"]["differ"] == (code == 1)
    assert set(doc["inputs"][0]) >= {"input", "status", "notes", "groups"}
    for group in doc["inputs"][0]["groups"]:
        assert set(group) >= {"label", "libraries", "kind", "kind_text", "reading", "errors"}


@FUZZ
@given(UNICODE)
def test_arbitrary_unicode_json_is_utf8_and_complete(capsys, value):
    code = run(["--libs", "fromisoformat,dateutil", "--json", "--", value])
    out, err = capsys.readouterr()
    assert err == ""
    out.encode("utf-8")
    assert_report(code, out, value)


@FUZZ
@given(UNICODE)
def test_arbitrary_unicode_text_is_utf8_and_has_exit_code(capsys, value):
    code = run(["--libs", "fromisoformat,dateutil", "--", value])
    out, err = capsys.readouterr()
    assert err == ""
    out.encode("utf-8")
    assert code in {0, 1}
    assert "read by: " in out
    assert "1 inputs read differently." in out


@FUZZ
@given(st.text(alphabet="A0\x00\n\r\t\U0001f600", min_size=1024, max_size=1200))
def test_long_control_input_stays_bounded(capsys, value):
    value *= 10
    code = run(["--libs", "fromisoformat,dateutil", "--json", "--", value])
    out, err = capsys.readouterr()
    assert err == ""
    assert_report(code, out, value)
    for group in json.loads(out)["inputs"][0]["groups"]:
        assert all(0 < len(message) <= 200 for message in group["errors"].values())


@FUZZ
@given(st.lists(st.sampled_from(["2026-03-08", "2026-03-08T10:00:00Z", " ", "null"]), min_size=1, max_size=4), st.sampled_from(["\n", "\r\n", "\r"]))
def test_file_line_endings_preserve_each_value(capsys, tmp_path, values, ending):
    path = tmp_path / "dates.txt"
    path.write_bytes((ending.join(values) + ending).encode("utf-8"))
    code = run(["--libs", "fromisoformat,dateutil", "--json", "--file", str(path)])
    out, err = capsys.readouterr()
    assert err == ""
    assert code in {0, 1}
    doc = json.loads(out)
    assert [item["input"] for item in doc["inputs"]] == values
    assert doc["summary"]["inputs"] == len(values)


@FUZZ
@given(st.binary(min_size=1, max_size=30))
def test_file_encoding_boundary_is_report_or_usage(capsys, tmp_path, data):
    path = tmp_path / "bytes.txt"
    path.write_bytes(data)
    code = run(["--libs", "fromisoformat,dateutil", "--json", "--file", str(path)])
    out, err = capsys.readouterr()
    if code == 3:
        assert out == ""
        assert "cannot read --file" in err or "no date strings given" in err
    else:
        assert code in {0, 1}
        assert err == ""
        doc = json.loads(out)
        assert doc["summary"]["inputs"] == len(doc["inputs"])
        assert doc["inputs"]
