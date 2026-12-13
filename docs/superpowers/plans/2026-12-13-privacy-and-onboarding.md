# Privacy cleanup and onboarding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** No car- or owner-identifying values in the repo or its history; local `.env` holds them; first run discovers them automatically (CLI `init` and a page onboarding flow); README with an agent setup prompt.

**Architecture:** `config.py` reads/writes `.env`; `discover.py` runs read-only discovery steps over an open `Adapter` and emits progress events; `cli init` wires config + store + discovery; the UI server exposes setup state and roles and runs `init --json` as a job; the page shows an onboarding view until setup is done.

**Tech Stack:** Python 3 stdlib, pyserial, existing stdlib HTTP server, vanilla JS/CSS, pytest, git-filter-repo (one-off, scratch venv).

**Spec:** `docs/superpowers/specs/2026-12-13-privacy-and-onboarding-design.md`

## Global Constraints
- `.env` and `local/` are gitignored; `.env.example` is committed with dummy values.
- Discovery never writes to the car (identity, DTC-free reads, measuring groups only).
- Keys: `AUDI_SERVICE_PORT`, `AUDI_SERVICE_ADAPTER_SERIAL`, `AUDI_SERVICE_VIN`, `AUDI_SERVICE_DB`, `AUDI_SERVICE_GATEWAY_ID`, `AUDI_SERVICE_TPMS_ID`, `AUDI_SERVICE_ENGINE_IDS`, `AUDI_SERVICE_CLUSTER_ID`, `AUDI_SERVICE_OIL_GROUP`, `AUDI_SERVICE_SETUP_DONE`.
- Real environment variables win over `.env` values.
- Fake test values: VIN `WAUZZZ0000X000000`-style made-up, serial `000000000000`, sensor IDs `1.000.000.00N`.

## Review Focus
- `.env` with comments, blank lines, quotes or unknown keys: `save` keeps them and only rewrites known keys.
- Discovery with no adapter / adapter without car power: stops at that step with a clear message, writes nothing but what it found.
- Car answers no VIN (NoData): VIN step is "warn", setup continues.
- No module matches a role (another car): role left unset, page falls back to plain module view.
- Re-running init on a configured install keeps existing values unless discovery found a new one.

---

### Task 1: config.py
**Files:** Create `audi_service/config.py`, `.env.example`; Modify `.gitignore`, `audi_service/cli.py` (load at start of `main`, `--port` default); Test `tests/test_config.py`
**Produces:** `ENV_PATH: Path`; `load(path=ENV_PATH) -> dict[str,str]`; `save(values: dict[str,str|None], path=ENV_PATH) -> None`; `apply(path=ENV_PATH) -> dict` (setdefault into os.environ); `roles(env: dict|None=None) -> dict` → `{"gateway": "1F"|None, "tpms": "29"|None, "engines": ["01","15"], "cluster": "07"|None, "oil_group": 9|None}`.
- [ ] Tests: `test_load_parses_quotes_comments`, `test_save_updates_in_place_keeps_comments`, `test_save_none_removes_key`, `test_roles_parses_lists`, `test_env_var_wins`.
- [ ] Implement; `.gitignore` adds `.env`, `local/`, `logs/`.

### Task 2: discover.py
**Files:** Create `audi_service/discover.py`; Test `tests/test_discover.py`
**Consumes:** `Adapter`, `obd.read_vin`, `tp20.configure/Channel`, `kwp.start_session/read_ident/read_block`.
**Produces:** `pick_roles(mods: list[dict]) -> dict` (mods: `{"id": "01", "part_number":..., "component":...}`); `run(a: Adapter, emit, lo=0x00, hi=0xEF) -> dict[str,str]` (env values found); event dict `{"step", "state": run|ok|warn|fail, "text", "value"?}`; steps `adapter`, `power`, `vin`, `modules`, `roles`, `oil`.
- Roles: gateway = `1F` if answered; tpms = component matches `reifen|rdk|tpms|tyre|tire` else `29` if answered; engines = `01` plus any module with `01`'s part number; cluster = `07` if answered; oil_group = 9 if engine group 009 field 1 unit is `mm`.
- [ ] Tests: `test_pick_roles_r8_like`, `test_pick_roles_unknown_car_leaves_unset`, `test_run_stops_without_power` (fake adapter, voltage 0.4 → `power` fail, returns port+serial only), `test_run_vin_nodata_warns`.

### Task 3: CLI `init`
**Files:** Modify `audi_service/cli.py`; Test `tests/test_cli_init.py`
- `audi-service init [--json] [--range LO HI] [--no-car]`: copy `.env.example`→`.env` if missing, create DB, run discovery unless `--no-car` or no port, `save` found values + `AUDI_SERVICE_SETUP_DONE=<date>`; `--json` prints one event per line.
- [ ] Test: `test_init_no_car_creates_env_and_db` (tmp cwd).

### Task 4: Server + roles
**Files:** Modify `audi_service/ui/server.py`; Test `tests/test_ui.py`
- `build_commands(..., roles=None)`: refresh special-cases use `roles["tpms"]` / `roles["engines"]` + `oil_group`; new action `setup` → `[["init", "--json"]]`.
- `status()` adds `setup: {"done": bool, "values": {...}}` and `roles`; `TOPIC_MODULE` from roles; oil only for engines when oil_group set.
- [ ] Update refresh tests to pass roles; add `test_setup_action`, `test_status_reports_setup`.

### Task 5: Onboarding page (impeccable onboard)
**Files:** Modify `index.html`, `app.js`, `app.css`, `DESIGN.md`
- Onboarding view shown when `setup.done` is false: what you need (adapter, ignition on), Start button, live step list from job events with found values, finish → board. "Run setup again" link in the header menu. JS uses `S.roles` instead of literal `29`/`01`.
- [ ] Render at 1440 and 390, detector clean.

### Task 6: Scrub working tree, README
- Copy originals of every file containing values to `local/originals/`; move `logs/` → `local/logs/`; replace values with placeholders in docs/reports/notes/backfill (backfill reads VIN/serial from config); fake values in tests; write owner `.env` with current values; README with "Copy this to your agent" block.
- [ ] `git grep` for every value returns nothing; full pytest passes; commit.

### Task 7: History rewrite (owner approved)
- Back up repo (`git bundle`), run `git filter-repo --replace-text <map> --invert-paths --path logs/` on a fresh mirror clone, verify `git log -p --all | grep` finds nothing, force-push `main`, re-point local checkout.
