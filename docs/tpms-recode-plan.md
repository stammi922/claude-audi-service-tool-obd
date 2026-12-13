# TPMS warning on the R8 after the winter-wheel swap: findings and plan

Status as of 2026-12-13 (updated after the fix). The recode, the learning drive and the fault-code clear were done on 2026-12-13 and the warning is gone; see `docs/learnings/05-tpms-tyre-pressure.md` for the full record.

## The car

| | |
|---|---|
| Model | Audi R8 4.2 Coupé, type 42 |
| VIN | WUAZZZ4248N000000 (model-year code reads 2008) |
| TPMS | Direct-measuring, Beru/Huf wheel electronics G222–G225, two antennas (R60 front right, R62 rear right) |
| Module | J502 tire pressure control module, VAG address 65, behind the left rear parcel shelf |
| Bus | J502 sits on the Comfort CAN behind gateway J533. It is not directly on the OBD socket. |
| Symptom | "Tyre pressure: fault / system malfunction" stays on. Pressures are correct, and the car has been driven over 10 min above 40 km/h without stop-and-go. |

## Adapter

- OBDLink EX r2.7.1, STN2232 v5.12.4, ELM327 v1.4b, at `/dev/cu.usbserial-000000000000`, 115200 baud
- Generic OBD-II works: CAN 11/500, engine ECU on 7E0→7E8, a second ECU answers on 7EA.
- There is no UDS on 0x700–0x7FF (checked with an accept-all filter), and no K-line on the socket.
- The first TP 2.0 attempts got no reply. The real cause was the adapter mode: TP 2.0 only works in user CAN protocol B (`ATPBC001`, `ATSPB`) with `ATV1`. `STCMM 1` is not needed (see `docs/learnings/01-adapter-obdlink-stn.md`).
- Only one program may use the port at a time. Another Claude session once held it and broke the replies.

## What the research says

- **The warning means "not received or not learned", not low pressure.** The R8 manual separates "Tyre pressure: fault" (a system fault, e.g. a sensor missing or incompatible when learning ended) from low-pressure warnings (lamp only, or "Reifenpanne!").
- **The module stores two wheel sets.** A third set does not learn by driving alone. Several R8Talk owners fixed exactly this by **recoding address 65 with the existing coding unchanged, then driving at least 10 min above 40 km/h**, which is also Ross-Tech's R8 procedure.
- **No driver-side menu.** Pre-mid-2011 R8s have no tire pressure menu in the cluster. The E492 button exists, but no report has it doing anything on a 2008 car.
- **Address 65 coding** is 7 digits, `0ABCDEF`: A = antenna/frequency (4 = 433 MHz, 5 = 315 MHz), B = country (2 = Rest of World, 6 = USA), CD = front pressure and EF = rear pressure, in tenths of a bar. A European car should start with `04`.
- **Sensors:** they must be 433 MHz and use the Beru protocol. Huf (Beru's successor) works. Programmable sensors (Autel MX etc.) have mixed results and must be programmed or cloned for the R8. OE part 4F0907275B/D, superseded by 7PP907275F. Huf aftermarket equivalent: 45144000.
- **Valve photo:** the clamp-in nut with collar and the Audi-style ribbed cap fit a Huf/Beru valve. This is not proof; many aftermarket sensors copy the look.

Key sources:
- Ross-Tech R8 TPMS: https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42)_Tire_Pressure_Monitoring_System
- R8Talk recode fix: https://www.r8talk.com/threads/tpms-sensor-help.6922/
- R8Talk new wheels: https://www.r8talk.com/threads/installed-new-wheels-and-the-tpms-is-not-working.4731/
- R8Talk cloning: https://www.r8talk.com/threads/tpms-cloning-and-programming-for-gen-1-and-gen-2-r8.177408/
- R8 manual warning texts: https://manualesaudi.com/AudiR8/R82015/de_DE/ba/page_00475.htm
- TP 2.0 on the same adapter: https://github.com/DaSonOfPoseidon/OBDCracker

Local manuals in `docs/r8-422-manuals/` are scans. The relevant parts are:
- Wiring Diagram No. 9 (pdf pages 108–110)
- Component locations No. 804/16 and 862/1 (pdf pages 558 and 725)
- Wheels and Tire manual, sections 13.11–13.15 and 25.

## What the adapter can and cannot do

- **The sensors themselves: no.** Programming or cloning a sensor's ID, protocol or frequency uses a 125 kHz low-frequency link from a handheld TPMS tool (Autel TS508, Bartec, ...). A tire shop can do this.
- **Recoding J502: in principle yes.** It is one short KWP2000 coding write over TP 2.0, followed by the learning drive. Still open:
  1. The TP 2.0 connection to the gateway or J502 has not yet worked on the car.
  2. The exact coding-write format, and whether J502 needs a login. One owner reported it password-locked.

## How VCDS/ODIS write coding (research 2026-12-13)

**This is not a hardware limitation.** VCDS and ODIS use interfaces that run TP 2.0 in their own firmware (HEX-V2, or VAS 5054/6154 via D-PDU/J2534). Ross-Tech locking out ELM adapters is a business decision, not a physical limit. The OBDLink EX can carry a short coding write, provided the host timing is right:
- **OBDCracker** opened TP 2.0 sessions on the *same* OBDLink EX firmware (5.12.4) and read module IDs on an Audi A7.
- **PoloCornering** did verified multi-frame coding writes over TP 2.0 with a cheap ELM327 clone. That was UDS over TP 2.0, but the transport is the same.

STN fixes, **implemented in `tp20.py` on 2026-12-13** and tested against a simulated module in both batched (STN) and plain-ELM fallback modes, but not yet on the car:
- `STBC 1` with `<frame>|STM` batching, so the first frames of a multi-frame reply aren't lost.
- (Superseded) `STCMM 1` was planned here; the working setup does not use it.
- `ATAT0` with a fixed `ATST`.
- `A3` keep-alive only while idle or while a "response pending" reply is outstanding.

**Coding write, KWP2000 service 0x3B, local id 0x9A.** Confirmed in code in kw1281test (`Tester.Kwp2000Diag.cs:454-506`, `:1152-1210`) and ovtsuite (`diag/kwp2000.py:96-111`, `:239-262`). Both were derived from K-line captures; the application layer is the same over TP 2.0.

```
3B 9A <WSC field: 6 bytes> <SW version: 4 ASCII, copied from 1A 9B> 03 <coding: 3 bytes big-endian>
coding 0462426 = 0x070E5A  ->  ... 03 07 0E 5A        positive reply expected: 7B 9A
```
- **WSC field:** 48-bit big-endian. Bits 0-16 are the workshop code, 17-26 the importer, 27-46 the equipment number. Re-send the WSC field read from the module.
- **Session:** `10 89`. kw1281test writes coding in that session without security access, then waits about 3 s while the module re-initialises.
- **Where the current coding sits in the 1A 9B reply**, counting from the `9B` byte:
  - [1..12] part number
  - [13..16] SW version
  - [17] coding type (`03` = short coding)
  - [18..20] coding
  - [21..26] WSC field

  Check [17] = `03` on J502 before any write.
- **Some 2005+ body modules refuse 1A 9B** and use `22 F1 87` / `22 06 00` instead (ovtsuite note). If J502 does that, this write format doesn't apply.

**Login.** Ross-Tech's R8 procedure and two owner reports (2011, 2015) recode address 65 with **no login step**. Ross-Tech only says in general that "some modules" need one. In those repos, a login is written through the same 0x9A record with a flag bit, and security access is a separate service used for adaptation on engine ECUs.

**Not found:** any published TP 2.0 bus capture of a coding write, and any test of this format on J502. The first write on J502 is therefore unverified, which is why it is gated on step 2's read-back check.

Repos, in order of usefulness:
1. **gmenounos/kw1281test (C#):** coding, adaptation, WSC; K-line.
2. **bbear3d/ovtsuite (Python):** the same plus a TP 2.0 link layer for J2534/HEX-CAN.
3. **domnulvlad/KWP1281-VWTP2.0_converter_ESP32:** 1A 9B layout emulation.
4. **DaSonOfPoseidon/OBDCracker:** TP 2.0 on this exact adapter, read-only.
5. **victorwitkamp/PoloCornering:** coding over TP 2.0 with an ELM327.

## Result 2026-12-13: fixed

- Same-coding write `vag-recode-same 29 --expect 0422426 --send`: accepted (7B 9A), read back unchanged. The stored summer IDs were cleared right away.
- Learning drive: all four winter sensors stored within about 13 min (1.000.000.001, 1.000.000.002, 1.000.000.003, 1.000.000.004).
- `vag-clear 29` (14 FF 00) cleared 01521 and 02214; no fault codes afterwards, and the learned IDs stay stored.
- Next wheel change: repeat these three steps.

## Status 2026-12-13 (steps 1 and 2 done, read-only)

TP 2.0 only works with the protocol-B setup (merged into main on 2026-12-13).

- **J502 = TP 2.0 logical id 0x29** (tester TX 0x322). Identity: 420910273, SW 0030, "Reifendruck 3 H05".
- **Coding 0422426**, type 03: 433 MHz, RoW, 2.4 bar front, 2.6 bar rear. This is the backup value for step 4.
- **Fault codes:**
  - 01521 "Sensor for Tire Pressure", status 0xE4. Probably "no signal".
  - 02214 "Tire Pressure Warning: Defective", status 0x60.
- **Groups 3/6/9/12:** four stored sensor IDs, all "Status 00h": 1.000.000.005, 1.000.000.006, 1.000.000.007, 1.000.000.008.
- **Group 15:** empty fifth slot.
- **Group 16:** `0.000.000.000 Status 00h UB. niO 0.00bar`, probably "no sensor currently received".
- **Read conditions:** car stationary, engine running. Parked sensors transmit rarely, so "not received" here is expected and not conclusive.
- **Still open:** whether the four IDs are the winter or the summer sensors. If they are the summer set, the recode-and-drive in steps 4–5 fits. To check: compare with the sensor IDs (tire shop tool), or read group 16 during or right after a drive.
- All values are in the history DB (`module tp20:29`, findings 15–19).

## Plan (each step gated on the one before)

Before starting: engine running or a battery charger connected, ignition on, and nothing else using the adapter port.

1. **Connect (read-only).**
   ```bash
   .venv/bin/audi-service info
   .venv/bin/audi-service vag-scan --range 1F 1F
   .venv/bin/audi-service vag-scan
   ```
   Pass: the gateway (logical id usually 0x1F) and J502 answer. J502's TP 2.0 logical id is unknown; the full sweep finds it.
2. **Diagnose and back up (read-only).** `<ID>` is J502's logical id from step 1.
   ```bash
   .venv/bin/audi-service vag-info <ID>
   .venv/bin/audi-service vag-dtc <ID>
   .venv/bin/audi-service vag-blocks <ID> 1 2 3 4 5 6
   ```
   Save the output, including the current coding, to `docs/backups/`. Interpret it as follows:
   - **No wheel reports anything:** the sensors are not transmitting or are incompatible. That's a tire-shop job, and recoding won't help.
   - **Wheels are received but not learned, or the fault is "not received" after receiving:** recode.
   - **Coding starts with `05` (315 MHz):** frequency mismatch. Discuss before changing anything.
3. **Confirm the write format. Done 2026-12-13.**
   - The format comes from kw1281test's KWP2000 coding write: `3B 9A | WSC field(6) | SW(4) | 03 | coding(3)`, with every byte taken from the module's own `1A 9B` reply.
   - For J502 it is `3B 9A 00 00 00 00 00 00 30 30 33 30 03 06 72 1A`.
   - Implemented in `audi_service/coding.py`, with multi-frame TP 2.0 sending in `tp20.py`.
   - Tested against the simulated module, including refusal, a dropped channel, low voltage, a wrong expected coding, and no confirmation. Tests passed at the time (the suite has grown since).
   - Caveat: the reference code was verified on engine ECUs, not on J502. The module may refuse; if it does, the tool stops and changes nothing.
   - Dry run, which sends nothing:
   ```bash
   .venv/bin/audi-service vag-recode-same 29 --expect 0422426
   ```
4. **Write, only with explicit owner approval.** Engine running, car stationary, nothing else on the adapter.
   ```bash
   .venv/bin/audi-service vag-recode-same 29 --expect 0422426 --send
   ```
   - The command asks you to type `RECODE 0422426` before it sends anything.
   - It sends the identical coding, waits 4 s, reads the identity back, and compares coding, part number and SW.
   - It logs the result in the `action` table.
   - If the module refuses (e.g. `securityAccessDenied`), stop. Don't try logins; use the VCDS fallback.
5. **Learning drive.** Drive at least 10 min above 40 km/h without stop-and-go, then repeat step 2 to verify.

## Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Module rejects the write (wrong format, login needed) | Medium | None. It returns a negative response and nothing changes. | Read-back |
| Wrong coding accepted | Low (same value re-sent) | Tire monitoring broken or false warnings until recoded. Engine, brakes and driving unaffected. | Backup, same-value-only, read-back |
| Connection drop mid-write | Low | A coding write is a single short message, not a firmware flash, so the old or new coding remains. | Stable power, exclusive port |
| Failed login attempts cause a lockout | Low–medium, only if a login is needed | Temporary lockout | No guessing; documented login only |
| New tool unproven on this car | Main risk | Lost time, not damage | Steps 1–2 are read-only and surface problems first |

**Fallback:** VCDS (or any shop with VCDS/ODIS) does the same recode with a proven procedure in about 5 minutes: address 65 → Coding → "Do It!" with the coding unchanged → learning drive.

## Recording

Every car command is recorded in `data/audi_service.sqlite` (see `docs/database.md`). Add observations with
`audi-service note "..." --kind drive --share`, or `--note "..."` on any car command. Findings from this
plan are in the `finding` table (`audi-service finding list`).

## Code involved

- `audi_service/tp20.py`: TP 2.0 transport (channel setup, A0/A1 parameters, ACKs, keep-alive, response-pending)
- `audi_service/kwp.py`: read-only KWP2000 allowlist (`10 89`, `1A 9B`, `18 02 FF 00`, `21 xx`, `3E`). Everything else is refused before reaching the bus.
- CLI commands: `vag-scan`, `vag-info`, `vag-dtc`, `vag-blocks`
- Tests: `tests/test_tp20.py` with a simulated TP 2.0 module (TP 2.0 tests run in both batched and plain-ELM modes, plus serial-level tests in `tests/test_monitor.py`)
