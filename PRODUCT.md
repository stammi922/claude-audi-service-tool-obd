# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

A local web page served by the Python tool itself (`audi-service ui`). It uses the stdlib HTTP server and plain HTML/CSS/JS, with no new runtime dependencies. It runs on localhost on the owner's MacBook. (Owner's choice, 2026-12-13.)

## Users

A single owner-mechanic. They work on their own 2008 Audi R8 (type 42) with a MacBook and an OBDLink EX USB adapter. They use the UI in the car: the laptop is on the seat or their lap, the ignition is on or the engine is running, and they glance between the car and the screen. They are technical and comfortable with the CLI. Everything on the page has to be readable at a glance.

## Product Purpose

The page shows at a glance whether everything is ready to work on the car:

- whether the adapter is connected,
- battery voltage,
- whether the car answers,
- which control modules are reachable,
- each module's stored fault codes,
- recent readings from the local history database.

From the same place the owner can run the tool's reads, and the two guarded writes. Success means the owner never has to guess the connection state or retype CLI commands at the car, and every action is recorded in the history DB.

## Positioning

It is a front end for a self-built diagnostic tool that already speaks VW TP 2.0 / KWP2000 through a cheap ELM/STN adapter, and that records everything to an inspectable SQLite history. Unlike VCDS/ODIS or OBD phone apps, it shows only what this tool has verified on this car, and it keeps a full audit trail.

## Operating Context

- **Hardware:** OBDLink EX (STN2232) on USB serial at 115200 baud. The car side uses user CAN protocol B and TP 2.0 channels via the gateway (J533, logical ID 0x1F). Known module IDs include TPMS J502 = 0x29, cluster 0x07 and engines 0x01/0x15.
- **Shared adapter:** only one process can hold the adapter's serial port. Other CLI runs or sessions may hold it, so the UI must show a busy port as a state, not an error.
- **History database:** data/audi_service.sqlite. It holds sessions, modules, identity/coding snapshots, readings, fault-code reads, the write audit, notes and findings. See docs/database.md.
- **Reference:** the TPMS fix procedure is documented in docs/tpms-recode-plan.md.

## Capabilities and Constraints

- **Reads** (as in the CLI):
  - adapter info and voltage,
  - OBD-II scan and fault codes,
  - TP 2.0 module scan,
  - module identity/coding,
  - KWP fault codes,
  - measuring groups.
- **Writes:** only two exist.
  - Re-sending a module's own coding (`vag-recode-same`). It is built from the module's own identity and refused unless the coding matches what the owner confirms.
  - Clearing a module's fault codes (`vag-clear`).
- **Write safeguards in the UI:** the same as the CLI. The owner confirms the exact value or module by typing it, there is a voltage floor for coding (12.0 V), and the result is read back and logged in the `action` table. The UI never builds or edits coding values by hand.
- **Port usage:** one serial port user at a time. The UI holds the port only while an action runs.
- **Terminology:**
  - module, address vs TP 2.0 logical ID, coding, measuring group, fault code with status byte, session, finding.
  - German labels from module data ("Reifendruck", "iO"/"niO") appear verbatim.
- **Undecided:** whether to add live polling of measuring groups (as in the drive logger) as a continuous view.

## Brand Commitments

None. It is a personal tool; the name is "audi-service". It is not affiliated with Audi; don't use Audi logos or marks.

## Evidence on Hand

- Real data in data/audi_service.sqlite: 40+ sessions, 300+ readings, 20+ modules, findings 1–24.
- Real module identities, e.g. J502 "Reifendruck 3 H05", coding 0422426.
- Car logs in logs/.
- No screenshots or prior UI exist.

## Product Principles

1. **The truth of the connection comes first.** The adapter, voltage, and car-reachability state are always visible and never stale without saying so.
2. **Writes are rare, deliberate and verified.** They are separated from reads, confirmed by typing, read back, and audited.
3. **Show only what was measured.** Values carry their time and source. Unknown formulas stay raw rather than guessed.
4. **Glanceable in a car.** It must read at arm's length, and a state is never shown by colour alone.

## Accessibility & Inclusion

The page is used in varying cabin light: sunlight to night. Keep high contrast and large key figures, and never convey status by colour alone.
