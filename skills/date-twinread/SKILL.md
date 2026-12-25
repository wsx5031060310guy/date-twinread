---
name: date-twinread
description: Check how a date string is read by Python (fromisoformat, dateutil, pandas) and JavaScript (Date, dayjs, luxon, date-fns) before passing it between them. Use when dates cross a Python/JS boundary (API JSON, CSV imports, forms, database text output), for date-only strings, times without a UTC offset, user-typed dates, microsecond timestamps going to JS, or "works on my machine, off by one day for users" bugs.
---

# date-twinread

`date-twinread` parses the same string with seven real parsers and groups them by how they read it: which moment, which time zone they assumed, and who rejected it.

## When to use

- A date string travels between Python and JavaScript: API JSON, CSV imports, form fields, database text output.
- The string is date only (`2026-03-08`).
- The string has a time but no UTC offset (`2026-03-08T10:00`).
- The date comes from user input (slash dates, month names, odd formats).
- A timestamp with microseconds (`.123456`) is going to be read by JavaScript.
- A bug report says "it is right on my machine, but users see the day before / after".

## How to run

```
uvx date-twinread '<string>' --tz <the user's time zone>
```

- `--tz` takes an IANA name such as `Asia/Taipei` or `America/New_York`; it only adds a second display of fixed moments in that zone. Use the user's zone, not the machine's.
- The JavaScript parsers need Node.js and the `dayjs`, `luxon` and `date-fns` libraries. Run `uvx date-twinread --install-js` once first, or run the command from a project folder that already has those libraries installed (the project's own versions are preferred).
- Many strings: one per line in a file, `uvx date-twinread --file dates.txt` (or `--file -` for stdin).
- A date column of a CSV file: `uvx date-twinread --csv orders.csv --column created_at` (`-` for stdin; `--no-header --column 2` without a header line; `--delimiter tab` for TSV). Needs a version newer than 0.2.2. Do not pass a CSV file to `--file`: each whole line would be read as one date, every parser would reject it, and the exit code would be 0.
- Add `--json` for machine-readable output; `--libs Date,fromisoformat` to limit the parsers.

## Reading the result

The text header lists the parser versions that ran and any that were skipped (with the reason). In JSON, check `libraries[].status` and `libraries[].reason`; there is no top-level `skipped` field. If a JS parser is skipped, its readings are missing from the comparison: install it before drawing conclusions.

Each string is `SAME` (every parser agrees, including "rejected by every parser") or `DIFF` with groups `A`, `B`, `C`… In JSON these are `inputs[].status` (`same` or `differ`) and `inputs[].groups`; group `A` is the largest. Each reading is one of:

- `<time> UTC` — a fixed moment, the same on every machine.
- `<time>, machine local time` — depends on the time zone of the machine that runs the code. This is the "off by one day" source.
- `<time>, no time zone` — a Python naive datetime; whatever code uses it next decides the zone.
- `name: message` lines — the parser rejected the string.

Each non-A group says how it differs from A: `rejects it`, `accepts it where A rejects`, `same time, but only to the millisecond`, `same clock time, different time zone`, `reads a different date or time`. `note:` lines name the risky part of the string.

With `--csv`, values are summed up by spelling (digits as `9`, letters as `A`). Each entry under a spelling is one way the parsers split, with its row count, first 5 file line numbers and an example. In JSON, rows are counted in the `csv` block (`csv.differ_rows`, `csv.groups[].outcomes[]`), while `inputs` and `summary` count distinct values. `hint: this column may mix day/month and month/day` is not a verdict: ask where the data came from before choosing an order.

`day/month order:` (JSON: `csv.column_order`, also newer than 0.2.2) sums up the whole column, across spellings. Read it even when the exit code is 0: the parsers can agree on every row of a column that mixes both orders.

- `WARNING, both orders are used` (`mixed`): do not parse the column with one format. Ask the data source about the rows where either order works.
- `probably day first` / `month first` (`day_first`, `month_first`): parse with the given `strptime` format instead of a guessing parser. The `inferred` rows are not proven. With two-digit years, check that the values are not `YY-MM-DD`.
- `cannot be told` (`undecided`): ask; do not pick an order. `makes no difference` (`no_effect`): no row depends on it.

A `roc_year` note, or `possible ROC years:` with `--csv` (JSON: `csv.roc_year`, also newer than 0.2.2), means that a year such as 115 may be in Taiwan's ROC calendar (Gregorian year minus 1911, so 115 is 2026): confirm with the data source before converting, and never add 1911 to the rows with four-digit years.

Check the skipped count: only the first 2,000 distinct values are compared.

Exit codes: `0` all strings read the same; `1` at least one string read differently; `2` fewer than 2 parsers available (install Node / the libraries), or `--csv` found no difference but skipped some values; `3` usage error, a CSV column that cannot be read, or `--install-js` failed.

## How to fix what it finds

- Send moments with an explicit offset (`Z` or `+08:00`), never a bare local time.
- Treat date-only values as dates: keep them as `YYYY-MM-DD` strings or date types on both sides, and never pass them through `new Date()`.
- Reject dates that do not exist (`2026-02-30`) on both sides; do not let a parser roll them over.
- Do not rely on the machine's time zone; tests that run only in UTC hide these bugs.
- Send at most 3 fractional second digits to JavaScript, which keeps milliseconds only.
