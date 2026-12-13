# Learnings master: diagnosing a 2008 Audi R8 through an OBDLink EX

This is the entry point to everything the audi-service project learned on 2026-12-12/13 while
diagnosing a 2008 Audi R8 4.2 (type 42) through an OBDLink EX adapter. It is written to brief a
new agent (Claude, ChatGPT, Codex, ...) before it touches the car, the tool or the research. Read
this file first. Then read the chapter for the task at hand. The chapters hold the byte-level detail,
the evidence and the sources.

Car- and owner-identifying values (VIN, adapter serial, wheel sensor IDs, workshop code) are not
in these files. Placeholders such as `<VIN>` and `<ADAPTER_SERIAL>` and fake sensor IDs
(`1.000.000.00N`) stand in for them. The real values live only in the owner's gitignored `.env` and
`data/audi_service.sqlite`.

## How to use this handbook

| If you need to... | Read |
| --- | --- |
| Talk to the adapter at all, understand AT/ST commands, voltages, timing | [01-adapter-obdlink-stn.md](01-adapter-obdlink-stn.md) |
| Understand OBD-II on CAN, VW TP 2.0 channels and KWP2000 services, byte by byte | [02-protocols-obd2-tp20-kwp2000.md](02-protocols-obd2-tp20-kwp2000.md) |
| Find and identify the car's control modules, or run `audi-service init` | [03-module-discovery.md](03-module-discovery.md) |
| Read fault codes and measuring groups, clear codes, or write a coding safely | [04-reading-and-writing.md](04-reading-and-writing.md) |
| Fix or repeat the tyre pressure (TPMS) learning after a wheel change | [05-tpms-tyre-pressure.md](05-tpms-tyre-pressure.md) |
| Read or interpret the engine oil level | [06-oil-level.md](06-oil-level.md) |
| Research something new the way this project did (queries, sources, checklist) | [07-research-approach.md](07-research-approach.md) |
| Work on the audi-service code, its database, status page or setup flow | [08-tool-architecture-and-data.md](08-tool-architecture-and-data.md) |
| Avoid known dead ends, or pick up an open question | [09-pitfalls-and-open-questions.md](09-pitfalls-and-open-questions.md) |

Each chapter starts with a summary and a "Key facts" list. Every claim carries a confidence tag:

- **[measured]**: seen on this car and stored in the history DB or session logs.
- **[code]**: what the repository's code does.
- **[web-1] / [web-n]**: one or several web sources.
- **[hypothesis]**: our inference, not yet tested.

`F1`–`F24` refer to the rows of the `finding` table (`audi-service finding list`).

## Rules for any agent working on this car

1. **Reads are free; writes need the owner, every time.** The only writes are a same-coding
   recode (`3B 9A`) and a fault-code clear (`14 FF 00`, or OBD mode 04 for the engine). Each needs a typed
   confirmation (`RECODE <coding>`, `CLEAR <id>`) and the owner's explicit OK at that moment.
2. **Never send a coding you made up.** Only re-send the coding the module itself just reported.
3. **One program on the adapter at a time.** Check that no other session or app holds the port.
4. **Battery ≥ 12.0 V for writes.** Engine running or a charger.
5. **Never POST to `/api/run` in tests or reviews.** It talks to the car.
6. **Never commit `.env`, `data/`, `local/` or logs.** Commit or push only when the owner asks.
7. **Record conclusions as findings** with a status and a confidence, not only in chat.

## The whole story in one page

**The car's diagnostic layout** [measured, F7]
- The OBD socket carries one 500 kbit/s 11-bit CAN bus behind gateway J533.
- Only two ECUs answer generic OBD-II directly: 7E0→7E8 (engine bank 1) and 7E2→7EA. The second
  is probably engine bank 2; the DB backfill calls it "likely transmission", which is unresolved.
- Everything VAG-specific (identity, coding, VAG fault codes, measuring groups) goes through
  **VW TP 2.0 channels carrying KWP2000**. There is no UDS and no K-line on this socket.

**The adapter** [measured, chapter 01]
- The OBDLink EX (STN2232, ELM327 v1.4b emulation) runs TP 2.0 only in **user CAN protocol B**:
  `STFAC ATPBC001 ATSPB ATH1 ATS0 ATCAF0 ATCFC0 ATV1 ATAT1 ATR1 ATST32`.
- `ATST05` is used briefly around the channel setup, and `ATCRA<rx id>` is set before the
  parameter exchange.
- Protocol 6 (the normal OBD mode) never got a TP 2.0 answer.
- Each adapter command costs about 200 ms in this code. Frames that arrive between commands are lost.

**TP 2.0 addressing** [measured, F9, F15]
- The channel setup `[dest, C0, 00, 10, 00, 03, 01]` goes on 0x200. The module answers on
  0x200+dest with `D0` and the CAN id to transmit on.
- **`dest` is a logical id, not the VCDS address:**
  - engine bank 1: address 01 = id 0x01
  - engine bank 2: address 11 = id 0x15
  - instruments: address 17 = id 0x07
  - gateway: address 19 = id 0x1F
  - tyre pressure J502: address 65 = id 0x29
- This one confusion cost the most time.

**Module discovery** [measured, chapter 03]
- A sweep of logical ids 00–EF found 20 modules in about 9 minutes.
- Identity comes from KWP `1A 9B`: part, SW, coding type, coding, workshop field, component text.
- Long-coding modules (gateway, engines) show identity but not a readable coding.
- Five modules answered the setup but gave no identity. On at least four, the reason is a TP 2.0
  length word with bit 15 set, which the transport misreads. That is a known code gap.
- `audi-service init` now does this sweep plus VIN, roles and the oil probe automatically.

**KWP2000 services that work** [measured, chapter 02/04]

| Service | Bytes | Note |
| --- | --- | --- |
| Session | `10 89` | |
| Identity | `1A 9B` | |
| Fault codes | `18 02 FF 00` | The Bosch MED9.1 engines need `18 00 FF 00` |
| Measuring group | `21 gg` | 8 fields of `[formula, a, b]`; `5F` = text |
| Clear codes | `14 FF 00` | Write |
| Coding write | `3B 9A <WSC 6> <SW 4> 03 <coding 3>` | Write; no login needed on J502 |

**Tyre pressure, solved** [measured, F15–F24, chapter 05]
- **Symptom:** after winter wheels with their own sensors, "Tyre pressure: fault" appeared with
  correct pressures.
- **Cause:** J502 (id 0x29, coding `0422426` = 433 MHz, Rest of World, 2.4/2.6 bar) still held the
  summer sensor IDs, and it stores only two wheel sets.
- **What J502 shows:**
  - fault codes `01521` and `02214`;
  - measuring groups 3/6/9/12 = the four stored IDs;
  - group 16 = the sensor heard right now, with its pressure.
- **Fix:**
  1. `vag-recode-same 29 --expect 0422426 --send` re-sends the module's own coding, which wipes
     the stored IDs.
  2. Drive: all four winter IDs were learned within about 13 minutes.
  3. `vag-clear 29`. The dashboard warning is gone.
- Repeat the same three steps at the next wheel change.

**Oil level, likely found but unverified** [measured + hypothesis, F14, chapter 06]
- The car has no oil menu.
- Engine id 0x01, measuring group 009, field 1 (formula 0x41 = `0.01·a·(b−127)` mm) read:
  - 65.5 mm with the engine off;
  - 57.0 → 58.5 → 62.0 mm while idling, with coolant at 84 → 93 °C.
- This matches the B7 RS4 4.2 ("Oil level G266").
- Not checked against the dipstick, and min/max are unknown. Compare only readings taken at the
  same coolant temperature.
- Oil temperature has not been found. Engine group 011 field 5, a constant 45 °C, probably is not
  oil temperature.

**How the research worked** [chapter 07]
- The loop: lab result on the car → targeted research of the exact gap (main session plus
  parallel subagents) → gated car test → finding.
- About 115 searches. The decisive hits came from queries quoting literal AT commands and frame
  bytes, and from primary code: vag-blocks `tp20.cpp`, jazdw.net/tp20, kw1281test, ovtsuite,
  OBDCracker, PyVCDS.
- Ross-Tech wiki pages and r8talk owner threads were useful too.
- Settings copied from other projects (STN `STCMM1`, `STBC` batching, `ATAT0`) cost time.

**The tool** [code, chapter 08]
- `audi-service` is a stdlib Python CLI plus a local status page (`audi-service ui`,
  127.0.0.1:8742).
- It keeps a SQLite history of every session, reading, fault code, raw adapter traffic and write,
  plus findings and notes.
- `.env` holds this car's identifiers and module roles. `audi-service init` (or the page's
  "Set up this car" screen) discovers them read-only on first run.

## Quick reference

### CLI

```bash
audi-service init                      # first run: .env, DB, discover adapter/VIN/modules/roles (read-only)
audi-service ui                        # status page
audi-service info                      # adapter identity and voltage (no car needed)
audi-service scan                      # OBD-II: VIN and supported PIDs
audi-service vag-scan [--range 00 EF]  # TP 2.0 module sweep (~9 min full range)
audi-service vag-info 29               # identity + coding of one module
audi-service vag-dtc 29                # its fault codes
audi-service vag-blocks 29 3 6 9 12 16 # measuring groups
audi-service vag-recode-same 29 --expect 0422426          # dry run
audi-service vag-recode-same 29 --expect 0422426 --send   # WRITE, owner approval
audi-service vag-clear 29              # WRITE, asks for CLEAR 29
audi-service finding list              # what we know
```

### This car's modules with a role

| Logical id | VCDS address | Module | Part | Role / use |
| --- | --- | --- | --- | --- |
| 0x01 | 01 | Engine bank 1 (Bosch MED9.1) | 420910560L | fault codes via `18 00 FF 00`, oil level group 009 |
| 0x15 | 11 | Engine bank 2 | 420910560L | same part number as 0x01 |
| 0x07 | 17 | Instruments | — | no oil groups (007/009 out of range) |
| 0x1F | 19 | Gateway J533 | 1K0907530L | long coding; reaches all other modules |
| 0x29 | 65 | Tyre pressure J502 | 420910273 | coding 0422426; groups 3/6/9/12/15/16/17 |

The full map of all 20 modules is in chapter 03.

### Measuring-group formulas decoded by the tool

| Formula | Unit | Value |
| --- | --- | --- |
| 0x01 | rpm | 0.2·a·b |
| 0x05 | °C | a·(b−100)·0.1 |
| 0x06 | V | 0.001·a·b |
| 0x07 | km/h | 0.01·a·b |
| 0x36 | count | a·256+b |
| 0x41 | mm | 0.01·a·(b−127) |
| 0x5F | text | `5F <len> <ASCII…>` |

All other formulas are shown raw. Text groups are decoded by `ui/server.group_text`.

## Code issues found while writing this handbook

All were fixed on 2026-12-13 unless marked open. Chapters 03/04/09 describe the original
symptoms.

- **Fixed:** groups stored field by field were not decoded as text (tyre view showed "0 of 4
  sensors learned").
- **Fixed:** a TP 2.0 length word with bit 15 set (`0x8030`) means "another record follows".
  `Channel.request` now reads `length & 0x7FFF`, collects every record in `Channel.records` and
  returns the first. This should recover the identities of modules 20, 21, 2A and 5A; not yet
  re-run on the car.
- **Fixed:** `kwp.read_group` no longer decodes the ASCII of `5F` text groups as formulas
  (`kwp.decode_group`).
- **Fixed:** `ui/server.group_text` takes text from byte 2 for exactly the stated length, so the
  first character is kept and trailing fields (`25 00 AD` shown as `%`) are dropped.
- **Fixed:** discovery records the transmit id (`Channel.tx_id` survives `close()`).
- **Fixed:** `pick_roles` falls back to id 29 for tyre pressure only when module 29 gave no name.
- **Fixed:** `db export` redacts VINs, adapter serials, workshop fields and sensor-ID-shaped text
  from every exported row, and leaves out raw text-group bytes.
- **Fixed:** the status page polls faster while a job runs; "gateway seen" uses the discovered
  gateway role.
- **Fixed:** the `tp20.py` docstring and `docs/tpms-recode-plan.md` now match what works.
- **Open (data, not code):** the history DB is insert-only by agreement. So F8 still reads as if
  `STCMM1`/batching were needed, F4 and F9–F12 still say "hypothesis" although later findings
  confirm them, and the 7EA module row says "likely transmission". Add superseding findings
  rather than editing rows.

## Open questions (details and how to verify: chapter 09)

- Is engine group 009 field 1 really the oil level? Compare with the dipstick at a known coolant
  temperature, and find the min/max.
- What is group 009 field 2, which moves 34 → 38 mm with temperature?
- Where is oil temperature, if anywhere?
- What answers on OBD 7EA: engine bank 2 or the transmission?
- Do `STCMM1` / `STBC` batching actually break TP 2.0 in protocol B? Earlier tests were
  confounded. Only worth testing if speed matters.
- Which wheel each learned sensor sits on. J502 does not report position.
- Engine 0x15's measuring groups have never been read.

## Glossary

| Term | Meaning |
| --- | --- |
| VAG | Volkswagen Audi Group |
| VCDS address | the module number known from VCDS (e.g. 65 = tyre pressure) |
| Logical id | the TP 2.0 destination byte (e.g. 0x29 for address 65) |
| TP 2.0 | VW Transport Protocol 2.0 over CAN: channel setup, parameters, sequenced frames |
| KWP2000 | Keyword Protocol 2000 (ISO 14230 services), carried over TP 2.0 here |
| J502 / J533 | the tyre pressure module / the gateway (VW part designations) |
| Short / long coding | 7-digit coding (type 03) vs long hex coding (type 0x10), not writable here |
| WSC / workshop field | 6 bytes in the identity naming the last workshop; private |
| Measuring group | a KWP `21 gg` read returning up to 8 values with formula bytes |
| STN / ST commands | OBDLink's chip and its extension commands on top of ELM327 AT commands |
| Protocol B | the ELM/STN user-defined CAN protocol slot, set to raw 11-bit 500 k |
