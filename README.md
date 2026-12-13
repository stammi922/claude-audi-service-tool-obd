<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img alt="audi-service" src="docs/images/logo-light.svg" width="520">
  </picture>
</p>

<p align="center">
  <b>Read fault codes, tyre sensors and the oil level from an Audi R8<br>
  with an OBDLink adapter, on a local status page.</b>
</p>

<p align="center">
  <a href="https://github.com/stammi922/claude-audi-service-tool-obd/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/stammi922/claude-audi-service-tool-obd/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-0B0D10?logo=python&logoColor=FFD400">
  <img alt="macOS and Linux" src="https://img.shields.io/badge/runs%20on-macOS%20%7C%20Linux-0B0D10">
  <img alt="One dependency: pyserial" src="https://img.shields.io/badge/dependencies-pyserial-0B0D10">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-0B0D10"></a>
</p>

<p align="center">
  <a href="#setup">Setup</a> ·
  <a href="#what-you-get">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#safety">Safety</a> ·
  <a href="docs/learnings/master.md">Handbook</a>
</p>

<p align="center">
  <img src="docs/images/status-tyres.png" alt="Status page with the tyre pressure module selected: four learned wheel sensors and the last pressure heard" width="900">
</p>

Most OBD apps stop at generic engine data. The modules that hold the interesting parts of a
2000s Audi (tyre pressure, instruments, gateway, both engine computers of a V8) speak
**VW TP 2.0 / KWP2000**. `audi-service` talks that protocol through a cheap OBDLink EX, finds
every module on its own, and shows what it reads on a page you open in your browser. It was
built on a 2008 Audi R8 4.2 (type 42) and fixed its tyre pressure warning after a wheel
change, without a dealer visit. Other VAG cars of the TP 2.0 era (roughly 2000–2012) may
work too, but have not been tested.

## What you get

Start it with `audi-service ui` and open http://127.0.0.1:8742. The page runs on your
computer only and updates on its own.

- **Top bar:** the car, whether the adapter is plugged in, battery voltage over the last
  24 hours, and when the car last answered. **Check now** reads the adapter and the gateway.
- **Modules:** every control module setup found, with part number, coding, fault count and
  when its faults were last read. Click a row to open it.
- **Module panel:** what the module does in plain words, its fault codes and the right
  buttons for it:
  - **Read now** refreshes identity, fault codes and the module's own readings.
  - **Clear codes** clears its fault codes after you type `CLEAR <id>`.
  - **Check first (dry run)** and **Send coding** re-send the coding the module reports, for
    example to make the tyre pressure module learn new wheels. You type `RECODE <coding>`
    to confirm.
- **Tyre pressure view:** how many wheel sensors the module has learned, their IDs, the last
  pressure it heard and the target pressures.
- **Oil level view:** the engine's oil level reading in mm, with the coolant temperature at
  each reading, so you compare like with like.

- **Findings:** what has been worked out about this car so far, with how sure it is.
- **Adapter output:** the live log of whatever the page is running, and the recent sessions.

The page runs one job at a time, so it never fights another command for the adapter.

## Screenshots

*All screenshots use made-up demo data.*

<table>
  <tr>
    <td width="50%"><img src="docs/images/status-setup.png" alt="First-run setup screen"><br><b>First run.</b> Setup finds the adapter, VIN and modules on its own.</td>
    <td width="50%"><img src="docs/images/status-oil.png" alt="Engine module with oil level readings"><br><b>Oil level.</b> Readings in mm next to the coolant temperature.</td>
  </tr>
</table>

## Setup

Requirements: macOS or Linux, Python 3.10+, an OBDLink EX (or another STN/ELM327 adapter
with CAN support) and the car's OBD socket.

```bash
git clone https://github.com/stammi922/claude-audi-service-tool-obd.git
cd claude-audi-service-tool-obd
python3 -m venv .venv && .venv/bin/pip install -e .
```

Plug the adapter into the computer and into the car's OBD socket (under the dashboard), switch
the ignition on, and start the page:

```bash
.venv/bin/audi-service ui
```

The first visit shows **Set up this car**. Press **Start setup** and the page finds everything
the tool needs, showing each result as it comes in:

- the adapter's port and serial number;
- the battery voltage, to check the car is awake;
- the VIN;
- which modules answer (every address from 00 to EF);
- which module runs the engine, the tyres and the gateway;
- whether the engine reports its oil level.

Setup only reads; nothing is written to the car. It takes about ten minutes, mostly waiting
for modules to answer. The results go into `.env` and the history database, so later starts
skip this step. **Run setup again** under the car name repeats it.

Prefer the terminal? `.venv/bin/audi-service init` runs the same setup.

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

The page shows the VIN and adapter serial shortened. Real environment variables override
`.env`. `audi-service db export` writes an anonymised extract if you want to share results:
no full VIN, serials, workshop codes, wheel sensor IDs or raw traffic.

## Command line

Everything the page does is also a command:

```bash
.venv/bin/audi-service ui                 # status page (--port, --no-open)
.venv/bin/audi-service init               # first-run setup
.venv/bin/audi-service info               # adapter and battery voltage
.venv/bin/audi-service vag-scan           # find all TP 2.0 modules
.venv/bin/audi-service vag-info 29        # identity and coding of one module
.venv/bin/audi-service vag-dtc 29         # its fault codes
.venv/bin/audi-service vag-blocks 01 4 9  # measuring groups
.venv/bin/audi-service finding list       # what is known so far
.venv/bin/audi-service --help             # everything else
```

Module numbers are TP 2.0 logical ids in hex. They differ from the VCDS addresses (tyre
pressure is address 65 but id 29); `init` writes the ones it recognised to `.env`.

## Safety

- Reads are safe with the ignition on or the engine running.
- Writes need you every time. The page and the CLI ask you to type the exact confirmation
  (`RECODE <coding>`, `CLEAR <id>`).
- A recode is refused below 12.0 V battery voltage.
- Recoding only ever sends back the coding the module itself reports. There is no way to
  enter a coding by hand.
- Only one program can use the adapter at a time. Close other OBD apps first.

## Learn more

- [`docs/learnings/master.md`](docs/learnings/master.md) is a handbook of everything learned
  on this car: the adapter, the protocols, module discovery, the tyre pressure fix, the oil
  level, and how the research was done. Hand it to an agent before it touches the car.
- [`docs/tpms-recode-plan.md`](docs/tpms-recode-plan.md) is the tyre pressure procedure;
  [`docs/database.md`](docs/database.md) is the database layout.
- [`DESIGN.md`](DESIGN.md) describes the status page's design.

## Disclaimer

This is an independent hobby project. It is not affiliated with, endorsed by or connected to
AUDI AG, the Volkswagen Group, Ross-Tech or OBDLink. Model names are used only to say which
cars it was tested on. Working on a car's control modules carries risk; you use this tool at
your own risk.

## License

[MIT](LICENSE).
