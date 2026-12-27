# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `--csv PATH --column NAME` checks one column of a CSV file, with `--no-header` (then `--column` is a number) and `--delimiter`. Each distinct value is compared once; the report sums up rows by spelling (`99/99/9999`), gives the line numbers of the rows that are read differently, and hints when a column may mix day/month and month/day. At most 2,000 distinct values are compared; if some are skipped and no difference was found, the exit code is 2. `--json` adds a `csv` block. Needs a version newer than 0.2.2.
- `--csv` reports the day/month order of the whole column, with or without leading zeros and across separators: a warning if some rows only work as day/month and others only as month/day (`25/8/2026` and `8/25/2026`), the likely order and its `strptime` format if the evidence points one way, or that the order cannot be told. It gives row counts, first examples and line numbers. `--json` adds `csv.column_order`. The exit code does not change.
- New note `unix_timestamp` for strings of 10 or 13 digits: no parser reads them as a timestamp (`dayjs` reads `1772964000` as a date in 1780). The note shows the moment the digits stand for.
- The `unix_timestamp` note also covers negative timestamps (before 1970) of up to 9 digits: `Date` and `dayjs` read `-86400` as the year 86400. It shows the moment in both seconds and milliseconds, because the number of digits does not tell them apart.
- New note `early_year` when a parser moves a year from 0000 to 0099 into the 1900s or 2000s: `dayjs` reads `0001-01-01` as 1901-01-01.
- New note `two_digit_year` when parsers pick different centuries (`Mar 8 69`: 2069 in `dateutil`, 1969 in `Date`) and for `-` or `.` dates such as `26-03-08`.
- New note `leap_second` for second 60: `dayjs` reads `2016-12-31T23:59:60` as the next midnight and `Date` reads `Sat, 31 Dec 2016 23:59:60 GMT` as 23:59:00, while the others reject them.
- New note `basic_format` for ISO 8601 basic format date-times such as `20260401T120000Z`, which `Date` and `dayjs` reject while the others read them.
- New note `rounded_up` when a parser rounds the fraction up: `date-fns` reads `2026-04-01T23:59:59.9999999Z` as the next midnight, while the others stay on April 1.
- New note `weekday_mismatch` for RFC 2822 dates with the wrong weekday (`Mon, 01 Apr 2026 12:00:00 GMT`, a Wednesday): every parser that accepts them ignores the weekday.
- New note `year_zero` when the Python parsers reject year 0 and others read it: `0000-01-01T00:00:00Z` is 1 BC in JavaScript.
- New note `expanded_year` for years with more than four digits (`+010000-01-01T00:00:00Z`, `10000-01-01`), which the Python parsers reject.
- New note `lowercase_tz` for a lowercase `t` or `z`: `fromisoformat` and `date-fns` reject `2026-03-08T10:00:00z`, and `pandas` drops the `z` and returns a time with no time zone.
- New note `ordinal_date` for ISO 8601 ordinal dates: `luxon` and `date-fns` read `2026-060` as March 1, `dayjs` as May 31, and the others reject it.
- New note `ambiguous_zone` for `CST` and `IST` after a time, with the offsets each can stand for: `Date` and `dayjs` read `CST` as UTC-6, `dateutil` drops it, or takes the machine's time zone if that is called `CST`. It replaces `no_offset` for these strings, whose text did not fit.
- New note `roc_year` for dates that may have a year of the ROC (Minguo) calendar used in Taiwan, the Gregorian year minus 1911: `115/12/25` (or `0115/12/25`) may be 2026-12-25, but `dateutil`, `pandas`, `Date` and `dayjs` read the year 115. It gives the converted date, or says that there is none (`114/2/29`), and also covers `民國115年12月25日`, which every parser rejects. Exit codes do not change.
- `--csv` reports possible ROC years once for the whole column, with row counts, line numbers, a warning about rows with four-digit years, and Python code to convert the column. `--json` adds `csv.roc_year` when there are any.

### Fixed

- Show the "this date does not exist" note for ordinal dates (`2026-366`, which `dayjs` reads as 2028-12-06) and RFC 2822 dates (`Mon, 31 Apr 2026 12:00:00 GMT`, which `Date` and `dayjs` roll over to May 1).
- Show the `weekday_mismatch` note with full names or without the comma too (`Monday, 01 April 2026`), and do not take the hour in `Mon, 01 Apr 10:00` for a year.
- Show the "no UTC offset", 24:00, second 60, fractional digit, `early_year` and `expanded_year` notes for ordinal dates too (`2026060T10`).
- Show the date-only, "no UTC offset", "this date does not exist", 24:00, second 60 and fractional digit notes for ISO 8601 week dates too (`2026-W01-1`, `2026W011T100000`, and `2025-W53-1`, which `date-fns` rolls over into 2026).
- Show the "more than 3 fractional digits" note for times without colons (`20260308T100000.123456Z`).
- Show the "24:00 is the end of the day" note in every layout parsers read as the next midnight (`2026-03-08T24`, `20260308T240000Z`, `2026-03-08t24:00:00Z`, `24:00 2026-03-08`), not only after `T24:` or ` 24:`.
- Show the "this date does not exist" note for `-` and `.` dates with a two-digit year (`99-02-30`, which `Date` and `dayjs` roll over to March 2, 1999).
- Show the date-only, "no UTC offset" and "this date does not exist" notes for dates with an expanded year too (`+010000-02-30`, which `Date` and `dayjs` roll over to March 1).
- Show the `early_year` note when second 60 or 24:00 also moves the date into the next year (`0099-12-31T23:59:60`, which `dayjs` reads as 2000-01-01).
- Show the second 60 note for a date and time of 14 digits (`20161231235960`, which `dayjs` reads as the next midnight).
- Correct the README on default options, exit codes 0 and 3, moments outside Python's `datetime` range and the keys of the JSON report. A new test compares the documentation with the real command.

## [0.2.2] - 2026-12-23

### Fixed

- Show the "this date does not exist" note for every numeric layout that parsers roll over (`20230229`, `2023/02/29`, `2023.02.29`, `2023-2-29`, `02/29/2023`), not only `YYYY-MM-DD`.
- Stop calling slash dates ambiguous when only one reading is possible (`02/13/2026`, `02/02/2026`). Dates that only work as day/month (`13/02/2026`) get the new note code `day_first_date` instead of `slash_date`.
- Show the "no UTC offset" note for ISO 8601 times without a colon (`20260308T000000`, `2026-03-08T00`) and for a time followed by a date (`00:00 2026-03-08`), whose `-08` was taken for an offset.
- Stop showing the "no UTC offset" note when text follows the offset (`23:30:00 GMT-0500 (Eastern Standard Time)`) or the offset is written `-5:00` or `-05:00:00`.

## [0.2.1] - 2026-12-12

### Fixed

- Require pandas 2.2.2 or newer so supported Python installations do not pick an incompatible pandas 2.0.0 build.
- Match test expectations to Python 3.14's `fromisoformat` handling of `24:00` and its more detailed date errors.
- Include the test fixtures and JavaScript dependency lockfile in the source distribution so its test suite runs after extraction.

### Changed

- Document development setup and the current scope of time-only input rejection.

## [0.2.0]

Changes since 0.1.0:

- Add `summary.exit_code` to JSON reports so scripts can read the CLI result directly.
- Preserve valid instants beyond Python's datetime display range instead of reporting them as rejected.
- Treat ambiguous local time zone abbreviations as zone-free readings; explicit numeric offsets remain fixed.
- Reject time-only inputs with exit code 3 because their results depend on the current date.
- Read files with CR-only line endings as separate inputs, and preserve Unicode error text safely.
- Clarify JavaScript installation, parser availability, and exit code behavior in the README.
