"""README.md, SPEC.md and SKILL.md against the real command: options, defaults, examples and exit codes."""

import io
import json
import re
import shlex
import sys

import pytest
from test_cli import TESTS_DIR, require_all_libraries

from date_twinread.cli import build_parser, run
from date_twinread.compare import LIBRARIES
from date_twinread.libs import JS_PACKAGES, install_command

ROOT = TESTS_DIR.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
FENCE = re.compile(r"^```\w*\n(.*?)^```$", re.MULTILINE | re.DOTALL)
FLAG = re.compile(r"(?<![\w-])--?[a-z][a-z-]*")
OPTIONS = {flag: action for action in build_parser()._actions for flag in action.option_strings}


def other_doc(name):
    path = ROOT / name
    if not path.exists():  # the source distribution has README.md, but not these
        pytest.skip(f"{name} is not here")
    return path.read_text(encoding="utf-8")


def section(text, heading):
    level = heading.split(" ")[0]
    body = text.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"^#{{1,{len(level)}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def table(text):
    """{first cell: second cell} of the first Markdown table."""
    rows = re.search(r"^\|.*?(?=^[^|]|\Z)", text, re.MULTILINE | re.DOTALL).group().splitlines()[2:]
    return dict([cell.strip() for cell in row.strip("|").split("|", 1)] for row in rows)


OPTION_ROWS = table(section(README, "## Usage"))
README_CODES = table(section(README, "### Exit codes"))


def commands(text):
    """The arguments of every date-twinread command in the code blocks."""
    found = []
    text = re.sub(r"<[^<>\n]+>", "X", text)  # placeholders such as <the user's time zone>
    inline = re.findall(r"`(uvx date-twinread [^`\n]+)`", text)
    for block in [*FENCE.findall(text), *inline]:
        for line in block.splitlines():
            match = re.match(r"(?:\$ |cat \S+ \| )?(?:uvx )?date-twinread (?![\d.]+(?: |$))(.*)", line)
            if match and "[" not in line:
                found.append(shlex.split(match[1]))
    return found


# (arguments and output, exit code): the code is the last one named before the example
EXAMPLES = [
    (match[1], int(re.findall(r"\(exit code (\d)", README[:match.start()])[-1]))
    for match in FENCE.finditer(README) if match[1].startswith("$ date-twinread ")
]
CSV_FILES = dict(re.findall(r"For this `(\w+\.csv)`:\n\n```\n(.*?)^```$", README, re.MULTILINE | re.DOTALL))


@pytest.fixture(autouse=True)
def example_folder(monkeypatch, tmp_path):
    """A folder with the README's CSV files, and the Node libraries of tests/ as the cache."""
    cache = tmp_path / "cache" / "date-twinread"
    cache.mkdir(parents=True)
    (cache / "node").symlink_to(TESTS_DIR, target_is_directory=True)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for name, text in CSV_FILES.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)


def call(capsys, *argv):
    try:
        code = run(list(argv))
    except SystemExit as exc:  # argparse exits by itself
        code = exc.code
    out, err = capsys.readouterr()
    return code, out, err


def comparable(output):
    """The report without what depends on the Python, Node and package version."""
    output = re.sub(r"^date-twinread [\d.]+", "date-twinread X", output, flags=re.MULTILINE)
    output = re.sub(r"\((Python|Node) [^)]+\)", r"(\1 X)", output)
    if sys.version_info >= (3, 14):  # more detailed errors, see "Versions matter"
        output = re.sub(r"^     (fromisoformat|dateutil|pandas): .*", r"     \1: X", output, flags=re.MULTILINE)
    return output


# --- options -----------------------------------------------------------------


def test_option_table_is_the_same_as_help(capsys):
    code, help_text, _ = call(capsys, "--help")
    assert code == 0
    in_help = set(FLAG.findall(re.search(r"^options:\n(.*?)\n\n", help_text, re.MULTILINE | re.DOTALL)[1]))
    documented = [flag for cell in OPTION_ROWS for flag in FLAG.findall(cell)]
    assert len(documented) == len(set(documented))
    assert set(documented) == set(OPTIONS)
    assert set(OPTIONS) <= in_help
    for cell in OPTION_ROWS:
        names = re.findall(r"`([^`]+)`", cell)
        assert [name.partition(" ")[2] for name in names] == [OPTIONS[n.split(" ")[0]].metavar or "" for n in names]


def test_synopsis_and_spec_list_every_option():
    synopsis = FENCE.search(section(README, "## Usage"))[1]
    assert set(FLAG.findall(synopsis)) | {"--help"} == set(OPTIONS)
    scope = section(other_doc("SPEC.md"), "## Scope").split("**Out of scope")[0]
    assert set(FLAG.findall(scope)) == set(OPTIONS)


@pytest.mark.parametrize("name", ["README.md", "skills/date-twinread/SKILL.md"])
def test_every_documented_command_is_accepted_by_the_parser(name):
    found = commands(other_doc(name))
    assert found
    for argv in found:
        build_parser().parse_args(argv)


def test_documented_defaults(capsys):
    _, out, _ = call(capsys, "2026-03-08", "--json")
    doc = json.loads(out)
    assert [lib["name"] for lib in doc["libraries"]] == list(LIBRARIES)
    assert "`" + ",".join(LIBRARIES) + "`" in OPTION_ROWS["`--libs LIST`"]
    assert "The default is all seven" in OPTION_ROWS["`--libs LIST`"]
    assert doc["tz"] is None
    assert "By default, only UTC is shown" in OPTION_ROWS["`--tz NAME`"]
    argv = ["--csv", "orders.csv", "--column", "created_at", "--libs", "dateutil,pandas"]
    assert call(capsys, *argv) == call(capsys, *argv, "--delimiter", ",")
    assert "The default is a comma" in OPTION_ROWS["`--delimiter CHAR`"]


def test_file_encoding_is_documented(capsys, tmp_path):
    row = OPTION_ROWS["`--file PATH`"]
    (tmp_path / "bom.txt").write_bytes(b"\xef\xbb\xbf2026-03-08\n\n 2026-03-09\r")
    _, out, _ = call(capsys, "--file", "bom.txt", "--json", "--libs", "fromisoformat,dateutil")
    assert [item["input"] for item in json.loads(out)["inputs"]] == ["2026-03-08", " 2026-03-09"]
    assert "byte order mark" in row
    (tmp_path / "latin.txt").write_bytes(b"8 M\xe4r 2026\n")
    assert call(capsys, "--file", "latin.txt")[0] == 3
    assert "UTF-8" in row


def test_string_that_starts_with_a_minus_sign(capsys):
    value = "-000001-01-01"
    if sys.version_info < (3, 14):  # argparse of Python 3.14 takes this one for a negative number
        assert call(capsys, value, "--libs", "fromisoformat,dateutil")[0] == 3
    assert call(capsys, "--libs", "fromisoformat,dateutil", "--", value)[0] == 0
    assert call(capsys, "-86400", "--libs", "fromisoformat,dateutil")[0] == 0
    assert f"`date-twinread -- {value}`" in section(README, "## Usage")


def test_install_command():
    command = " ".join(install_command()).replace(install_command()[3], "<cache folder>")
    assert f"```\n{command}\n```" in section(README, "## `--install-js`")
    assert "Installs {}, {} and {} into".format(*(f"`{p}`" for p in JS_PACKAGES)) in README


# --- examples ----------------------------------------------------------------


def test_examples_are_found():
    assert len(EXAMPLES) == README.count("\n$ date-twinread ") >= 7
    assert set(CSV_FILES) == {"orders.csv", "mixed.csv", "contracts.csv"}


@pytest.mark.parametrize("block,expected_code", EXAMPLES, ids=[b.splitlines()[0][16:] for b, _ in EXAMPLES])
def test_example_output_and_exit_code(capsys, block, expected_code):
    command, expected = block.split("\n", 1)
    code, out, err = call(capsys, *shlex.split(command)[2:])
    require_all_libraries(out)
    assert comparable(out) == comparable(expected)
    assert (code, err) == (expected_code, "")


def test_tsv_and_pipe_examples(capsys, monkeypatch, tmp_path):
    tsv, pipe = commands(section(README, "#### Other input and JSON"))
    orders = CSV_FILES["orders.csv"]
    (tmp_path / "orders.tsv").write_text(orders.split("\n", 1)[1].replace(",", "\t"), encoding="utf-8")
    code, out, err = call(capsys, *tsv)
    require_all_libraries(out)
    assert (code, err) == (1, "")
    assert "column 2: 6 rows, 5 distinct values, 1 blank" in out
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(orders.encode("utf-8"))))
    from_pipe = call(capsys, *pipe)
    assert from_pipe == call(capsys, "--csv", "orders.csv", *pipe[2:])
    assert from_pipe[0] == 1


# --- exit codes and output -----------------------------------------------------

TWO = ["--libs", "fromisoformat,dateutil"]


@pytest.mark.parametrize("argv,code,words", [
    (["2026-03-08", *TWO], 0, "every string was read the same way"),
    (["no date", *TWO], 0, "rejected by all counts as the same"),
    (["--help"], 0, "`--help`"),
    (["--version"], 0, "`--version`"),
    ([" 2026-03-08", *TWO], 1, "at least one string was read differently"),
    (["2026-03-08", "--libs", "dateutil"], 2, "fewer than 2 parsers"),
    (["--csv", "many.csv", "--column", "d", *TWO], 2, "skipped some values"),
    ([], 3, "no strings"),
    (["10:30"], 3, "time without a date"),
    (["--file", "missing.txt"], 3, "unreadable `--file`"),
    (["2026-03-08", "--tz", "Mars/Base"], 3, "unknown time zone"),
    (["2026-03-08", "--libs", "date"], 3, "unknown name in `--libs`"),
    (["2026-03-08", "--libs", ","], 3, "empty `--libs`"),
    (["2026-03-08", "--nope"], 3, "unknown option"),
    (["2026-03-08", "--column", "d"], 3, "options that do not go together"),
    (["2026-03-08", "--csv", "orders.csv", "--column", "id"], 3, "options that do not go together"),
    (["--csv", "orders.csv", "--column", "nope"], 3, "a `--csv` column that cannot be read"),
])
def test_exit_code_table(capsys, tmp_path, argv, code, words):
    (tmp_path / "many.csv").write_text("d\n" + "".join(f"no date {i}\n" for i in range(2001)), encoding="utf-8")
    assert call(capsys, *argv)[0] == code
    assert words in README_CODES[str(code)]


def test_exit_code_table_for_install_js(capsys, monkeypatch):
    monkeypatch.setattr("date_twinread.libs.install_js", lambda log: (True, ""))
    assert call(capsys, "--install-js")[0] == 0
    assert "`--install-js` without strings succeeded" in README_CODES["0"]
    monkeypatch.setattr("date_twinread.libs.install_js", lambda log: (False, "npm not found"))
    assert call(capsys, "--install-js")[0] == 3
    assert "`--install-js` failed" in README_CODES["3"]
    assert set(README_CODES) == set(table(section(other_doc("SPEC.md"), "## Exit Codes"))) == {"0", "1", "2", "3"}


def test_moment_outside_the_datetime_range(capsys):
    readings = section(README, "### Readings")
    for value, zone in (("+010000-01-01T00:00:00Z", "fixed"), ("+010000-01-01T00:00:00", "local")):
        argv = [value, "--libs", "Date,luxon"]
        _, out, _ = call(capsys, *argv)
        require_all_libraries(out)
        shown = out.splitlines()[5].strip()
        reading = json.loads(call(capsys, *argv, "--json")[1])["inputs"][0]["groups"][0]["reading"]
        assert (reading["zone"], reading["value"]) == (zone, None) and reading["display_error"]
        assert f"`{zone}`" in readings and "`reading.display_error`" in readings
        if zone == "fixed":
            assert f"`{shown}`" in readings


def test_json_keys(capsys):
    _, out, _ = call(capsys, "--csv", "contracts.csv", "--column", "signed_on", "--libs", "dateutil,pandas", "--json")
    doc = json.loads(out)
    text = section(README, "#### Other input and JSON")
    assert [key for key in doc["csv"] if f"`{key}`" not in text] == []
    assert [key for key in doc["summary"] if f"`summary.{key}`" not in README] == []
    example = json.loads(re.search(r"```json\n(.*?)```", other_doc("SPEC.md"), re.DOTALL)[1])
    del doc["csv"]
    assert list(example) == list(doc)
    assert list(example["summary"]) == list(doc["summary"])
    assert example["summary"]["exit_code"] == 1


def test_json_without_a_comparison(capsys):
    code, out, _ = call(capsys, "2026-03-08", "--libs", "dateutil", "--json")
    doc = json.loads(out)
    assert (code, doc["inputs"], doc["summary"]["inputs"]) == (2, [], 1)
    assert "With fewer than 2 parsers, `inputs` is empty" in section(README, "### Exit codes")
