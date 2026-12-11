# date-twinread

Parse one date string with the parsers Python and JavaScript code actually uses — Python's `fromisoformat`, `dateutil` and `pandas`, and JavaScript's `Date`, `dayjs`, `luxon` and `date-fns` — and list which ones read it as which moment, which time zone they assumed, and which ones rejected it.

Date strings travel between Python and JavaScript all the time: API JSON, CSV imports, form fields, database text output. The classic incidents are "a date-only string is off by one day" and "CI runs in UTC, so nobody noticed". `date-twinread` shows the disagreement before your users do.

## Examples

The outputs below are real runs (exit code 1 for each: the parsers disagree).

A date-only string. Python gives a naive midnight, `dayjs`, `luxon` and `date-fns` give midnight in the machine's time zone, and `Date` gives UTC midnight — which is the evening before in New York:

```
$ date-twinread 2026-03-08 --tz America/New_York
date-twinread 0.1.0  UTC times also shown in America/New_York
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
date-twinread 0.1.0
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
date-twinread 0.1.0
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

1 of 1 inputs read differently.
```

## Install

```
uvx date-twinread '2026-03-08'
# or
pip install date-twinread
```

The Python parsers come with the package. The JavaScript parsers need Node.js (`node` on `PATH`) and the libraries `dayjs`, `luxon` and `date-fns`. Either run `date-twinread` from a project folder that already has them in `node_modules`, or install them once into a cache folder with `date-twinread --install-js`.

## Usage

```
date-twinread STRING [STRING ...] [--file PATH] [--tz NAME] [--libs LIST] [--json] [--install-js]
```

| Option | Meaning |
|---|---|
| `--file PATH` | One string per line; `-` reads stdin. Only the line ending (`\n` or `\r\n`) is removed, other whitespace is kept. Empty lines are skipped. Can be combined with positional strings (those come first). |
| `--tz NAME` | An IANA time zone name. Display only: readings that are a fixed moment are also shown in this zone. |
| `--libs LIST` | Comma-separated list of parsers to run: `fromisoformat,dateutil,pandas,Date,dayjs,luxon,date-fns`. |
| `--json` | Print a JSON report instead of text. |
| `--install-js` | Install the Node libraries into the cache folder (see below). |

### Readings

Each parser's result for each string is one of:

- **fixed** — a definite moment, independent of the machine's time zone. Shown in UTC.
- **machine local time** — the parser used the machine's time zone, so the moment changes from machine to machine. Shown as the clock time.
- **no time zone** — a Python naive `datetime`. Shown as the clock time.
- **rejected** — an exception or an invalid value; the first line of the message is shown.

Parsers with the same reading are grouped. The biggest group is `A`; every other group says how it differs from `A`: `rejects it`, `accepts it where A rejects`, `same time, but only to the millisecond`, `same clock time, different time zone`, or `reads a different date or time`. When the parsers disagree, notes point out what in the string is risky (date only, no UTC offset, a date that does not exist, `24:00`, more than 3 fractional digits, slash dates).

The header lists the version of every parser that ran, because a new release can change how a string is read.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | At least 2 parsers ran and every string was read the same way (rejected by all counts as the same) |
| 1 | At least 2 parsers ran and at least one string was read differently |
| 2 | Fewer than 2 parsers available, nothing to compare |
| 3 | Usage error: no strings, unreadable `--file`, unknown time zone, unknown name in `--libs`, or `--install-js` failed |

## `--install-js`

Installs `dayjs@1.11.23`, `luxon@3.7.2` and `date-fns@4.4.0` into `$XDG_CACHE_HOME/date-twinread/node` (or `~/.cache/date-twinread/node` when `XDG_CACHE_HOME` is not set) with:

```
npm install --prefix <cache folder> --ignore-scripts --no-audit --no-fund dayjs@1.11.23 luxon@3.7.2 date-fns@4.4.0
```

The command and npm's output go to stderr, so stdout stays a clean report (`--json` output can be piped). With no strings it exits 0 on success; with strings it goes on to compare them. If `npm` is missing, times out (120 seconds) or fails, the exit code is 3.

Libraries are looked up in the current folder first, then in the cache folder: the version installed in your project is the one your code actually runs.

## How the JavaScript readings are decided

A JavaScript `Date` is always a moment; it does not say whether the parser used the machine's time zone to get there. So `date-twinread` runs Node twice, once with `TZ=UTC` and once with `TZ=Asia/Kathmandu` (UTC+05:45, no daylight saving time, so it never lines up with a whole-hour offset by accident):

- both runs give the same moment: **fixed**;
- the moments differ: **machine local time**, shown as the clock time from the `TZ=UTC` run;
- either run gives an invalid date: **rejected**.

`Date` is `new Date(s)`, `dayjs` is `dayjs(s)` without plugins, `luxon` is `DateTime.fromISO(s)`, and `date-fns` is `parseISO(s)`. Each Node run has a 30-second time limit.

## Not supported, and why

- **Temporal, moment, Java, Go, database date parsing** — not in this version. Temporal is not in Node 24 yet.
- **Format strings** (`strptime`, `dayjs(s, format)`) — only each parser's default reading is compared, because that is what code that "just parses the date" gets.
- **Incomplete strings such as a time without a date** — `dateutil` fills the missing fields from today's date, so the result changes every day and cannot be reproduced.
- An MCP server, or rewriting strings automatically.

## Versions matter

Results depend on the parser versions and on the Python and Node versions. The header of every report (and `libraries` in the JSON) records the versions that produced it. The tests pin `python-dateutil` 4.0.0, `pandas` 3.1.2, `dayjs` 1.11.23, `luxon` 3.7.2 and `date-fns` 4.4.0.

## Agent skill

`skills/date-twinread/SKILL.md` tells coding agents when to run this tool and how to act on the result.

## License

MIT
