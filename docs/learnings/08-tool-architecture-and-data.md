# 08 · The audi-service tool: architecture, data and how to work on it

`audi-service` is a stdlib-only Python package (plus `pyserial`). It drives an ELM327/STN
adapter, here an OBDLink EX, and speaks legislated OBD-II, UDS, and VW TP 2.0 + KWP2000 to a
2008 Audi R8. It records every car command in a local SQLite history. A local status page
(`audi-service ui`) shows the state and runs the same CLI as subprocesses. Car identifiers live
only in a gitignored `.env` that `audi-service init` discovers. This file is the map: modules,
commands, schema, recording model, UI server, config, privacy, tests, and the working rules.

## Key facts

- **Layout:** transport (`adapter.py`), protocols (`obd.py`, `uds.py`, `tp20.py`, `kwp.py`), the
  only writes (`coding.py`), discovery (`discover.py`), config (`config.py`), history
  (`store.py`, `backfill.py`), CLI (`cli.py`), UI (`ui/server.py` + `ui/static/`).
- **Safety by construction:** `kwp.call()` allows only `10 89`, `1A 9B`, `18 xx FF 00`, `21 xx`
  and `3E`. The only writes are `coding.recode_same` (`3B 9A`, re-sends the module's own coding)
  and `coding.clear_dtcs` (`14 FF 00`), plus OBD mode 04 `clear`. Each needs a typed
  confirmation, and every write lands in the `action` audit table.
- **History DB:** `data/audi_service.sqlite`, schema v1 (`PRAGMA user_version`), WAL mode.
  11 tables and 3 views. Every car command is one `session`. Raw adapter traffic goes to
  `io_log` (private). `db export` writes an anonymised extract.
- **UI:** `127.0.0.1:8742`, stdlib `ThreadingHTTPServer`. Read endpoints open the DB read-only.
  `POST /api/run` (JSON only) maps whitelisted actions to CLI argv and runs one job at a time.
  **Never POST /api/run in tests or reviews.** It talks to the car.
- **Config:** `.env` keys `AUDI_SERVICE_*` (port, adapter serial, VIN, DB, gateway/TPMS/engine/
  cluster ids, oil group, setup date). Real environment variables win. The history was rewritten
  on 2026-12-13 to remove identifiers.
- **Tests:** `.venv/bin/python -m pytest -q` → 91 tests, about 2 s, no hardware. A simulated
  TP 2.0 module (`FakeTP20Car`) and fake serial ports stand in for the car.

---

## 1. Package layout

```
pyproject.toml          name audi-service 0.1.0, Python >=3.10, deps: pyserial; script audi-service = audi_service.cli:main
audi_service/
  __init__.py           __version__
  __main__.py           python -m audi_service
  adapter.py            ELM/STN serial driver
  obd.py                SAE J1979 services
  uds.py                read-only UDS over ISO-TP (MQB-style cars; nothing on the R8)
  tp20.py               VW TP 2.0 transport (channel setup, params, frames, ACKs, keepalive)
  kwp.py                read-only KWP2000 services + measuring-block formulas
  coding.py             the two KWP writes: same-coding re-send, clear DTCs
  discover.py           first-run read-only discovery (adapter, power, VIN, modules, roles, oil)
  config.py             .env load/save/apply, roles()
  store.py              SQLite schema, Store, Recorder, export_shareable
  backfill.py           one-off import of 2026-12-12/13 pre-DB measurements and findings 1–13
  cli.py                argparse front end, recording, all commands
  ui/server.py          status page server + JSON API + job runner
  ui/static/            index.html, app.css, app.js, fonts/ (Roboto Condensed + Roboto Mono woff2, vendored)
tests/                  pytest suite (see §9)
docs/                   database.md, tpms-recode-plan.md, superpowers/{specs,plans}, learnings/
research_notes/, reports/   research on VAG diagnostics with STN adapters
DESIGN.md, PRODUCT.md   status-page design system and product brief
.env.example            committed, empty values
```

### What each module does

| Module | Job | Notable details |
|---|---|---|
| `adapter.py` | Open the port, probe bauds `(115200, 38400, 500000, 9600)` with `ATZ` until "ELM" appears, then `ATE0 ATL0 ATS0 ATH1 ATCAF1`. Reads `ATI`, and on STN `STI`/`STDI`/`STSN` (serial). `cmd()` sends a line and reads to the `>` prompt. `monitor()` streams (e.g. `STM`, `<frame>\|STM`) until a stop condition, then sends `X` to interrupt. `request()` strips CAN ids and raises `NoData` on `NO DATA`/`CAN ERROR`/`?`. | `find_port()` globs `/dev/cu.usbserial*` then `/dev/ttyUSB*`. `on_io` hook = recorder traffic log; it never breaks I/O. |
| `obd.py` | PIDs 04, 05, 0B, 0C, 0D, 0F, 10, 11, 2F, 42, 5C. `supported_pids`. `read_vin` (mode 09/02, multi-line reassembly). DTCs from modes 03/07/0A. `clear_dtcs` (mode 04). | The R8 reports 39 PIDs, not 0x5C oil temperature. |
| `uds.py` | Raw ISO-TP with `ATCAF0`, services `22`, `19`, `3E` only. `scan` of 0x700–0x7FF. Identity DIDs F187/F189/F191/F1A3/F18C/F190/F19E. | Finds nothing on the R8 (pre-UDS). Kept for later VAG cars. |
| `tp20.py` | `CONFIG = STFAC ATPBC001 ATSPB ATH1 ATS0 ATCAF0 ATCFC0 ATV1 ATAT1 ATR1 ATST32`. `Channel.open()`: `A8` on 0x740 to close a stale channel, `ATCRA<0x200+dest>`, setup `[dest C0 00 10 00 03 01]` on 0x200 with `ATST05`, parse `D0` (tx/rx ids), `ATCRA<rx>`, then `A0 0F 8A FF 32 FF` → expect `A1`. `request()` does length-prefixed KWP, splits into 7-byte chunks (0x2n unacked, last 0x1n), reassembles 0x0n/0x1n/0x2n/0x3n replies, sends ACK `B(n+1)`, handles `7F xx 78` response-pending and `A8` closing, and sends `A3` only when idle. | `batch=True` (STN `STCMM1`/`STBC1`) is opt-in and broke the R8 (see 09). One block max (15 frames). The module docstring still describes STBC/STCMM as "fixes"; the code comments are the current truth. |
| `kwp.py` | `_allowed()` allowlist. `call()` maps NRCs. `parse_ident()` uses the `1A 9B` layout: [0:12] part, [12:16] SW, [16] coding type (03), [17:20] coding, [20:26] WSC field, [26:] component. `ident_fallback()` for long-coding modules. `read_dtcs()`: `18 02 FF 00`, falling back to `18 00 FF 00` on subFunctionNotSupported (MED9.1). `read_group()` decodes known formulas and leaves unknown ones as `raw FF AA BB`. | Formulas: 0x01 rpm, 0x05 °C, 0x06 V, 0x07 km/h, 0x36 count, 0x41 mm. |
| `coding.py` | `build_same_coding_request(ident)` = `3B 9A` + WSC(6) + SW(4) + `03` + coding(3), every byte taken from a fresh `1A 9B`. `recode_same()`: refuses if the coding ≠ `--expect`, a dry run unless `--send`, voltage ≥ 12.0 V, typed `RECODE <coding>`, sends, waits 4 s, reads back, compares coding/part/SW, records ident + action. `clear_dtcs()`: shows codes, typed `CLEAR <id>`, `14 FF 00`, re-reads, records. | Returns `dry-run/ok/aborted/refused/unverified/mismatch` and `ok/none/aborted/refused/still-stored`. |
| `discover.py` | `run(a, emit, lo, hi, on_ident)` emits `{step, state: run\|ok\|warn\|fail, text, value?}` for the steps `adapter`, `power` (≥ 11.0 V), `vin` (warn on NoData), `modules` (TP 2.0 sweep 00–EF), `roles`, `oil`. `pick_roles()`: gateway = 1F if it answered. TPMS = component matches `reifen\|rdk\|tpms\|tyre\|tire`, else 29. Engines = 01 + any id with the same part number. Cluster = 07. Oil group = 9 if engine group 009 field 1 is in mm. | Read-only. Never guesses: unknown roles stay empty. |
| `config.py` | `load` (quotes and comments handled), `save` (rewrites only the given keys in place, `None` removes a key), `apply` (`os.environ.setdefault`), `roles()` (two-hex-digit ids, comma-separated engines, oil group 1–255). | `ENV_PATH = $AUDI_SERVICE_ENV or ./.env`, relative to the cwd. |
| `store.py` | Schema, `Store` (insert helpers, upserts for vehicle/adapter/module, note, finding, `export_shareable`), `Recorder` (per-run session). | WAL, `busy_timeout` 10 s, `foreign_keys ON`. Refuses a newer schema. |
| `backfill.py` | `db backfill`: 4 sessions, 3 modules, 5 notes, findings 1–13 from before the DB existed, all `source='backfill'`. Idempotent. | VIN/serial from env, else fake values. J502 was stored as `vag:65` (the VAG address) at that time. |
| `cli.py` | Parses args, applies `.env`, opens `Store`/`Recorder`, runs a command, finishes the session with ok/error/interrupted. | `CAR_COMMANDS` record a session; knowledge commands (`note`, `finding`, `db`) do not. |
| `ui/server.py` | See §6. | |

## 2. CLI commands

Global options: `--port` (default `AUDI_SERVICE_PORT` if that path exists, else auto-detect),
`--baud`, `--protocol` (ATSP code for OBD commands, default 0), `--db` (default
`AUDI_SERVICE_DB` or `data/audi_service.sqlite`), `--no-record`, `--note TEXT` (attaches an
observation to this run's session).

| Command | Talks to car | Writes to car | What it does |
|---|---|---|---|
| `info` | adapter only | no | Port, baud, device, chip, ELM version, serial, voltage |
| `scan` | OBD | no | Protocol search, VIN, supported PIDs |
| `dtc` | OBD | no | Stored/pending/permanent OBD DTCs |
| `clear [-y]` | OBD | **yes** (mode 04) | Asks `yes` unless `-y`; recorded as action `clear_dtc` |
| `live [pid ...] [-i s] [-n N]` | OBD | no | Polls PIDs (names like `engine_rpm`, `coolant_temp`) |
| `modules [--range 700 7FF]` | UDS | no | ISO-TP sweep + identity DIDs |
| `read-did MODULE DID` / `uds-dtc MODULE` | UDS | no | One DID / UDS DTCs |
| `vag-scan [--range 00 EF]` | TP 2.0 | no | Opens and closes a channel per logical id, `10 89` + `1A 9B`, prints ids and identities |
| `vag-info ID` | TP 2.0 | no | Identity + coding |
| `vag-dtc ID` | TP 2.0 | no | KWP fault codes with status byte |
| `vag-blocks ID G [G ...]` | TP 2.0 | no | Measuring groups. Stores `kwp:block:GGG:F` per field, or `kwp:block:GGG` with an error |
| `vag-recode-same ID --expect NNNNNNN [--send]` | TP 2.0 | **yes** with `--send` | Re-sends the module's own coding (§1). Dry run by default. |
| `vag-clear ID` | TP 2.0 | **yes** | `14 FF 00` after showing the codes and a typed confirmation |
| `raw CMD [CMD ...] [-t s]` | adapter | depends | Sends raw AT/ST/hex lines back to back. Used for the protocol-B experiments. **Can write anything; owner approval needed for non-read frames.** |
| `init [--json] [--no-car] [--range LO HI]` | yes, read-only | no (writes `.env` only) | First-run setup (§7) |
| `ui [--port 8742] [--no-open]` | no (jobs do) | via jobs | Status page |
| `note TEXT [--kind observation\|drive\|warning\|work\|parts] [--share]` | no | no | Owner observation |
| `finding list` / `finding add --title --body --status --confidence --topic --source URL... --share` / `finding set --id N --status S` | no | no | Conclusions |
| `db path\|sessions [-n]\|show [--id]\|export [--out F] [--readings]\|backfill` | no | no | History inspection and export |

The TP 2.0 ids are **logical ids in hex**, not VAG addresses. R8 values: engine 01 and 15,
cluster 07, gateway 1F, TPMS 29. The board's name map also lists 0C damping, 22/23 doors,
2C climate, 2D parking aid, 52/5B RNS-E, 53 amplifier.

## 3. History database (`data/audi_service.sqlite`)

### Tables

| Table | One row per | Key columns | Private? |
|---|---|---|---|
| `vehicle` | car | `vin` UNIQUE, make, model, type_code ('42'), model_year, market, notes | **VIN private** (exported as a masked pattern only) |
| `adapter` | adapter | `serial` UNIQUE, device, chip, elm_version, first/last_seen | **serial private** |
| `session` | CLI run | started/ended_at, vehicle_id, adapter_id, command, tool_version, voltage_start/end, conditions (JSON), result, error, source (`live`/`backfill`/`import`), notes | Not exported directly |
| `module` | module | `locator` (`can:7E0`, `tp20:1F`, `uds:710`, legacy `vag:65`), address, name, protocol, can_tx/rx, UNIQUE(vehicle_id, locator) | Shareable |
| `module_ident` | identity read | part_number, sw_version, component, coding, coding_type, **wsc_field**, raw | **wsc_field and raw private** |
| `reading` | value | source (`adapter`/`obd`/`kwp-block`/`uds-did`/`tp20`/`manual`), `key` (`obd:01.0C`, `kwp:block:009:1`, `adapter:voltage`, `adapter:stn_batching`, `tp20:scan_count`), name, value_num, value_text, unit, raw | Shareable with `--readings`, except `obd:09.02` (VIN) |
| `dtc_read` | DTC read (also with 0 codes) | source, count, raw | Shareable |
| `dtc` | code | code ('01521'), kind, status, description | Shareable |
| `action` | write to the car | kind (`coding_write`, `clear_dtc`), before/after, request_hex, response_hex, result, approved_by | Exported without the request/response hex |
| `io_log` | adapter line | session_id, ts, direction (`tx`/`rx`), text | **Private, never exported** |
| `note` | observation | kind, text, `shareable` flag | Exported only if `shareable=1` |
| `finding` | conclusion | topic, title, body, status, confidence, sources, evidence, `shareable` | Exported only if `shareable=1` |

Indexes: `reading(key, ts)`, `reading(session_id)`, `io_log(session_id)`.

Views: `v_readings` (reading + session + module locator/name), `v_dtc_history` (read + codes +
module), `v_module_ident_latest` (latest identity per module).

State on 2026-12-13: 66 sessions (62 live, 4 backfill), 1888 readings, 23 modules, 7776
io_log lines, 51 notes, 24 findings, 2 actions (one `coding_write` ok, one `clear_dtc` ok).

### `export_shareable(include_readings=False)`

Per vehicle: `vin_pattern` = VIN[0:8] + VIN[9:11] + `******` (WMI, model, year and plant codes;
serial masked), make/model/type/year/market, modules with ident history (no WSC, no raw),
fault-code history, actions (no hex), shareable notes and shareable findings, and readings when
asked (VIN reading excluded). Left out: full VIN, adapter serial, WSC fields, raw identity
bytes, io_log, private notes and findings.

**Caveat:** finding bodies are exported verbatim. Findings 17, 20, 22 and 23 are flagged
shareable but contain wheel-sensor IDs, and F22 also contains the full `3B 9A` request with
the workshop-code bytes. Unflag them or scrub them before the next `db export`. The existing
`data/share-export.json` predates them. See 09.

### Conventions

- Readings keys: `kwp:block:<GGG>:<field 1-4>` with `source='kwp-block'`. The numeric value + unit
  are stored when the formula is known; the raw triplet is always kept in `value_text`.
  Older sessions stored whole groups as `kwp:block:GGG`. The UI joins both.
- Modules: `tp20:<logical id hex>`. A TP 2.0 handshake result can be stored as `tp20:setup_reply`.
- Car conditions (ignition/engine, warm/cold, stationary/driving) go into `--note`.
- Schema changes: bump `SCHEMA_VERSION`, add a step in `Store._migrate`. Never edit `SCHEMA` for
  existing DBs. `Store` refuses a DB whose `user_version` is newer than the code.
- Multi-session use: the DB is shared by sessions in the same folder. Treat it as
  **insert-only** (no `DELETE`, no `UPDATE` of rows you did not create, no `VACUUM`, no second
  backfill). Before a day's first writes: `sqlite3 data/audi_service.sqlite ".backup data/backups/<date>.sqlite"`
  and `PRAGMA integrity_check` → `ok`. (`finding set` is the one sanctioned UPDATE.)

## 4. Recorder / session model

```
main()
  config.apply(.env)                   # fills os.environ (no override)
  Store(args.db)                       # migrate if new
  Recorder(store if cmd in CAR_COMMANDS else None, command="audi-service ...")
      -> INSERT session(started_at, command, tool_version, source='live', vehicle_id=<only vehicle>)
  --note -> note row bound to the session
  cmd_*:
    _open(): Adapter.open(); rec.attach_adapter(a)  -> adapter upsert by serial; a.on_io = rec.io
             rec.voltage(start)  -> session.voltage_start + reading adapter:voltage
    rec.module(locator, ...) / rec.ident(...) / rec.reading(...) / rec.dtcs(...) / rec.action(...)
    _close(): rec.voltage(end)
  rec.finish(ok|error|interrupted, error text)
```

- Every method is a no-op when recording is off (`--no-record`, or a knowledge command), so
  command code never branches on it.
- `io_log`: each `cmd()`/`monitor()` logs `tx <command>` and `rx <lines joined by " | ">`
  (`<timeout>` on timeout), committed per line. Nothing is held between adapter commands, so
  another process can write the DB meanwhile. This replaced the planned `--trace FILE` flag.
  Query it with `SELECT ts, direction, text FROM io_log WHERE session_id = N`.
- An empty DTC read is stored (`count=0`) because "no codes" is evidence.
- Status-page jobs add `--note "via status page: <label>"`, so their sessions are labelled.

## 5. Findings and notes workflow

1. Observations (drives, warning lights, parts, work done, car state) go in
   `audi-service note "..." --kind drive|warning|work|parts|observation`, or `--note` on any car
   command.
2. Conclusions go in `audi-service finding add --title ... --body ... --status hypothesis|confirmed|refuted|open
   --confidence measured|multiple-sources|single-source|inference|workshop-manual --topic tpms|oil|adapter|protocol
   --source URL --source ...`.
3. Promote or refute with `finding set --id N --status confirmed`. Only the status and
   `updated_at` change, so put the evidence in a new finding or note. (F19 kept its "Open:" title
   after it was answered.)
4. Flag `--share` only when the text has no VIN, serial, sensor IDs or workshop code.
5. Before desk work, query: `finding list`, `db sessions`, `v_readings`, `v_dtc_history`,
   `v_module_ident_latest`. The status page shows findings per topic, and module 29 / engine 01
   show their own topic's findings.

## 6. Local status page (`audi-service ui`)

### Server (`audi_service/ui/server.py`)

| Endpoint | Method | Returns |
|---|---|---|
| `/` and static files | GET | `index.html`, `app.css`, `app.js`, `fonts/*`. Path traversal is blocked (must resolve inside `static/`). |
| `/api/status` | GET | now, port state (`/dev/cu.usbserial*` present? holder pid/command via `lsof`), current job, vehicle (masked VIN), adapter (masked serial), battery (latest `adapter:voltage` > 0 + 24 h history, max 60 points), car (`gateway_seen` = last identity of `tp20:1F`, last module reply, last live session), `setup` (done/date/port/masked serial/masked VIN), `roles` |
| `/api/modules` | GET | Every `tp20:*` module: id, name (component or fallback), tx, part, sw, coding, latest fault codes, `state` faults/ok/unread. Sorted by faults, ok, unread. |
| `/api/module/<id>` | GET | Latest measuring groups (whole-group and per-field keys joined), last 5 actions, findings for its topic, and for the first engine with an oil group, the `oil` series (field 1 mm, field 2, nearest coolant from 004:3 or 011:2) |
| `/api/sessions?limit=N` | GET | Last N (1–100) sessions with reading and write counts |
| `/api/findings` | GET | All findings, newest first |
| `/api/job` | GET | Current or last job with its log (last 400 lines) |
| `/api/run` | POST | Body `{action, id?, groups?, expect?, confirm?, label?}`. Only `Content-Type: application/json` (415 otherwise, which blocks cross-site form posts). 400 on a bad action or wrong confirmation, 409 while a job runs, 202 + job otherwise. |

`build_commands(action, mid, groups, expect, roles)`:

| Action | CLI argv list(s) | Confirmation word |
|---|---|---|
| `check` | `info` (+ `vag-info <gateway>` if a gateway role exists) | – |
| `scan` | `vag-scan` | – |
| `setup` | `init --json` | – |
| `refresh` (TPMS id) | `vag-dtc ID`; `vag-blocks ID 3 6 9 12 15 16` | – |
| `refresh` (engine with oil group) | `vag-info ID`; `vag-dtc ID`; `vag-blocks ID 4 <oil_group> 11` | – |
| `refresh` (other) | `vag-info ID`; `vag-dtc ID` | – |
| `ident` / `dtc` | `vag-info ID` / `vag-dtc ID` | – |
| `blocks` | `vag-blocks ID g1..g8` (1–255, max 8) | – |
| `recode-dry` | `vag-recode-same ID --expect NNNNNNN` | – |
| `recode` | `... --send` | `RECODE NNNNNNN` (also piped to the CLI's stdin) |
| `clear` | `vag-clear ID` | `CLEAR ID` |

Anything else raises `ValueError` → 400. The id must be two hex digits, the coding 7 digits.

**Job runner (`Jobs`):** one job at a time, under a lock. A daemon thread runs each argv as
`python -u -m audi_service.cli --db <db> --note "via status page: <label>" ...`, writes the
confirmation word to stdin, streams stdout into the job log, and stops at the first non-zero
exit. The serial port is held only while a job runs. Ctrl-C on the server terminates a running
child. The browser opens via macOS `open` unless `--no-open` or `AUDI_SERVICE_NO_OPEN` is set.

### Page (`ui/static`)

- Polls `/api/status` and `/api/job` every 2 s, reloads modules/sessions/findings every 15 s
  when idle, and ticks a clock every 1 s. `?m=<id>` deep-links a module. Acknowledged changes,
  the selected module and "setup skipped" are kept in `localStorage`.
- Roles come from `/api/status` (`roles`), so another car's TPMS and engine get the special
  views. Some strings stay R8-specific: the `TPMS_CODING` text for `0422426` and
  `CODES` descriptions for 01521/02214.
- **Onboarding:** shown until `.env` has `AUDI_SERVICE_SETUP_DONE` (or the user skips it). Start
  runs action `setup`, and the page renders the JSON events (six steps, module chips as they
  answer). "Run setup again" sits under the Vehicle segment.

### Design direction (DESIGN.md / PRODUCT.md, in brief)

- Product: a single owner-mechanic, laptop on the passenger seat, ignition on. Principles:
  connection truth first; writes rare, deliberate, verified; show only what was measured
  (unknown formulas stay raw); glanceable; never status by colour alone.
- North star **"The Gate Board"**: a white boarding pass (segments split by dashed
  perforations with punched notches) beside a black departure board whose rows are modules
  ranked by attention. Split-flap ID tiles. Square corners everywhere.
- Colour rules: **yellow means look** (changed, needs attention, blocked reason, the one primary
  CHECK NOW, focus). **Red means risk** (stored faults, the fenced write lane, failures).
  **Last known**: stale values stay visible in steel, labelled "· last known".
- Type: Roboto Condensed for words, Roboto Mono only for data (both vendored).
- The module panel leads with plain name + purpose, then a module summary (29: N of 4 sensors
  learned, stored IDs, last pressure heard vs 2.4/2.6 bar targets; 01: oil level with coolant
  and a "not yet checked against the dipstick" caveat), then faults, then one "Read now"
  button. Closed disclosures follow: Repair actions (write lane), What we found out,
  Technical details.
- A UX critique of the first panel scored 20/40 (`.impeccable/critique/...`). The fixes landed
  in commit 388a6eb.

## 7. Configuration and onboarding

`.env` (gitignored; `.env.example` committed with empty values):

| Key | Meaning | Filled by |
|---|---|---|
| `AUDI_SERVICE_PORT` | serial device path | init (adapter step) |
| `AUDI_SERVICE_ADAPTER_SERIAL` | `STSN` value | init |
| `AUDI_SERVICE_VIN` | OBD mode 09 VIN | init (warn if missing) |
| `AUDI_SERVICE_DB` | history DB path (default `data/audi_service.sqlite`) | init / manual |
| `AUDI_SERVICE_GATEWAY_ID` | TP 2.0 id of the gateway (1F) | init roles |
| `AUDI_SERVICE_TPMS_ID` | TPMS module id (29) | init roles |
| `AUDI_SERVICE_ENGINE_IDS` | comma list, first is primary (01,15) | init roles |
| `AUDI_SERVICE_CLUSTER_ID` | instrument cluster (07) | init roles |
| `AUDI_SERVICE_OIL_GROUP` | engine group whose field 1 is oil level mm (9) | init oil step |
| `AUDI_SERVICE_SETUP_DONE` | ISO date. Set only when no step failed. | init |

Other environment variables: `AUDI_SERVICE_ENV` (path to the env file; tests point it to a
non-existent file) and `AUDI_SERVICE_NO_OPEN`.

`audi-service init` flow: copy `.env.example` → `.env` if missing, emit `files`, stop if
`--no-car`. Find the port (`--port` or auto) or fail with "No adapter found". Open the adapter
(a recorded session), then `discover.run`: adapter → power (≥ 11 V) → VIN → modules (about
10 minutes for 00–EF) → roles → oil. Record identities, set the vehicle, save the non-empty
found values, set `SETUP_DONE` if nothing failed, emit `done`. `--json` prints one event per
line for the page. It never writes to the car.

## 8. Privacy rules

- **Never commit:** `.env`, `local/`, `data/` (DB, backups, exports), `logs/` (raw session logs,
  which contain the VIN), `docs/r8-422-manuals` (large scans), `docs/photos/`, `.impeccable`
  working files. All are in `.gitignore`.
- **Code, docs and tests carry placeholders only.** Tests use a fake VIN of the form
  `…N000000`, adapter serial `000000000000`, sensor IDs `1.000.000.00N`, and a zeroed workshop
  code. New identifiers found later go into `.env` or the DB, never into code or docs.
- **Masking:** the UI shows the VIN as `first 6 … last 3` and the serial as `first 3 … last 3`.
  The export masks the VIN serial part.
- **History rewrite (2026-12-13, owner-approved):** originals of every scrubbed file were copied to
  `local/originals/`, logs moved to `local/logs/`, and a `git bundle` backup was saved
  (`local/pre-rewrite-backup.bundle`). Then `git filter-repo --replace-text local/replacements.txt
  --invert-paths --path logs/` ran on a fresh clone. `git log -p --all | grep` was checked for
  every value, then `main` was force-pushed. Commit hashes changed, so hashes quoted in older
  notes or memory (e.g. for the tp20 branch) no longer exist.
- **Briefs and queries:** never put the VIN, serial, sensor IDs or home paths into web searches,
  subagent briefs or shared exports.

## 9. Tests

Run: `.venv/bin/python -m pytest -q` (install with `.venv/bin/pip install -e . pytest`).
91 tests, about 2 s. `pyproject` sets `testpaths = ["tests"]` and skips `local`, `data`, `.venv`.

| File | Tests | Covers |
|---|---|---|
| `conftest.py` | – | Points `AUDI_SERVICE_ENV` to a missing file and deletes all `AUDI_SERVICE_*` vars, so a developer's `.env` never leaks into tests |
| `test_tp20.py` | 16 | `FakeTP20Car` simulated module: DLC-7 setup, absent module, idle-only keepalive, multi-frame ident + ACK, response-pending, formulas 0x41/0x36, unknown formula raw, writes refused before the bus, protocol B config, no STCMM/batching by default, `ATST05` for setup, stale-channel close, `ATCRA` before A0, `18 00` DTC fallback, batched vs plain |
| `test_coding.py` | 13 | The request is built only from the identity, unknown layout refused, dry run, wrong expected coding, unconfirmed, low voltage, multi-frame write + verify, refusal not retried, channel closed after write → read-back, generic `call()` still refuses writes, CLI dry run records ident, clear needs confirmation, clear sends `14 FF 00` and re-reads |
| `test_ui.py` | 14 | `build_commands` mapping and refusals, confirmation words, `group_text`, `ident_fallback`, HTTP tests on an ephemeral port with **`Jobs._run` monkeypatched** (never touches the adapter), 415 for form posts, 409 while busy, empty-DB status, traversal 404, oil detail join, plain actions without roles, setup action, masking |
| `test_store.py` | 8 | Recorder rows, disabled recorder, anonymised export, idempotent backfill, ident layout, CLI note/finding/db, car command without adapter records the error, two writers on one file |
| `test_config.py` | 7 | Quotes and comments, missing file, in-place save, remove key, roles parsing, empty roles, env var wins |
| `test_discover.py` | 5 | R8-like roles, TPMS found by name, unknown car leaves roles unset, stops without power, VIN NoData warns |
| `test_obd.py` | 5 | OBD parsing |
| `test_uds.py` | 4 | ISO-TP reassembly |
| `test_monitor.py` | 3 | `FakeSerial`: partial-line handling, monitor stop + interrupt, adapter-ended monitor |
| `test_cli_init.py` | 2 | `init --no-car` creates `.env` + DB; no adapter → clear message |

## 10. How a new agent should work on this tool

1. **Read first:** `docs/learnings/`, `docs/database.md`, `docs/tpms-recode-plan.md`, then the DB
   (`finding list`, `db sessions`). Check `git status`; another session may be editing.
2. **Writes to the car need the owner's explicit OK each time**, given in that moment (coding,
   clear, OBD clear, and any `raw` frame that is not a read). Coding writes only ever re-send
   what the module reports. Never add `27`, `2E`/`3B` with new data, `28`/`30`/`31`,
   adaptation or basic settings to the allowlist.
3. **One adapter user.** Before any car step: `pgrep -fl audi-service` must be empty, no other
   session on the port, and the status page shows the port free. Close a channel with `A8` and
   wait about 5 s after an aborted run.
4. **Never `POST /api/run` in tests, reviews or screenshots** (it runs CLI commands against the
   car), and never click the page's action buttons when reviewing. Do not start or stop servers
   you did not start.
5. **Car preconditions:** reads with the ignition on or the engine running, car stationary.
   Recode with ≥ 12.0 V (engine running or a charger). Engine-running tests only outdoors or
   ventilated.
6. **TDD with the simulator:** add a failing test in `tests/test_tp20.py` / `test_coding.py`,
   implement, run the full suite, then verify on the car if needed.
7. **Record everything:** car sessions are automatic. Add `--note` with the car state.
   Conclusions become findings with sources and confidence.
8. **Commit only when the owner asks.** Never commit `.env`, `data/`, `local/`, `logs/`. Use the
   repo's commit-message attribution convention.
9. **Unknown values stay raw.** Do not add a formula or label you have not checked against the
   car's behaviour.
