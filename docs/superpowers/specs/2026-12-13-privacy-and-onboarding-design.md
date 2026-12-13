# Privacy cleanup and first-run onboarding (design)

## Intent
The repo must carry no car- or owner-identifying values, in files or in git history, while the owner keeps running the tool without rediscovering anything. Someone who clones it must get from "plugged in" to "working" without knowing where VINs, serials or module addresses come from.

## Goals
- Owner's values (VIN, adapter serial, port, module addresses, TPMS coding, DB path) live in a gitignored `.env`; the owner's current values are written there now.
- Car-specific notes (TPMS plan with sensor IDs, session logs, backfill data) move to a gitignored `local/` folder; committed docs keep the knowledge with placeholders.
- Tests use made-up VIN/serial/sensor IDs/workshop code.
- A discovery step finds every value automatically on first run with the adapter plugged in, using what the sessions learned (STN protocol B for TP 2.0, OBD-II mode 09 VIN, TP 2.0 module sweep, TPMS module by its identity text, engines by identity, oil-level group 009).
- `audi-service init` creates `.env`, the database and runs discovery (CLI); the status page shows the same as a first-run onboarding flow (impeccable `onboard`).
- README with a "copy this to your agent" setup prompt.
- Git history rewritten with the values replaced; `main` force-pushed (owner approved).

## Non-goals / anti-goals
- Not rewriting author name/email in commits (owner's identity on their own repo).
- Discovery never writes to the car; it is read-only. A write still needs the typed confirmation.
- No guessing: discovery stores only what a module answered; unknown stays empty.

## Approaches
1. **`.env` + `local/` folder + `init` command reused by the page (chosen).** One discovery module drives CLI and UI; the page runs `audi-service init --json` as a job and renders its progress lines. Small, stdlib only.
2. Config in the SQLite DB only. Rejected: the DB is a history, not settings; harder to read/edit by hand and for agents.
3. Separate onboarding web app/wizard. Rejected: duplicates the job runner and safeguards that already exist.

## Decided
- Format: `KEY=value` lines, parsed with stdlib (no python-dotenv). `.env.example` committed.
- Keys: `AUDI_SERVICE_PORT`, `AUDI_SERVICE_ADAPTER_SERIAL`, `AUDI_SERVICE_VIN`, `AUDI_SERVICE_DB`, `AUDI_SERVICE_GATEWAY_ID`, `AUDI_SERVICE_TPMS_ID`, `AUDI_SERVICE_ENGINE_IDS`, `AUDI_SERVICE_CLUSTER_ID`, `AUDI_SERVICE_OIL_GROUP`, `AUDI_SERVICE_SETUP_DONE`. (TPMS coding stays in the DB; it is read back from the module before every recode.)
- The page and server use these roles instead of hard-coded `29`/`01`, so another car's modules get the tyre and oil views.
- `--port` default comes from `.env` when set, else auto-detect.
- Page: onboarding shows when `.env` lacks `AUDI_SERVICE_SETUP_DONE`; can be re-run from the page.
- History rewrite with `git filter-repo --replace-text` (values) and `--invert-paths` for `logs/` (raw session logs move to `local/logs`), then force-push.

## Left to the builder
Exact discovery heuristics per module, the onboarding layout within DESIGN.md, README wording.
