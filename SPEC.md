# date-twinread v1 Specification (2026-12-11)

## One-liner

Pass the same date string to the parsers actually used in Python and JavaScript, group the results to show which parser reads it as what time, which time zone it assumes, and which ones reject it, and explain the difference (for example, "same clock time, different time zone").

Users: teams passing date strings back and forth between Python and JS (API JSON, CSV imports, forms, database exports), and the coding agents writing code for them. The most common incidents are "date-only strings off by one day" and "invisible when CI is set to UTC".

## Scope

**In scope:**
- Command `date-twinread STRING [STRING ...]`, options:
  - `--file PATH`: one string per line; `-` means stdin. UTF-8; strip only a BOM and the line endings (`\n`, `\r\n`, `\r`), not other whitespace; skip empty lines. Can be used together with positional arguments (positional arguments come first).
  - `--tz NAME`: IANA time zone name. Affects display only: results with a time zone are also converted to and shown in this time zone. No conversion by default.
  - `--libs LIST`: comma-separated; run only the specified parsers. All seven by default.
  - `--csv PATH --column NAME`, `--no-header`, `--delimiter CHAR`: check one column of a CSV file (see [CSV column](#csv-column)).
  - `--json`: print a JSON report instead of text.
  - `--install-js`: install the Node libraries into the cache directory (see below).
  - `--version`; `-h`, `--help`.
- Seven parsers with fixed names and order (referred to below as the "canonical order"): `fromisoformat`, `dateutil`, `pandas`, `Date`, `dayjs`, `luxon`, `date-fns`.
- The output must include the version of each parser used in that run, because version changes can alter how strings are parsed.

**Out of scope (v1):**
- Temporal (not yet in Node 24), moment, Java, Go, and database date parsing.
- Format-string parsing (`strptime`, `dayjs(s, format)`); only compare each parser's default behavior.
- Reproducibility for incomplete strings: dateutil fills missing fields with "today", so results change every day. A time without a date in HH:MM form (`10:30`) is rejected with exit code 3; other incomplete strings, such as yearless ones, are not caught. Document this clearly in the README.
- MCP server, automatic string rewriting.

## Package

- PyPI name `date-twinread`; import name `date_twinread`; command `date-twinread` (`pyproject.toml` is already written; do not change dependencies or versions).
- `src/` layout, Python `>=3.11`. Runtime dependencies are only `python-dateutil` and `pandas`; everything else uses the standard library (`zoneinfo` for time zones).
- Managed with uv: `uv run pytest` must work out of the box. `uv.lock` is already generated; update it only if dependencies change. Expected values were measured against the versions pinned in `[tool.uv] constraint-dependencies`.
- The version number is defined only in `pyproject.toml`. Read `__version__` via `importlib.metadata.version("date-twinread")`.
- Files:
  - `src/date_twinread/libs.py`: adapters for the seven parsers, availability and version detection, `--install-js`.
  - `src/date_twinread/js_runner.js`: Node-side script (shipped as package data, already configured in `pyproject.toml`).
  - `src/date_twinread/compare.py`: readings, grouping, difference kinds, notes, report data structures.
  - `src/date_twinread/csv_input.py`: reading a `--csv` column, summing up its values by spelling, and finding the day/month order and possible ROC years of the whole column.
  - `src/date_twinread/cli.py`: argparse, text and JSON output, exit codes.
  - `src/date_twinread/__init__.py`
- Pre-existing files (do not modify):
  - `tests/expected.json`: readings for 25 strings across all seven parsers, measured on 2026-12-11. Python 3.11 and 3.13 produce identical results.
  - `tests/package.json`, `tests/package-lock.json`: pin the test Node libraries to dayjs 1.11.23, luxon 3.7.2, and date-fns 4.4.0. Install with `npm ci --prefix tests --ignore-scripts`.
  - `.github/workflows/test.yml`, `.github/workflows/publish.yml`, `LICENSE`, `.gitignore`.

## Readings

Each parser produces a **reading** for each string—one of three kinds, or a rejection:

| Reading | Meaning | `value` |
|---|---|---|
| `fixed` | A fixed instant in time, independent of the machine's time zone | Time converted to UTC (ISO string without time zone, to microsecond precision) |
| `local` | Interpreted in the machine's local time zone; the instant changes on a different machine | Clock time |
| `none` | Result has no time zone (Python naive datetime) | Clock time |
| Rejected | Raises an exception or returns an invalid value | None; includes `error`: first line of the message, up to 200 characters. Date strings are not secrets and may be printed as-is |

Comparisons are made to microsecond precision.

## Parsers

First determine whether each parser is available:
- Available: include `version`.
- `skipped`: include `reason`. Among the three Python parsers, `fromisoformat` is in the standard library and always available; `dateutil` and `pandas` are required dependencies and are skipped only if importing them fails.

| Name | How it parses | Reading | Version |
|---|---|---|---|
| `fromisoformat` | `datetime.datetime.fromisoformat(s)` | `fixed` if `tzinfo` is set, otherwise `none` | `Python 3.13.13` (`platform.python_version()`) |
| `dateutil` | `dateutil.parser.parse(s, tzinfos=...)`, all other arguments default; `tzinfos` keeps a numeric offset and leaves a bare abbreviation without a time zone | Same as above | `importlib.metadata.version("python-dateutil")` |
| `pandas` | `pandas.to_datetime(s)`, with all warnings suppressed. `NaT` counts as rejected, message `NaT`. Truncate nanoseconds to microseconds (`to_pydatetime(warn=False)`): tested `.1234567Z` yields `.123456`, consistent with the other Python parsers | Same as above | `importlib.metadata.version("pandas")` |
| `Date` | Node: `new Date(s)`; `getTime()` returning `NaN` counts as rejected, message `Invalid Date` | See below | `Node 24.23.0` (`process.versions.node`) |
| `dayjs` | Node: `dayjs(s)`, with no plugins loaded; `isValid()` returning false counts as rejected, message `Invalid Date` | See below | Library's `package.json` |
| `luxon` | Node: `DateTime.fromISO(s)`; `isValid` being false counts as rejected, message `<invalidReason>: <invalidExplanation>` | See below | Same as above |
| `date-fns` | Node: `parseISO(s)`; `getTime()` returning `NaN` counts as rejected, message `Invalid Date` | See below | Same as above |

### JS Parser Readings

JS results are always instants in time, so you cannot tell directly whether a parser used the machine's time zone. Therefore, the Node side must **run once in each of two machine time zones**: environment variables `TZ=UTC` and `TZ=Asia/Kathmandu` (UTC+05:45, no daylight saving time, and will not coincide with whole-hour offsets).

- Both valid with the same millisecond value: `fixed`, with `value` set to that instant in UTC.
- Both valid with different millisecond values: `local`, with `value` set to the clock time obtained by converting the `TZ=UTC` run's instant to UTC (on a UTC machine, local time is UTC).
- Either run invalid: rejected, using the message from the first invalid run.

Measured (`tests/expected.json`): `new Date('2026-03-08')` is `fixed` 2026-03-08 00:00; `dayjs('2026-03-08')` is `local` 2026-03-08 00:00; `datetime.fromisoformat('2026-03-08')` is `none` 2026-03-08 00:00.

### Node Side

- Spawn one `node js_runner.js` subprocess per machine time zone (without a shell), copying the current environment variables and setting `TZ`. Pass JSON over stdin: the list of strings, the JS parsers to run, and the search paths. Read JSON from stdout: each parser's version and path (or reason it was not found), and each string's millisecond value or `error`.
- Library resolution: `require.resolve(name, {paths: [process.cwd(), <cache directory>]})`. **The current directory takes precedence**, because the versions installed in the user's project are what they actually run. Find the version by walking upward from the resolved file to the first `package.json` whose `name` equals the library name. Tests must be able to point the search path to `tests/`. `Date` requires no library resolution.
- If `node` is not found: all four JS parsers are skipped with reason `node not found`. If a library is not found: reason `not installed (run date-twinread --install-js, or run from a project that has it)`.
- Each subprocess has a 30-second timeout; if either times out, all four are skipped with reason `node timed out`.

### `--install-js`

- Cache directory: `$XDG_CACHE_HOME/date-twinread/node`, falling back to `~/.cache/date-twinread/node` if unset.
- Print the command to be executed first, then run it (without a shell): `npm install --prefix <cache-dir> --ignore-scripts --no-audit --no-fund dayjs@1.11.23 luxon@3.7.2 date-fns@4.4.0`.
- Both the printed command and npm's output go to stderr; stdout is reserved for the report so `--json` can be parsed directly.
- On success: exit with code 0 if no strings were provided; otherwise proceed to comparison. Exit with code 3 if `npm` is not found, times out (120 seconds), or installation fails.

## Comparison

Each string is compared independently, considering only available parsers (skipped parsers are excluded).

1. **Grouping**: parsers with the same reading (both `zone` and `value` identical; all rejections count as the same regardless of error message) are grouped together. If there is only one group, the status is `same`; otherwise `differ`.
2. **Group ordering**: groups with more members come first; ties are broken by comparing each group's earliest member in canonical order, with the earlier one first. The first group is labeled `A`, followed by `B`, `C`, and so on.
3. **Difference kinds**: group A has no kind (`null`). Each other group is compared against group A by checking the following rules **in order**, stopping at the first match. `a` is group A's reading and `x` is this group's reading; "same millisecond" means both `value`s are equal after truncating microseconds to milliseconds (`microsecond // 1000 * 1000`):

| Kind | Condition | Description text (for text output) |
|---|---|---|
| `rejects` | x is rejected | rejects it |
| `accepts` | a is rejected | accepts it where A rejects |
| `precision` | both have the same `zone` and same millisecond | same time, but only to the millisecond |
| `zone_assumption` | both have different `zone` and same millisecond | same clock time, different time zone |
| `different_time` | none of the above hold | reads a different date or time |

4. **Notes**: attached only when status is `differ` (except `roc_year`, which is attached whatever the status), based on the literal input string (only `two_digit_year`, `year_zero`, `expanded_year`, `early_year`, `rounded_up`, `lowercase_tz` and `basic_format` also look at the readings), in the order below. An ISO 8601 date can also start with an expanded year, a sign and six digits (`+010000-01-01`):

| Code | Condition | Description text |
|---|---|---|
| `date_only` | entire string matches `^\d{4}-\d{2}-\d{2}$`, or is an ISO 8601 week date (`2026-W01-1`, `2026W011`, `2026-W01`) | date only: some parsers read it as UTC midnight, others as local midnight or with no time zone |
| `no_offset` | contains a clock time (`\d{1,2}:\d{2}`, not itself part of an offset) and neither ends with `Z`/`z`, ` UTC`, or ` GMT` (case-insensitive) nor has `Z`, `UTC`, `GMT`, or a numeric offset (`-05:00`, `-0500`, `-05`, `-5:00`, `-05:00:00`, `GMT-0500`) directly after a clock time (AM/PM may come between), and `ambiguous_zone` does not apply; or the entire string is an ISO 8601 date and time without a colon or offset (`20260308T000000`, `2026-03-08T00`, `2026-060T10`, `2026W011T100000`) | no UTC offset: each parser picks UTC, the machine's time zone, or none |
| `ambiguous_zone` | `CST` or `IST` (case-insensitive) directly after a clock time (AM/PM may come between) that is not itself part of an offset (`-06:00 CST`), not followed by a numeric offset (`Sun, 08 Mar 2026 10:00:00 CST`) | a time zone abbreviation is not a UTC offset: some parsers drop it, some assume one of its meanings, others reject the string — followed by the meanings of that abbreviation: ` (CST can be UTC-06:00 in North America, UTC+08:00 in China or UTC-05:00 in Cuba)` or ` (IST can be UTC+05:30 in India, UTC+01:00 in Ireland or UTC+02:00 in Israel)` |
| `ordinal_date` | the date is an ISO 8601 ordinal date, alone or before a time: a year, `-` and three digits (`2026-060`), or a year and `001` to `366` (`2026060`) | ISO 8601 ordinal date, a year and the day of that year (2026-060 is March 1): some parsers reject it, others read the digits as a month and a day |
| `nonexistent_date` | starts with a numeric date that does not exist (month not in 1–12, or day not in that month): year-month-day separated by `-`, `/` or `.` (one- or two-digit month and day; the year has four digits, or five or six with an optional sign), compact `YYYYMMDD` not followed by another digit, or a slash date ending in a four-digit year that exists neither as month/day nor as day/month, or three one- or two-digit numbers separated by `-` or `.` that name no real date as year-month-day, month-day-year or day-month-year in the 1900s or 2000s (`99-02-30`), or an ISO 8601 week date whose week is not in that year or whose day is not 1–7 (`2025-W53-1`), or an ordinal date whose day is not in that year (`2026-366`), or an RFC 2822 date, with or without a weekday, whose day is not in that month (`Mon, 31 Apr 2026`; with a two-digit year, in neither the 1900s nor the 2000s) | this date does not exist: some parsers roll it over into another date instead of rejecting it |
| `weekday_mismatch` | starts with an RFC 2822 date with a weekday (`Mon, 01 Apr 2026`, case-insensitive; also with full names or without the comma, `Monday 1 April 2026`) that exists but falls on another weekday; with a two-digit year, on another weekday in both the 1900s and 2000s | the weekday does not match the date: parsers that accept the string ignore the weekday instead of rejecting it |
| `hour_24` | contains `T24:`, `t24:` or ` 24:`; starts with `24:`; or an ISO 8601 date followed by hour 24 without a colon (`2026-03-08T24`, `20260308T2400`, `20260308T240000Z`) | 24:00 is the end of the day in ISO 8601: some parsers read it as the next midnight, others reject it |
| `leap_second` | second 60 in a clock time (`23:59:60`, not part of an offset), or in an ISO 8601 date and time without colons (`20161231T235960`), or in a date and time of 14 digits (`20161231235960`) | second 60 is a leap second: most parsers reject it, others roll it over into the next minute or drop it |
| `sub_millisecond` | matches `:\d{2}[.,]\d{4,}`, or an ISO 8601 date and `HHMMSS` time without colons followed by `[.,]\d{4,}` (`20260308T100000.123456Z`) | more than 3 fractional digits: JavaScript keeps milliseconds only |
| `slash_date` | starts with `^\d{1,2}/\d{1,2}/\d{2,4}`; with a four-digit year, only if month/day and day/month are both real dates and differ | slash dates are ambiguous: month/day in the US, day/month in most other places |
| `day_first_date` | starts with a slash date ending in a four-digit year that exists as day/month but not as month/day | the first number is over 12, so only day/month works: some parsers read it that way, others expect month/day and reject it |
| `two_digit_year` | starts with three one- or two-digit numbers separated by `-` or `.` (`26-03-08`, `03.04.69`); or, in any layout, two readings fall on the same month and day exactly 100 years apart (`Mar 8 69`) | two-digit year: parsers can disagree on the century (1969 or 2069) and on which number is the year |
| `year_zero` | starts with the year `0000` (or `+000000`, `-000000`) followed by `-`, `/`, `.`, an ISO 8601 week or a compact `MMDD` or day of the year (`0000060`; after `+000000` or `-000000` only before a time: `+000000060T00Z`); every Python parser that ran rejects the string and another parser accepts it (`0000-01-01T00:00:00Z`) | year 0 is 1 BC in ISO 8601, but Python's datetime starts at year 1: the Python parsers here reject it |
| `expanded_year` | starts with a date whose year has a sign and six digits (`+010000-01-01`, `+010000-060`, `+010000-W01`, `+0100000101T00`), or five or six digits with an optional sign in a year-month-day date separated by `-` (`10000-01-01`), other than year 0; every Python parser that ran rejects the string and another parser accepts it | a year with more than four digits: the Python parsers here reject it, and ISO 8601 and JavaScript write it with a sign and six digits (+010000-01-01T00:00:00Z) |
| `early_year` | starts with a year from `0000` to `0099` followed by `-`, `/`, `.` or a compact `MMDD` or day of the year, and the year of a reading, or of the day before it, is exactly 1900 or 2000 later (`0001-01-01`; `0099-12-31T23:59:60`, which `dayjs` reads as 2000-01-01) | year 0 to 99 written with four digits: some parsers add 1900 or 2000 to it |
| `unix_timestamp` | entire string is 10 or 13 ASCII digits, or `-` and 1 to 9 ASCII digits not starting with 0 | 10 or 13 digits look like a Unix timestamp, but no parser here reads a string as one: convert it to a number first — followed by the moment those digits stand for: ` (in seconds, that is 2026-03-08T10:00:00Z)`, or `in milliseconds` for 13 digits. With a minus sign: a minus sign and digits can be a Unix timestamp before 1970, but no parser here reads a string as one: convert it to a number first — followed by the moment in both units: ` (in seconds, that is 1969-12-31T00:00:00Z; in milliseconds, that is 1969-12-31T23:58:33.600Z)` |
| `rounded_up` | the `sub_millisecond` condition holds, and one reading is exactly 1 millisecond after another when both are cut to milliseconds (`2026-04-01T23:59:59.9999999Z`, which `date-fns` reads as the next midnight) | a parser rounds the fraction up instead of dropping the extra digits: the reading can move to the next second, or even the next day |
| `lowercase_tz` | starts with an ISO 8601 date, a lowercase `t` and an hour, or ends with a clock time and a lowercase `z`; some but not all parsers reject the string, or it ends with `z` and the accepted readings differ in `zone`; and neither `leap_second` nor `nonexistent_date` applies (`2026-03-08t10:00:00z`) | lowercase t or z: some parsers only accept upper case and reject the string, and pandas drops a lowercase z instead of reading it as UTC |
| `basic_format` | entire string is a date and time in ISO 8601 basic format (`20260401T120000Z`, `2026W143T1200+0800`, also with a lowercase `t` or `z`), at least one parser accepts it and at least one rejects it, and no note other than `no_offset`, `year_zero` and `lowercase_tz` applies | ISO 8601 basic format, written without - and : separators: some parsers only read the extended format (2026-03-08T10:00:00Z) and reject this one |
| `roc_year` | entire string, outer whitespace aside, may be a date in the ROC (Minguo) calendar, whose year is the Gregorian year minus 1911: a year from 100 to 199 (also written with a leading zero, `0115`), a month from 1 to 12 and a day from 1 to 31, separated by the same `/`, `-` or `.`, month and day both zero-padded or neither (`115/12/25`, `115.01.05`); or the same after `民國` or `中華民國`, or `民國115年12月25日`, with any year from 1 to 999 and any padding. The status and the exit code do not change | this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year minus 1911 — followed by `; if so, it is 2026-12-25 in the Gregorian calendar`, or, if there is no such day (`114/2/29`), `; if so, the date does not exist: there is no 2025-02-29 in the Gregorian calendar` |

## CSV column

`--csv PATH --column NAME` compares the values of one column. It cannot be combined with strings or `--file`; `--column`, `--no-header` and `--delimiter` need `--csv`.

- **Reading**: UTF-8, an optional BOM removed; the standard `csv` module in strict mode, so an unclosed quote is an error instead of swallowing the rest of the file. `--delimiter` is one character (not `"` or a line break) or the word `tab`; the default is a comma. Records with no characters at all (empty lines) are not rows.
- **Column**: the name must match one header field exactly, spaces included. With `--no-header`, `--column` is a number counted from 1.
- **Values** are passed to the parsers unchanged. A value that is empty or only whitespace is blank, and so is the value of a row that ends before the column (also counted as short). Blank values are counted, not compared.
- **Line numbers** are physical lines of the file; a record is reported on the line it starts on. At most the first 5 are listed.
- **Limit**: each distinct value is compared once, and only the first 2,000 in order of appearance. The rest are skipped and counted.
- **Spelling**: the value with each ASCII digit replaced by `9` and each ASCII letter by `A`. Every compared value has its own result; within a spelling, values with the same status, notes, parser groups, kinds and zones form one *outcome*, described by its first value. Spellings with differences come first, then those with more rows; outcomes are ordered the same way.
- **Hint** `mixed_order`: values of one spelling start with two one- or two-digit numbers and a two- or four-digit year, separated by the same `/`, `-` or `.`; in one value only the first number can be the day (13–31, the other 1–12), and in another only the second. Skipped values count too. The hint does not change the exit code.
- **Column order**: the day/month evidence of the whole column, across spellings; skipped values count too. It never changes the file, the hints, the groups or the exit code.
  - *Counted* values have two one- or two-digit numbers and a two- or four-digit year, separated by the same `/`, `-` or `.`, followed by nothing or by a time (after whitespace, a comma or `T`), with optional outer whitespace. Everything else that is not blank is *other*. The third number is always taken as the year; two digits mean 1969–2068, as in `strptime`.
  - Each counted row is in one class, by whether day/month and month/day are real dates: `day_first` (only day/month), `month_first` (only month/day), `either` (both, and they differ), `same_date` (both, day equals month), `invalid` (neither).
  - *Status*: `mixed` with both `day_first` and `month_first` rows; `day_first` or `month_first` with only one of them; otherwise `undecided` with `either` rows, or `no_effect` without.
  - *Formats*, only for `day_first` and `month_first`: the `strptime` formats of all counted rows that are not `invalid`, most rows first. If the text after the date is not a time `strptime` can read, the format covers only the date (`whole_value` is false). A single `format` is given only if one format reads all of these rows completely.
- **ROC years**: the values with the `roc_year` condition, summed up over the whole column, across spellings; skipped values count too. It never changes the file, the groups or the exit code.
  - *Status*, by the share of rows that are not blank: `all`, `most` (more than half) or `some`. With `some`, the text says that the column as a whole does not look like one.
  - The other rows that are not blank are *four-digit year* (a numeric date that starts with a four-digit year other than `0nnn`, `YYYYMMDD` and `2026年` included, or ends the date with one, `12/25/2026`) or *other*. Four-digit years get a warning.
  - *Python code*, for `all` and `most`: a function `roc_to_date` that uses only the standard library and only ASCII characters. It raises `ValueError` for a date that does not exist and for every value without the `roc_year` condition, so it never converts a row that the report does not count.
- **Errors** (exit code 3): options combined wrongly, unreadable file, invalid CSV, bad delimiter, unknown or repeated column name (the message lists the names, or the positions), bad column number, no data rows, only blank values, or a time without a date.

Text output: after the header, `column '<name>': <rows>, <distinct values>, <blank>`; for each spelling `DIFF|SAME  <spelling>  <n> of <m> rows read differently`, then its outcomes with their row counts, lines, an example and its readings; then skipped values and hints. If the column has counted dates, a `day/month order:` section comes between the column line and the first spelling: the status with the format or formats, one line for each class with rows (row count, first example and its line), and the number of other rows. It is left out when the only counted row is a single `either` row among other rows, which says nothing about the column. If a value may have an ROC year, a `possible ROC years:` section follows: the status with the row count and lines, the first 3 distinct values with their converted dates, the rows whose converted date does not exist, the rows with four-digit years, the other rows, and the Python code. The `roc_year` note is then not repeated under the outcomes. Values that contain unprintable characters or outer whitespace are printed quoted and escaped. Spellings of which no value was compared are summed up in one entry.

JSON output: `inputs` and `summary` cover the distinct values that were compared. A `csv` object is added at the end:

- `column` (`null` with `--no-header`), `column_number`, `rows`, `distinct_values`, `blank_rows`, `short_rows`, `skipped_values`, `skipped_rows`, `differ_rows`.
- `column_order`: `null` if no row is counted; otherwise `status`, `counted_rows`, `other_rows`, one object for each class (`rows`, `example`, `line`; the last two `null` without rows), `format` (or `null`) and `formats` (`format`, `whole_value`, `rows`; empty unless the status is `day_first` or `month_first`). The classes add up to `counted_rows`. It is present even when fewer than 2 parsers are available.
- `roc_year`, after `groups`, only if a value may have an ROC year (otherwise the key is absent): `status`, `text`, `rows`, `lines`, `examples` (`input`, `line`, `gregorian`, `exists`), `nonexistent` and `four_digit_year` (`rows`, `lines`, `example`), `other` (`rows`, `lines`) and `python` (`null` for `some`). The notes in `outcomes` and `inputs` still include `roc_year`.
- `groups`, one per spelling: `pattern`, `example`, `rows`, `distinct_values`, `lines`, `differ_rows`, `skipped_values`, `skipped_rows`, `hints` (`code`, `text`) and `outcomes` (`rows`, `lines`, and `example`, which has the form of an `inputs` entry).
- With fewer than 2 parsers nothing is compared: every value counts as skipped and `differ_rows` is `null`.

## Exit Codes

| Code | Meaning |
|---|---|
| 0 | At least 2 parsers available, and every string is `same` (all rejecting also counts as agreement); or `--install-js` without strings succeeded; or `--help` or `--version` |
| 1 | At least 2 parsers available, and at least one string is `differ` |
| 2 | Fewer than 2 parsers available, so comparison is not possible; or, with `--csv`, no value is `differ` but some were skipped |
| 3 | Argument error: no strings given (and no `--install-js`), a time without a date, `--file` unreadable, time zone does not exist, unrecognized name in `--libs` or an empty list, a `--csv` usage or reading error (see [CSV column](#csv-column)), or `--install-js` failed. argparse errors must also return 3, not 2 |

## Output

### Text (default)

`date-twinread 2026-03-08` (when all parsers are available):

```
date-twinread 0.1.0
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
```

With `--tz America/New_York`, the first line becomes `date-twinread 0.1.0  UTC times also shown in America/New_York`, and group C's line becomes:

```
     Sun 2026-03-08 00:00 UTC = Sat 2026-03-07 19:00-05:00 America/New_York
```

- Time format: `%a %Y-%m-%d %H:%M`; append `:%S` if seconds or microseconds are non-zero; if microseconds are non-zero, also append `.` and 6-digit microseconds with trailing zeros stripped (`.123`, `.123456`).
- Reading format: `fixed` is `<time> UTC`, with ` = <time in --tz><offset +HH:MM> <--tz name>` appended when `--tz` is set; `local` is `<time>, machine local time`; `none` is `<time>, no time zone`.
- Rejected groups do not print a reading; instead, print one line per parser: `     <name>: <error>`.
- Notes follow the groups, one `  note: <text>` line each; a `same` string can only have `roc_year`.
- For `same` where all parsers reject: print `     rejected by every parser` on the line after `SAME  <string>`. For other `same` cases: print the reading on the next line.
- The `skipped:` line uses the format `name (reason)`, comma-separated; print `none` if there are none.
- Print the input string verbatim after `DIFF`/`SAME`.

### JSON (`--json`)

```json
{
  "tool": "date-twinread", "version": "0.1.0", "tz": null,
  "libraries": [{"name": "fromisoformat", "status": "ok", "version": "Python 3.13.13", "reason": null}],
  "inputs": [{
    "input": "2026-03-08", "status": "differ",
    "notes": [{"code": "date_only", "text": "..."}],
    "groups": [{
      "label": "C", "libraries": ["Date"],
      "kind": "zone_assumption", "kind_text": "same clock time, different time zone",
      "reading": {"zone": "fixed", "value": "2026-03-08T00:00:00+00:00", "in_tz": null},
      "errors": {}
    }]
  }],
  "summary": {"inputs": 1, "differ": 1, "exit_code": 1}
}
```

- `libraries` follows canonical order, with `status` set to `ok` or `skipped`.
- `value`: for `fixed`, UTC ISO 8601 (with `+00:00`); for `local` and `none`, ISO 8601 without a time zone. `in_tz`: populated only for `fixed` when `--tz` is set (ISO 8601 converted to `--tz`, with offset), otherwise `null`. For an accepted moment outside Python's `datetime` range, `value` is `null` and `display_error` says why.
- With fewer than 2 parsers, `inputs` is empty, while `summary.inputs` still counts the strings.
- For rejected groups, `reading` is `null` and `errors` is `{name: message}`; for other groups, `errors` is `{}`. For group A, `kind` and `kind_text` are `null`.

## Tests

- `tests/test_libs.py`: run every parser on every case in `expected.json`, comparing `zone` and `value` (parsed into a datetime before comparing), or rejection. Resolve Node libraries from `tests/`; skip with a reason if `node` or a library is not found; **when the `CI` environment variable is set, turn skips into failures** (every library is installed in CI, so a skip means library resolution is broken).
- `tests/test_compare.py`: use synthetic data to test grouping, group ordering, every difference kind, and every note.
- `tests/test_cli.py`: exit codes 0, 1, 2, 3; verbatim comparison of text output for `2026-03-08` (excluding the `read by:` line), once with and once without `--tz America/New_York`; JSON structure; `--file -` reading from stdin; invalid `--libs` name, invalid time zone, and nonexistent `--file` all return 3; stdout is empty when `--install-js` fails.
- `tests/test_csv_input.py`: `--csv` reading, grouping, limits and errors; and, against `tests/baseline_outputs.json` (recorded before `--csv` was added), byte-for-byte output of the other modes.
- `tests/test_column_order.py`: the column order: every class and status, formats checked with `strptime`, file lines, text and JSON agreement, and unchanged exit codes.
- `tests/test_ordinal_rfc_zone.py`: ordinal dates, RFC 2822 weekdays and nonexistent dates, and `CST`/`IST`, on synthetic and real readings.
- `tests/test_roc_year.py`: the `roc_year` note, the ROC years of a column, and the printed Python code, which is executed.
- `tests/test_docs.py`: the options, defaults, examples and exit codes in `README.md`, and the options and exit codes here, against the real command.
- CI and publish workflows are already in place (see above); all tests must pass in that environment with no skips.

## Agent skill

`skills/date-twinread/SKILL.md` (in English), with `name` and `description` in frontmatter. Contents:
- When to use: date strings passed between Python and JS (API JSON, CSV imports, forms, database text exports); date-only strings; timestamps without an offset; user-entered dates; timestamps with microseconds sent to JS; "it works on my machine, off by one day for the user".
- How to run: `uvx date-twinread '<string>' --tz <user-tz>`; to include JS parsers, run `uvx date-twinread --install-js` once first, or run from a project directory that already has those libraries installed. Use `--file` for multiple strings.
- How to interpret the results and exit codes.
- Remediation principles: always send instants with an offset (`Z` or `+08:00`); treat date-only values as dates and avoid passing them through `new Date()` on either side; reject nonexistent dates on both sides; do not rely on the machine's time zone; use at most 3 fractional digits for timestamps sent to JS.

## README

In English. Start with a one-sentence description, followed by three examples using actual command output for `2026-03-08 --tz America/New_York`, `2026-02-30`, and `2026-067` (**paste real execution output; do not write it by hand**), then cover installation, options, exit codes, `--install-js`, how `Date` and JS readings are determined (running once in each of two machine time zones), what is not supported and why, and how versions affect results.
