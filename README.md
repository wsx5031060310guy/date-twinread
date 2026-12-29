# date-twinread

Parse one date string with the parsers Python and JavaScript code actually uses — Python's `fromisoformat`, `dateutil` and `pandas`, and JavaScript's `Date`, `dayjs`, `luxon` and `date-fns` — and list which ones read it as which moment, which time zone they assumed, and which ones rejected it.

Date strings travel between Python and JavaScript all the time: API JSON, CSV imports, form fields, database text output. The classic incidents are "a date-only string is off by one day" and "CI runs in UTC, so nobody noticed". `date-twinread` shows the disagreement before your users do.

## Examples

The outputs below are real runs with the JavaScript libraries installed (exit code 1 for each: the parsers disagree). Run `date-twinread --install-js` first if your project does not already have those libraries; otherwise the `skipped:` line and the groups will differ.

A date-only string. Python gives a naive midnight, `dayjs`, `luxon` and `date-fns` give midnight in the machine's time zone, and `Date` gives UTC midnight — which is the evening before in New York:

```
$ date-twinread 2026-03-08 --tz America/New_York
date-twinread 0.2.2  UTC times also shown in America/New_York
read by: fromisoformat (Python 3.13.18), dateutil 4.0.0, pandas 3.1.2, Date (Node 26.14.0), dayjs 1.11.23, luxon 3.7.2, date-fns 4.4.0
skipped: none

DIFF  2026-03-08  3 different readings
  A  fromisoformat, dateutil, pandas
     Sun 2026-03-08 00:00, no time zone
  B  dayjs, luxon, date-fns  -- same clock time, different time zone
     Sun 2026-03-08 00:00, machine local time
  C  Date  -- same clock time, different time zone
     Sun 2026-03-08 00:00 UTC = Sat 2026-03-07 19:00-05:00 America/New_York
  note: date only: some parsers read it as UTC midnight, others as local midnight or with no time zone

1 of 1 inputs read differently.
```

A date that does not exist. Most parsers reject it; `Date` and `dayjs` silently roll it over to March 2:

```
$ date-twinread 2026-02-30
date-twinread 0.2.2
read by: fromisoformat (Python 3.13.18), dateutil 4.0.0, pandas 3.1.2, Date (Node 26.14.0), dayjs 1.11.23, luxon 3.7.2, date-fns 4.4.0
skipped: none

DIFF  2026-02-30  3 different readings
  A  fromisoformat, dateutil, pandas, luxon, date-fns
     fromisoformat: day is out of range for month
     dateutil: day is out of range for month: 2026-02-30
     pandas: day is out of range for month: 2026-02-30
     luxon: unit out of range: you specified 30 (of type number) as a day, which is invalid
     date-fns: Invalid Date
  B  Date  -- accepts it where A rejects
     Mon 2026-03-02 00:00 UTC
  C  dayjs  -- accepts it where A rejects
     Mon 2026-03-02 00:00, machine local time
  note: date only: some parsers read it as UTC midnight, others as local midnight or with no time zone
  note: this date does not exist: some parsers roll it over into another date instead of rejecting it

1 of 1 inputs read differently.
```

An ISO 8601 ordinal date (day 67 of 2026). `luxon` and `date-fns` read March 8, `dayjs` reads June 7, the rest reject it:

```
$ date-twinread 2026-067
date-twinread 0.2.2
read by: fromisoformat (Python 3.13.18), dateutil 4.0.0, pandas 3.1.2, Date (Node 26.14.0), dayjs 1.11.23, luxon 3.7.2, date-fns 4.4.0
skipped: none

DIFF  2026-067  3 different readings
  A  fromisoformat, dateutil, pandas, Date
     fromisoformat: Invalid isoformat string: '2026-067'
     dateutil: Unknown string format: 2026-067
     pandas: Unknown datetime string format, unable to parse: 2026-067
     Date: Invalid Date
  B  luxon, date-fns  -- accepts it where A rejects
     Sun 2026-03-08 00:00, machine local time
  C  dayjs  -- accepts it where A rejects
     Sun 2026-06-07 00:00, machine local time
  note: ISO 8601 ordinal date, a year and the day of that year (2026-060 is March 1): some parsers reject it, others read the digits as a month and a day

1 of 1 inputs read differently.
```

A date that may have a year of the ROC (Minguo) calendar. Taiwan counts years from the founding of the Republic of China in 1912, so the ROC year is the Gregorian year minus 1911, and 2026 is year 115. Parsers read `115/12/25` as a day in the second century, or reject it. The note needs a version newer than 0.2.2:

```
$ date-twinread 115/12/25 114/2/29 民國115年12月25日 --libs dateutil,Date
date-twinread 0.2.2
read by: dateutil 4.0.0, Date (Node 26.14.0)
skipped: none

DIFF  115/12/25  2 different readings
  A  dateutil
     Wed 0115-12-25 00:00, no time zone
  B  Date  -- same clock time, different time zone
     Wed 0115-12-25 00:00, machine local time
  note: this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year minus 1911; if so, it is 2026-12-25 in the Gregorian calendar

DIFF  114/2/29  2 different readings
  A  dateutil
     dateutil: day is out of range for month: 114/2/29
  B  Date  -- accepts it where A rejects
     Thu 0114-03-01 00:00, machine local time
  note: this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year minus 1911; if so, the date does not exist: there is no 2025-02-29 in the Gregorian calendar

SAME  民國115年12月25日
     rejected by every parser
  note: this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year minus 1911; if so, it is 2026-12-25 in the Gregorian calendar

2 of 3 inputs read differently.
```

## Install

Python 3.11 or newer is required. The Python parsers come with the package, including `pandas` and its `numpy` dependency. The JavaScript parsers need Node.js (`node` on `PATH`), `npm` and network access for the one-time install. To reproduce the examples above from a fresh install, install the JavaScript libraries before comparing:

```
pip install date-twinread
date-twinread --install-js
date-twinread '2026-03-08'
# or, without a persistent Python install
uvx date-twinread --install-js
uvx date-twinread '2026-03-08'
```

If the current project already has `dayjs`, `luxon` and `date-fns` in `node_modules`, the `--install-js` step is optional. Without those libraries, the parsers are skipped and the output may have fewer groups.

## Usage

```
date-twinread [STRING ...] [--file PATH] [--tz NAME] [--libs LIST] [--json] [--install-js] [--version] [-h]
date-twinread --csv PATH --column NAME [--no-header] [--delimiter CHAR] [--tz NAME] [--libs LIST] [--json] [--install-js]
```

Supply one or more strings, a nonempty `--file`, or `--csv` with `--column`. `--install-js` can run by itself. A time without a date in HH:MM form, such as `10:30`, is a usage error (exit code 3). This check does not cover other time-like forms such as `10.30`. Put `--` before a string that starts with `-`, because it can be taken for an option (which strings are depends on the Python version): `date-twinread -- -000001-01-01`. Plain negative numbers such as `-86400` work without it.

| Option | Meaning |
|---|---|
| `--file PATH` | One string per line, in UTF-8; `-` reads stdin. Only a byte order mark at the start of the file and the line endings (`\n`, `\r\n` or `\r`) are removed, other whitespace is kept. Empty lines are skipped. Can be combined with positional strings (those come first). |
| `--csv PATH` | Check one column of a CSV file; `-` reads stdin. Cannot be combined with strings or `--file`. See [Check a CSV column](#check-a-csv-column). |
| `--column NAME` | The column's name in the header line, matched exactly. With `--no-header`, its number, counted from 1. |
| `--no-header` | The first line of the CSV file is data. |
| `--delimiter CHAR` | The CSV field separator: one character, or the word `tab`. The default is a comma. |
| `--tz NAME` | An IANA time zone name. Display only: readings that are a fixed moment are also shown in this zone. By default, only UTC is shown. |
| `--libs LIST` | Case-sensitive, comma-separated list of parsers to run: `fromisoformat,dateutil,pandas,Date,dayjs,luxon,date-fns`. `Date` has a capital D; spaces after commas are accepted. The default is all seven. |
| `--json` | Print a JSON report instead of text. `summary.exit_code` records the command's exit code. |
| `--install-js` | Install the Node libraries into the cache folder (see below). |
| `--version` | Print the package version and exit. |
| `-h`, `--help` | Show the command help and exit. |

### Check a list of dates

Put one date string on each line of a UTF-8 file. For example, `dates.txt` can contain:

```
2026-03-08T10:00:00Z
03/08/2026
Sun, 08 Mar 2026 10:00:00 GMT
not a date
```

Run the same batch as a text report or JSON. With these two parsers, the ISO date and invalid text agree, while the slash date and RFC 2822 date differ, so both commands exit 1. The JSON `inputs` array keeps file order and `summary` records `inputs: 4`, `differ: 2` and `exit_code: 1`.

```
date-twinread --file dates.txt --libs fromisoformat,dateutil
date-twinread --file dates.txt --libs fromisoformat,dateutil --json
```

To read the same lines from a pipe, use `cat dates.txt | date-twinread --file - --libs fromisoformat,dateutil --json`. Positional strings may be added before `--file`; they appear before the file's lines in either report.

### Check a CSV column

`--csv` needs a version newer than 0.2.2. (`--file` treats every line as one date string, so it does not read a CSV file's columns.) For this `orders.csv`:

```
id,created_at
1,2026-03-08T10:00:00Z
2,03/08/2026
3,25/08/2026
4,08/25/2026
5,
6,04/08/2026
```

a real run gives (exit code 1):

```
$ date-twinread --csv orders.csv --column created_at --libs dateutil,Date
date-twinread 0.2.2
read by: dateutil 4.0.0, Date (Node 26.14.0)
skipped: none

column 'created_at': 6 rows, 5 distinct values, 1 blank

day/month order: WARNING, both orders are used, so no single format reads every row correctly
  only day first works: 1 row, first 25/08/2026 (line 4)
  only month first works: 1 row, first 08/25/2026 (line 5)
  either order works: 2 rows, first 03/08/2026 (line 3); ask the data source which order these use
  written another way, not counted here: 1 row

DIFF  99/99/9999  4 of 4 rows read differently
  DIFF  2 rows (lines 3, 7), for example 03/08/2026
    A  dateutil
       Sun 2026-03-08 00:00, no time zone
    B  Date  -- same clock time, different time zone
       Sun 2026-03-08 00:00, machine local time
    note: slash dates are ambiguous: month/day in the US, day/month in most other places
  DIFF  1 row (line 4), for example 25/08/2026
    A  dateutil
       Tue 2026-08-25 00:00, no time zone
    B  Date  -- rejects it
       Date: Invalid Date
    note: the first number is over 12, so only day/month works: some parsers read it that way, others expect month/day and reject it
  DIFF  1 row (line 5), for example 08/25/2026
    A  dateutil
       Tue 2026-08-25 00:00, no time zone
    B  Date  -- same clock time, different time zone
       Tue 2026-08-25 00:00, machine local time
  hint: this column may mix day/month and month/day: the first number is over 12 in 25/08/2026 (line 4), the second in 08/25/2026 (line 5)

SAME  9999-99-99A99:99:99A  0 of 1 row read differently
  SAME  1 row (line 2), for example 2026-03-08T10:00:00Z
       Sun 2026-03-08 10:00 UTC

4 of 6 rows read differently.
```

- Each distinct value is compared once, and the results are summed up by spelling: every digit is shown as `9` and every English letter as `A`. Values of one spelling can be read differently, so each way the parsers split gets its own entry, with its row count, an example and its first 5 line numbers.
- Line numbers are lines of the file, header included. A record that spans several lines is reported on its first one.
- The hint appears when one spelling has both a value whose first number can only be the day and a value whose second number can only be the day. It does not say which order is right. It looks at one spelling at a time; the `day/month order` section looks at the whole column (see below).
- Blank values, and rows too short to have the column, are counted but not compared. Empty lines are not rows.
- Only the first 2,000 distinct values are compared. The report says how many were skipped, and the exit code is then 1 or 2, never 0.
- The file must be UTF-8. An unknown or repeated column name, a column with no values, a time without a date, or broken quoting is an error (exit code 3).

#### Day/month order of the whole column

This needs a version newer than 0.2.2. Parsers can agree on every row and still read a column wrongly, because each row is parsed on its own. For this `mixed.csv`:

```
id,created_at
1,25/8/2026
2,8/25/2026
3,3/8/2026
4,4/8/2026
```

a real run gives (exit code 0, because the two parsers agree):

```
$ date-twinread --csv mixed.csv --column created_at --libs dateutil,pandas
date-twinread 0.2.2
read by: dateutil 4.0.0, pandas 3.1.2
skipped: none

column 'created_at': 4 rows, 4 distinct values, 0 blank

day/month order: WARNING, both orders are used, so no single format reads every row correctly
  only day first works: 1 row, first 25/8/2026 (line 2)
  only month first works: 1 row, first 8/25/2026 (line 3)
  either order works: 2 rows, first 3/8/2026 (line 4); ask the data source which order these use

SAME  9/9/9999  0 of 2 rows read differently
  SAME  2 rows (lines 4, 5), for example 3/8/2026
       Sun 2026-03-08 00:00, no time zone

SAME  99/9/9999  0 of 1 row read differently
  SAME  1 row (line 2), for example 25/8/2026
       Tue 2026-08-25 00:00, no time zone

SAME  9/99/9999  0 of 1 row read differently
  SAME  1 row (line 3), for example 8/25/2026
       Tue 2026-08-25 00:00, no time zone

0 of 4 rows read differently.
```

The section counts every row that starts with two one- or two-digit numbers and a two- or four-digit year with the same separator (`/`, `-` or `.`), with or without leading zeros and with or without a time after it. Other values, such as ISO 8601 dates, are not counted, and a column with none of these dates has no section.

- **Both orders are used**: some rows only work as day/month and others only as month/day. No format is right for all of them; ask the data source about the rows where either order works.
- **Probably day first**, or **month first**: only one kind of evidence was found. The section gives the `strptime` format, such as `%d/%m/%Y`, and says how many rows follow that order only by inference. If the rows use more than one separator, year length or time layout, it lists the formats instead of choosing one.
- **Cannot be told**: no row settles the order.
- Dates such as `8/8/2026` are the same in either order, and `25/25/2026` or `31/4/2026` are not dates in either order. Both are counted apart.

It is only a report: it does not change the file, the comparison or the exit code. Three two-digit numbers are taken to end with the year, so a column of `YY-MM-DD` dates is misjudged. A single date that could be either, in a column otherwise written another way, is left out of the text and appears only in the JSON.

#### ROC (Minguo) calendar years

This needs a version newer than 0.2.2. Data from Taiwan often has ROC years: the Gregorian year minus 1911, so `115/12/25` is 2026-12-25. For this `contracts.csv`:

```
id,signed_on
1,115/12/25
2,115/1/5
3,114/2/29
4,2026-12-25
```

a real run gives (exit code 0, because the two parsers agree):

```
$ date-twinread --csv contracts.csv --column signed_on --libs dateutil,pandas
date-twinread 0.2.2
read by: dateutil 4.0.0, pandas 3.1.2
skipped: none

column 'signed_on': 4 rows, 4 distinct values, 0 blank

possible ROC years: most values look like one (3 of 4 rows, lines 2, 3, 4)
  this may be a date in the ROC (Minguo) calendar used in Taiwan, whose year is the Gregorian year minus 1911
  115/12/25 (line 2) would be 2026-12-25
  115/1/5 (line 3) would be 2026-01-05
  114/2/29 (line 4) would be 2025-02-29, which does not exist
  not a real date after conversion: 1 row (line 4), for example 114/2/29: there is no 2025-02-29
  WARNING, the column also has four-digit years: 1 row (line 5), for example 2026-12-25; do not add 1911 to these
  Python code to convert them; it raises ValueError for anything else:

# First confirm with the data source that this column really holds ROC years.
import re
from datetime import date
# \u6c11\u570b before the year means "ROC"; \u5e74, \u6708 and \u65e5 mean year, month and day
ROC_NUMERIC = re.compile(
    r"\s*(?P<roc>(?:\u4e2d\u83ef)?\u6c11\u570b\s*)?(?P<y>0?\d{1,3})(?P<sep>[-/.])(?P<m>\d{1,2})(?P=sep)(?P<d>\d{1,2})\s*",
    re.ASCII)
ROC_WRITTEN = re.compile(
    r"\s*(?P<roc>(?:\u4e2d\u83ef)?\u6c11\u570b)\s*(?P<y>0?\d{1,3})\s*\u5e74"
    r"\s*(?P<m>\d{1,2})\s*\u6708\s*(?P<d>\d{1,2})\s*\u65e5\s*", re.ASCII)
def roc_to_date(text):
    match = ROC_NUMERIC.fullmatch(text) or ROC_WRITTEN.fullmatch(text)
    if match:
        roc, year, month, day = match.group("roc", "y", "m", "d")
        # without \u6c11\u570b: only years 100 to 199, and month and day both zero-padded or neither
        padded = {len(n) == 2 for n in (month, day) if int(n) < 10}
        if int(year) > 0 and (roc or (100 <= int(year) <= 199 and len(padded) < 2)):
            return date(int(year) + 1911, int(month), int(day))  # raises ValueError if the date does not exist
    raise ValueError(f"not an ROC date: {text!r}")

SAME  999/99/99  0 of 1 row read differently
  SAME  1 row (line 2), for example 115/12/25
       Wed 0115-12-25 00:00, no time zone

SAME  999/9/9  0 of 1 row read differently
  SAME  1 row (line 3), for example 115/1/5
       Sat 0115-01-05 00:00, no time zone

SAME  999/9/99  0 of 1 row read differently
  SAME  1 row (line 4), for example 114/2/29
       rejected by every parser

SAME  9999-99-99  0 of 1 row read differently
  SAME  1 row (line 5), for example 2026-12-25
       Fri 2026-12-25 00:00, no time zone

0 of 4 rows read differently.
```

The section appears once for the whole column, if at least one value looks like an ROC date, and replaces the note on each spelling. It is a guess, so ask the data source before converting anything.

- **What counts**: a year from 100 to 199, then month and day, with the same separator (`/`, `-` or `.`) and with both month and day zero-padded or neither (`115/01/05`, `115/1/5`). The year can also have a leading zero (`0115/12/25`), as some systems write it. With `民國` ("ROC") in front, as in `民國115年12月25日`, any year up to 999 counts.
- **What does not**: a two-digit year (`99/12/25` is 2010-12-25 in the ROC calendar, but looks like any other short date), and a date followed by a time (`115/12/25 10:30`). In a column these are counted as *written another way*.
- **False alarms**: anything else with three such numbers, such as the version number `120.1.5`, a part number, or a real date in the years 100 to 199.
- **Rows with four-digit years** in the same column are listed apart: adding 1911 to them would be wrong.
- **The Python code** uses only the standard library. It is printed if more than half of the values look like ROC dates. It raises `ValueError` for a date that does not exist, such as `114/2/29`, instead of rolling it over, and for every value that is not counted above, such as `2026-12-25`, `115/01/5` or `115年12月25日` without `民國`.

The exit code does not change.

#### Other input and JSON

Without a header line, give the column's number; `tab` is the separator of a TSV file. `-` reads from a pipe:

```
date-twinread --csv orders.tsv --no-header --column 2 --delimiter tab --libs dateutil,Date
cat orders.csv | date-twinread --csv - --column created_at --libs dateutil,Date
```

With `--json`, `inputs` holds the distinct values that were compared, `summary` counts those values, and an extra `csv` block counts rows: `column` (`null` with `--no-header`), `column_number`, `rows`, `distinct_values`, `blank_rows`, `short_rows`, `skipped_values`, `skipped_rows`, `differ_rows`, `column_order` and `groups` (one per spelling). `column_order` is `null` if no row was counted; otherwise it has `status` (`mixed`, `day_first`, `month_first`, `undecided` or `no_effect`), the rows, first example and line of each class, and `format` (`null` if there is no single one). `roc_year` is present only if some value looks like an ROC date: `status` (`all`, `most`, or `some` for half of the rows or fewer), `rows`, `lines`, `examples` with the converted dates, the rows that are `nonexistent`, have a `four_digit_year` or are `other`, and the `python` code (`null` for `some`).

### Readings

Each parser's result for each string is one of:

- **fixed** — a definite moment, independent of the machine's time zone. Shown in UTC.
- **machine local time** — the parser used the machine's time zone, so the moment changes from machine to machine. Shown as the clock time.
- **no time zone** — a Python naive `datetime`, or a `dateutil` abbreviation resolved only through the machine's time zone. Shown as the clock time. A local abbreviation such as `EST` or `CST` is not treated as a fixed offset, because its meaning varies by machine and daylight saving rules.
- **rejected** — an exception or an invalid value; the first line of the message is shown.

An accepted moment whose UTC year falls outside Python `datetime`'s 1–9999 range remains accepted. Text output gives it as a number instead of a date, such as `accepted; UTC time is outside Python datetime range (epoch microseconds: 253402300800000000)`; for machine local time it says `time` instead of `UTC time`. JSON keeps `reading.zone` (`fixed` or `local`), sets `reading.value` to `null`, and adds `reading.display_error`. Such moments still compare by their exact time.

Parsers with the same reading are grouped. The biggest group is `A`; every other group says how it differs from `A`: `rejects it`, `accepts it where A rejects`, `same time, but only to the millisecond`, `same clock time, different time zone`, or `reads a different date or time`. When the parsers disagree, notes point out what in the string is risky (date only, no UTC offset, the ambiguous abbreviations `CST` and `IST`, an ordinal date, a date that does not exist, a weekday that does not match the date, `24:00`, second 60, more than 3 fractional digits, a fraction rounded up into the next second, slash dates, two-digit years, years before 100, year 0, years with more than four digits, a lowercase `t` or `z`, Unix timestamps passed as strings, ISO 8601 basic format such as `20260401T120000Z`). The note about a possible ROC calendar year (`115/12/25`) is also shown when the parsers agree or all reject the string.

The header lists the version of every parser that ran, because a new release can change how a string is read.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | At least 2 parsers ran and every string was read the same way (rejected by all counts as the same). Also when `--install-js` without strings succeeded, and for `--help` and `--version` |
| 1 | At least 2 parsers ran and at least one string was read differently |
| 2 | No conclusion: fewer than 2 parsers available, or `--csv` found no difference but skipped some values |
| 3 | Usage error: no strings, time without a date, unreadable `--file`, unknown time zone, unknown name in `--libs`, empty `--libs`, unknown option, options that do not go together (such as `--csv` with strings, or `--column` without `--csv`), a `--csv` column that cannot be read, or `--install-js` failed |

Exit code 0 only means the parsers that actually ran agreed. Check the `skipped:` line before relying on it in CI: without Node.js, the four JavaScript parsers are skipped, so `2026-03-08` can report `SAME` with only the three Python parsers.

In JSON reports, `summary.exit_code` contains that same exit code (0, 1 or 2), alongside `summary.inputs` and `summary.differ`. With fewer than 2 parsers, `inputs` is empty, while `summary.inputs` still counts the strings. Usage and installation errors (code 3) write to stderr and do not produce a JSON report.

## `--install-js`

Installs `dayjs@1.11.23`, `luxon@3.7.2` and `date-fns@4.4.0` into `$XDG_CACHE_HOME/date-twinread/node` (or `~/.cache/date-twinread/node` when `XDG_CACHE_HOME` is not set) with:

```
npm install --prefix <cache folder> --ignore-scripts --no-audit --no-fund dayjs@1.11.23 luxon@3.7.2 date-fns@4.4.0
```

The command and npm's output go to stderr, so stdout stays a clean report (`--json` output can be piped). With no strings it exits 0 on success; with strings it goes on to compare them. If `npm` is missing, times out (120 seconds) or fails, the exit code is 3.

On Windows, when `XDG_CACHE_HOME` is unset, `~` means the user's home directory (normally the user profile), so the same `.cache/date-twinread/node` suffix applies.

Libraries are looked up in the current folder first, then in the cache folder: the version installed in your project is the one your code actually runs.

## How the JavaScript readings are decided

A JavaScript `Date` is always a moment; it does not say whether the parser used the machine's time zone to get there. So `date-twinread` runs Node twice, once with `TZ=UTC` and once with `TZ=Asia/Kathmandu` (UTC+05:45, no daylight saving time, so it never lines up with a whole-hour offset by accident):

- both runs give the same moment: **fixed**;
- the moments differ: **machine local time**, shown as the clock time from the `TZ=UTC` run;
- either run gives an invalid date: **rejected**.

`Date` is `new Date(s)`, `dayjs` is `dayjs(s)` without plugins, `luxon` is `DateTime.fromISO(s)`, and `date-fns` is `parseISO(s)`. Each Node run has a 30-second time limit.

## Not supported, and why

- **Temporal, moment, Java, Go, database date parsing** — not compared in this version. Temporal availability depends on the Node version.
- **Format strings** (`strptime`, `dayjs(s, format)`) — only each parser's default reading is compared, because that is what code that "just parses the date" gets.
- **A time without a date in HH:MM form**, such as `10:30` — rejected with exit code 3. Some parsers fill the missing date from today, which would make the result change each day. Other forms such as `10.30` are not caught by this check.
- An MCP server, or rewriting strings automatically.

## Versions matter

Results depend on the parser versions and on the Python and Node versions. The header of every report (and `libraries` in the JSON) records the versions that produced it. The tests pin `python-dateutil` 4.0.0, `pandas` 3.1.2, `dayjs` 1.11.23, `luxon` 3.7.2 and `date-fns` 4.4.0.

The wording of parser errors is also version dependent. For example, Python 3.14 gives a more detailed day-range error for `2026-02-30` than the Python 3.13 output shown above; compare the reading and exit code rather than matching error text across versions.

## Agent skill

`skills/date-twinread/SKILL.md` tells coding agents when to run this tool and how to act on the result.

## Development

Install the Python development dependencies from the `dev` dependency group in `pyproject.toml` with pip 25.1 or newer:

```
pip install -e . --group dev
```

To run the JavaScript parser tests, install their pinned dependencies with Node.js and npm:

```
npm ci --prefix tests --ignore-scripts
```

Run the full test suite with:

```
python -m pytest -q
```

## License

MIT
