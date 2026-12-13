# audi-service

A command line service tool and local status page for Audi/VAG cars, driven through an
ELM327/STN adapter such as the **OBDLink EX**. It was built on a 2008 Audi R8 (type 42)
and talks to the car's modules over **VW TP 2.0 / KWP2000**, the older VAG protocol most
generic OBD apps cannot reach.

What it does:

- **Status page** (`audi-service ui`): adapter, battery voltage, every control module with
  its fault codes, a tyre pressure view (learned sensors, last pressure heard), the engine's
  oil level, and the findings collected so far.
- **Reads:** module identity and coding, fault codes, measuring groups, OBD-II data and VIN.
- **Two guarded writes:** re-send a module's own coding (how a TPMS module is made to learn
  new wheels) and clear a module's fault codes. Both need a typed confirmation every time.
- **History:** every command is recorded in a local SQLite database, so you can compare
  readings over time.

## Setup

Requirements: macOS or Linux, Python 3.10+, an OBDLink EX (or another STN/ELM327 adapter
with CAN support) and the car's OBD socket.

```bash
git clone https://github.com/stammi922/claude-audi-service-tool-obd.git
cd claude-audi-service-tool-obd
python3 -m venv .venv && .venv/bin/pip install -e .
```

Then plug the adapter into the computer and the car, switch the ignition on, and run:

```bash
.venv/bin/audi-service init
```

`init` creates `.env` and the history database, then finds everything the tool needs on its
own: the adapter's port and serial number, the VIN, which modules answer, which of them is
the engine, the tyre pressure module and the gateway, and whether the engine reports its
oil level. It only reads; nothing is written to the car. The module search takes about ten
minutes.

You can also do this from the page: start `audi-service ui` and the first visit shows a
**Set up this car** screen that runs the same steps and shows each result as it comes in.

### Copy this to your agent for setup

Paste the block below into Claude Code, ChatGPT, Codex or another coding agent that can run
commands on your computer:

```text
Set up the audi-service tool from https://github.com/stammi922/claude-audi-service-tool-obd for me.

1. Clone the repository and cd into it.
2. Create a virtual environment and install the tool:
   python3 -m venv .venv && .venv/bin/pip install -e .
3. Run the tests to check the install: .venv/bin/pip install pytest && .venv/bin/python -m pytest -q
4. Ask me to plug the OBDLink adapter into the computer (USB) and into the car's OBD socket
   under the dashboard, and to switch the ignition on. Wait until I confirm.
5. Run first-time setup: .venv/bin/audi-service init
   It only reads from the car. If it stops early, tell me which step failed and what it said,
   fix what you can (for example a port held by another program), and run it again.
6. Start the status page: .venv/bin/audi-service ui
   and tell me the address it prints (http://127.0.0.1:8742).

Rules: never commit .env, data/ or local/ (they hold my VIN and adapter serial).
Never run a command that writes to the car (vag-recode-same --send, vag-clear, clear)
unless I ask for it in that moment and confirm it myself.
```

## Your data stays local

| What | Where | Committed? |
| --- | --- | --- |
| VIN, adapter serial, port, module roles | `.env` | never (gitignored) |
| History of every session, readings, findings | `data/audi_service.sqlite` | never |
| Raw session logs, personal notes | `local/` | never |
| Example settings with empty values | `.env.example` | yes |

Real environment variables override `.env`. `audi-service db export` writes an anonymised
extract (no full VIN, serials, workshop codes or raw traffic) if you want to share results.

## Everyday use

```bash
.venv/bin/audi-service ui                 # status page at http://127.0.0.1:8742
.venv/bin/audi-service vag-scan           # find all TP 2.0 modules
.venv/bin/audi-service vag-info 29        # identity and coding of one module
.venv/bin/audi-service vag-dtc 29         # its fault codes
.venv/bin/audi-service vag-blocks 01 4 9  # measuring groups
.venv/bin/audi-service --help             # everything else
```

Module numbers are TP 2.0 logical ids in hex; `init` writes the ones it recognised to `.env`.

## Safety

- Reads are safe with the ignition on or the engine running.
- A recode is refused below 12.0 V battery voltage. For every write the page asks you to type
  the exact confirmation word (`RECODE <coding>`, `CLEAR <id>`); the CLI asks too.
- Recoding only ever sends back the coding the module itself reports. There is no way to
  enter a coding by hand.
- Only one program can use the adapter at a time. Close other OBD apps first.

## Learn more

- `docs/` holds the TPMS procedure, the database layout and design notes.
- `research_notes/` and `reports/` collect what is known about VAG diagnostics on STN adapters.
- `DESIGN.md` describes the status page.
