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
- Add `--json` for machine-readable output; `--libs Date,fromisoformat` to limit the parsers.

## Reading the result

The text header lists the parser versions that ran and any that were skipped (with the reason). In JSON, check `libraries[].status` and `libraries[].reason`; there is no top-level `skipped` field. If a JS parser is skipped, its readings are missing from the comparison: install it before drawing conclusions.

Each string is `SAME` (every parser agrees, including "rejected by every parser") or `DIFF` with groups `A`, `B`, `C`… In JSON these are `inputs[].status` (`same` or `differ`) and `inputs[].groups`; group `A` is the largest. Each reading is one of:

- `<time> UTC` — a fixed moment, the same on every machine.
- `<time>, machine local time` — depends on the time zone of the machine that runs the code. This is the "off by one day" source.
- `<time>, no time zone` — a Python naive datetime; whatever code uses it next decides the zone.
- `name: message` lines — the parser rejected the string.

Each non-A group says how it differs from A: `rejects it`, `accepts it where A rejects`, `same time, but only to the millisecond`, `same clock time, different time zone`, `reads a different date or time`. `note:` lines name the risky part of the string.

Exit codes: `0` all strings read the same; `1` at least one string read differently; `2` fewer than 2 parsers available (install Node / the libraries); `3` usage error or `--install-js` failed.

## How to fix what it finds

- Send moments with an explicit offset (`Z` or `+08:00`), never a bare local time.
- Treat date-only values as dates: keep them as `YYYY-MM-DD` strings or date types on both sides, and never pass them through `new Date()`.
- Reject dates that do not exist (`2026-02-30`) on both sides; do not let a parser roll them over.
- Do not rely on the machine's time zone; tests that run only in UTC hide these bugs.
- Send at most 3 fractional second digits to JavaScript, which keeps milliseconds only.
