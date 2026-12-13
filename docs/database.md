# History database

All measurements, observations and conclusions live in one SQLite file:
`data/audi_service.sqlite`. Override it with `--db PATH` or `AUDI_SERVICE_DB`. The `data/` folder is in `.gitignore`.

**Why SQLite:** it's one file built into Python, with no server, so it can be queried with `sqlite3` or any viewer. The data is relational: sessions contain modules, readings and fault codes, and the questions we ask are joins over time. Raw blobs (adapter traffic, identity bytes) are kept as text next to the parsed columns, so nothing is lost.

## What gets recorded

Every command that talks to the car opens a **session** automatically. Use `--no-record` to skip it.

| Table | One row per | Notes |
|---|---|---|
| `session` | CLI run at the car | Start/end time, command line, battery voltage at start and end, conditions (JSON), result/error, source (`live` / `backfill` / `import`) |
| `vehicle` | car | Full VIN (**private**), model, type code, model year, market |
| `adapter` | adapter | Serial (**private**), device, chip firmware |
| `module` | control module | Keyed by how it's reached: `can:7E0`, `tp20:1F`, `uds:710`; plus VAG address and name |
| `module_ident` | identity read | Part number, SW version, component, **coding** and coding type over time. `wsc_field` (workshop code) is **private** |
| `reading` | measured value | Stable `key` such as `obd:01.0C`, `kwp:block:001:2` or `adapter:voltage`; numeric and/or text value, unit, raw |
| `dtc_read` / `dtc` | fault-code read / code | A read with **zero** codes is stored too, because an empty result is evidence |
| `action` | write to the car | Audit log: kind, before/after, request/response hex, result, who approved |
| `io_log` | adapter command or reply | Raw traffic for desk-side debugging (**private**, never exported) |
| `note` | observation | Drives, warning lights, parts, work done. `shareable` flag |
| `finding` | conclusion | Title, body, status (`hypothesis` / `confirmed` / `refuted` / `open`), confidence, sources, `shareable` flag |

Views for quick questions: `v_readings`, `v_dtc_history`, `v_module_ident_latest`.

## Commands

```bash
.venv/bin/audi-service --note "ignition on, engine off, 4 °C" vag-dtc 1F   # any car command + an observation
.venv/bin/audi-service note "drove 15 min > 40 km/h, warning still on" --kind drive --share
.venv/bin/audi-service finding list
.venv/bin/audi-service finding add --title "..." --body "..." --status hypothesis --confidence measured --topic tpms --source URL --share
.venv/bin/audi-service finding set --id 2 --status confirmed
.venv/bin/audi-service db sessions
.venv/bin/audi-service db show --id 3
.venv/bin/audi-service db export --out data/share-export.json [--readings]
```

## Useful queries for desk work

```bash
sqlite3 data/audi_service.sqlite "SELECT ts, value_num FROM v_readings WHERE key='adapter:voltage' ORDER BY ts"
sqlite3 data/audi_service.sqlite "SELECT ts, module, count, code, status FROM v_dtc_history ORDER BY ts"
sqlite3 data/audi_service.sqlite "SELECT locator, ts, part_number, coding FROM v_module_ident_latest"
sqlite3 data/audi_service.sqlite "SELECT ts, direction, text FROM io_log WHERE session_id = 5"
```

## Sharing with other owners

`db export` writes an anonymised JSON file:

| Included | Left out |
|---|---|
| VIN pattern: manufacturer, model, year and plant codes, serial masked (e.g. `WUAZZZ428N******`) | Full VIN |
| Model, type, year, market | Adapter serial |
| Module part numbers, SW versions, coding over time | Workshop-code fields |
| Fault-code history, actions taken | Raw identity bytes and adapter traffic |
| Notes and findings flagged `shareable` | Notes and findings not flagged `shareable` |
| Readings, only with `--readings` (VIN reading excluded) | |

Read the export once before posting it anywhere.

## Backfill

`db backfill` imported what we measured and learned on 2026-12-12/13, before the database existed: 4 sessions, 3 modules, 5 notes and 13 findings, all marked `source = 'backfill'` with approximate times. Running it again does nothing.

## Schema changes

The schema version is kept in `PRAGMA user_version` (currently 1). For a change, add a migration step in `Store._migrate`; never edit `SCHEMA` for existing databases.
