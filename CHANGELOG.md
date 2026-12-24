# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- New note `unix_timestamp` for strings of 10 or 13 digits: no parser reads them as a timestamp (`dayjs` reads `1772964000` as a date in 1780). The note shows the moment the digits stand for.
- New note `two_digit_year` when parsers pick different centuries (`Mar 8 69`: 2069 in `dateutil`, 1969 in `Date`) and for `-` or `.` dates such as `26-03-08`.

### Fixed

- Show the "more than 3 fractional digits" note for times without colons (`20260308T100000.123456Z`).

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
