# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed

- Show the "this date does not exist" note for every numeric layout that parsers roll over (`20230229`, `2023/02/29`, `2023.02.29`, `2023-2-29`, `02/29/2023`), not only `YYYY-MM-DD`.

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
