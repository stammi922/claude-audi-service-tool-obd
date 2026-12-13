# 05 · Tyre pressure monitoring (TPMS, J502): the winter-wheel warning and how it was fixed

**Summary.** After the owner fitted winter wheels with aftermarket TPMS sensors, the 2008 R8 (type 42) showed "Tyre pressure: fault" with correct pressures. The cause: J502 still had the summer sensor IDs stored. The winter sensors transmitted fine; J502 had simply not learned them.
The fix used this tool over the OBDLink EX on 2026-12-13. It re-sent J502's own coding `0422426` (KWP2000 `3B 9A`), which cleared the stored IDs. A learning drive then stored all four winter IDs within about 13 min. Clearing J502's two fault codes made the dashboard warning go away.
At the next wheel change, repeat the same three steps (section 11). Writes always need the owner's explicit OK.

Confidence tags used below: **[measured]** = read on this car and stored in `data/audi_service.sqlite`; **[code]** = what the repo's code does; **[web]** = forum, wiki or manual source; **[hypothesis]** = our interpretation, not proven. `F<n>` = finding n in the DB `finding` table (`audi-service finding list`).

## Key facts

- The symptom means "sensor not received / not learned", not low pressure. [web, F1]
- J502 is the tyre pressure control module (part `420910273`, SW `0030`, component "Reifendruck 3 H05"). It is VAG address **65**, but its TP 2.0 **logical id is 0x29**, with tester TX CAN id **0x322**. [measured, F15]
- J502 sits on the Comfort CAN behind gateway J533 (`1K0907530L`, logical id 0x1F). It is not on the OBD socket directly. [workshop manual, F6]
- Coding `0422426` (type `03`, short coding) means: 433 MHz antennas, Rest of World, 2.4 bar front, 2.6 bar rear. [measured + web layout, F4, F16]
- Measuring groups 3/6/9/12 are the four stored sensor IDs. Group 15 is an empty fifth slot, group 16 is "the sensor heard right now" with its pressure, and group 17 is a status/counter row. [measured, F17, F20]
- Fault codes on the warning: `01521` status `0xE4` and `02214` status `0x60`. After the recode they read `0xA4` and `0x20`. Learning does not clear them; `14 FF 00` does. [measured, F18, F22–F24]
- J502 stores two wheel sets (per Ross-Tech/owners). A third set is not learned by driving alone; it needs a same-coding recode followed by a drive. [web, F2; confirmed on this car, F21–F23]
- Fix: `vag-recode-same 29 --expect 0422426 --send` → learning drive (all 4 stored after 12.8 min of driving) → `vag-clear 29`. No login was needed. [measured, F22–F24]
- Writing `3B 9A` with the identical coding wipes the stored IDs immediately; the warning stays on until the learning drive is done and the codes are cleared. [measured]

---

## 1. The symptom and what it means

| When (DB note time, UTC as stored) | What |
|---|---|
| 2026-12-12 (approx. 12:00) | Winter wheels fitted with aftermarket TPMS sensors, described as "compatible". |
| 2026-12-12/13 | Drove well over 10 min above 40 km/h without stop-and-go. Warning still on. |
| 2026-12-13 09:05 | Pressures checked at the pump: all at the specified value. Warning persists. |

The warning text was "Tyre pressure: fault / system malfunction". The R8 manual separates this system-fault message from the low-pressure warnings. The fault message covers a sensor missing or incompatible when learning ended, a faulty sensor, or interference. Low pressure shows as the lamp only, or "Reifenpanne!" [web, F1: https://manualesaudi.com/AudiR8/R82015/de_DE/ba/page_00475.htm, https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42)_Tire_Pressure_Monitoring_System]

Because the system was in fault, the question was "received but not learned" versus "not received at all" (wrong frequency, wrong protocol, dead sensor). Group 16 answered this while driving (section 5).

## 2. Hardware: J502, antennas, sensors, bus

| Item | Value | Confidence |
|---|---|---|
| System | Direct-measuring TPMS, Beru/Huf wheel electronics G222–G225 | workshop manual, F6 |
| Antennas | R60 front right, R62 rear right (two antennas, so no per-wheel position) | workshop manual, F6 |
| Module | J502, behind the **left rear parcel shelf** (Coupé), fuse SB2 | workshop manual, F6 (`docs/r8-422-manuals/`: Wiring Diagram No. 9 pdf pp. 108–110; Component locations 804/16, 862/1 pdf pp. 558, 725; Wheels and Tyres 13.11–13.15, 25) |
| Bus | Comfort CAN → gateway J533 → diagnostic CAN on OBD pins 6/14 | workshop manual + measured (reached only through TP 2.0) |
| Button | E492 exists; no report has it doing anything on a 2008 car | web, F3 |

**What does not reach J502 [measured, F7].** At the OBD socket, only generic OBD-II answers directly: engine on 7E0→7E8 and a second ECU on 7EA. UDS on 0x700–0x7FF gets no answer (checked with an accept-all filter), and the K-line is silent. Everything behind the gateway has to go through VW TP 2.0.

## 3. Addressing: logical id 0x29 versus VAG address 65

VCDS calls J502 "address 65". On TP 2.0 the destination byte of the channel setup is a different number, the **logical id**. [web, F9: https://github.com/MartijnD92/PyVCDS, https://github.com/I-CAN-hack/pq-flasher] It was found by sweeping 0x00–0xEF (`audi-service vag-scan`, 2026-12-13 12:11 UTC) [measured, F15]:

```
[0x29] tx 0x322
  Part number: 420910273   SW: 0030
  Component:   Reifendruck 3 H05
  Coding:      0422426  (type 0x03)
```

TP 2.0 setup for J502 [code: `audi_service/tp20.py`]:
- setup on CAN 0x200: `29 C0 00 10 00 03 01` (DLC 7; tester RX = 0x300)
- reply on 0x200+0x29 = 0x229: `xx D0 00 03 22 03 01` → tester transmits on 0x322 and listens on 0x300
- then `A0` parameters, the KWP session `10 89`, and the services below. Close with `A8`.

The working adapter recipe (user protocol B and its quirks) is covered in the TP 2.0 chapter of this handbook. In short: `STFAC ATPBC001 ATSPB … ATV1 ATAT1 ATR1`, `ATST05` for the setup and then `ATST32`, `A8` on 0x740 to close a stale channel, and `ATCRA<rx>` before `A0`. Things that broke it: `STCMM1` gave CAN ERROR, and `STBC` batching gave no `D0`. Note that F8 (written before the car test) claimed STCMM 1 and batching were *needed*. They were not; they break it. [measured]

`audi_service/discover.py` picks the TPMS role by component name (`reifen|rdk|tpms|tyre|tire`) and falls back to id `29`. Setup writes it as `AUDI_SERVICE_TPMS_ID=29` in `.env`. [code]

## 4. Coding 0422426, decoded

Layout `0ABCDEF` (Ross-Tech R8 TPMS page) [web, F4; matches this car, F16]:

| Digit(s) | Value here | Meaning |
|---|---|---|
| A | 4 | Antenna/frequency: 4 = 433 MHz (PR-7K7); 5 = 315 MHz (PR-7K8) |
| B | 2 | Country: 2 = Rest of World; 6 = USA |
| CD | 24 | Front specified pressure, 2.4 bar |
| EF | 26 | Rear specified pressure, 2.6 bar |

A European car should start with `04`. As a 24-bit big-endian value, 0422426 is `0x06721A`, so the coding bytes are `06 72 1A`. [code/arithmetic]

**Where the coding lives** [code: `kwp.parse_ident`, layout from kw1281test/ovtsuite]. In the `1A 9B` reply body (after `5A 9B`):
`[0:12]` part number · `[12:16]` SW version · `[16]` coding type (`03` = short) · `[17:20]` coding · `[20:26]` workshop-code (WSC) field · `[26:]` component text. J502 reports type `03`, so this layout applies. Long-coding modules such as the gateway and the engines do not, and `kwp.ident_fallback` handles those.

## 5. Measuring groups (J502, 0x29)

Read with `vag-blocks 29 <groups>` (KWP `21 <group>`). Groups 1–20 were swept on 2026-12-13 12:28–12:31 UTC, car stationary, engine idling. [measured, F17, F20]

| Group | Content | Notes |
|---|---|---|
| 1, 4, 7, 10, 13 | `25 00 00 · 25 00 C4 · 25 00 00 · 53 00 F0` | Formula 0x25/0x53 status values, not decoded. Unchanged while driving, before and after the fix. |
| 2, 5, 8, 11, 14 | `25 00 00 · 25 00 C4` | Same, not decoded. |
| **3, 6, 9, 12** | Text (formula `5F`): `<sensor ID> Status 00h` | **The four stored (learned) sensor IDs.** `0.000.000.000` = empty slot. Group 3 has three extra triplets (`25 00 AD · 25 00 00 · 25 00 88`). Which slot is which wheel is not known. |
| 15 | `0.000.000.000 Status 00h` | Fifth slot (spare?), always empty. |
| **16** | `<ID> Status 21h UB. iO 2.70bar` | **The sensor heard right now**: ID, status (alternates 21h/71h while driving), `iO` = OK / `niO` = not OK, pressure. Stationary: `0.000.000.000 Status 00h UB. niO 0.00bar`. |
| 17 | `0448 0001 0001 00 00 00 4904` | Status/counter row, meaning unknown (below). |
| 18, 19 | `7F 21 31` requestOutOfRange | Not supported. |
| 20 | `15 14 07 · 15 14 82 · 15 14 05 · 15 14 60` | Formula 0x15 (would be volts by the table, ~0.14/2.6/0.1/1.9 V). Meaning unknown. |

Text groups arrive as formula `5F`. The first triplet is `5F <len> <first char>` and the rest is ASCII, three characters per triplet. [measured, code: `ui/server.group_text`]

**Group 17 behaviour [measured, meaning = hypothesis].** Before the recode: `0448 0001 0001 …`, and field 2 became `0405` while driving. After the recode: `0140 0001/0405/0005 0000 …`. Field 1 changed from `0448` to `0140` and field 3 from `0001` to `0000`. The last field counts up: `4904` at 12:31, `4905` at 12:40, `4912` at 12:58, `4920` at 13:22. That is roughly once a minute at first and slower later. Field 1/3 probably reflect learning state; not proven.

**Group 16 tells you a sensor works without a TPMS tool.** On the first drive, before any write, the first winter sensor appeared about 45 s after logging started (12:39:58). All four were heard, all `iO` [measured, F20, F21]:

| Sensor (fake ID; slot after learning) | Pressure heard, driving | First heard (drive 1) |
|---|---|---|
| 1.000.000.001 (group 3) | 2.70–2.90 bar | 12:39:58 |
| 1.000.000.002 (group 6) | 2.72–2.82 bar | 12:40:11 |
| 1.000.000.003 (group 9) | 2.85–2.87 bar | 12:51:02 |
| 1.000.000.004 (group 12) | 2.47–2.52 bar | 12:49:49 |

The stored slots held four *other* IDs (fake: 1.000.000.005–008), so the stored set was the summer set. [measured, F19] Pressures are warm-tyre values above the 2.4/2.6 cold targets. Which sensor sits on which wheel cannot be told from J502, because there is no wheel position recognition.

Read errors seen: `ECU closed the channel` on group 8 when reading 1–8 in one command (it read fine on its own). The read-only drive log also got this 17 times in ~20 min while driving, and it recovered by reopening. [measured]

## 6. Fault codes

Read with `vag-dtc 29` (KWP `18 02 FF 00`; J502 accepts status group 02, while the engines need the `18 00 FF 00` fallback in `kwp.read_dtcs`). [code, measured]

| Code | Text (Ross-Tech) | Before fix | After recode | After learning | After `vag-clear` |
|---|---|---|---|---|---|
| 01521 | Sensor for Tire Pressure | `0xE4` | `0xA4` | `0xA4` | gone |
| 02214 | Tire Pressure Warning: Defective | `0x60` | `0x20` | `0x20` | gone |

Status bytes [measured values; meaning = hypothesis]. Both codes lost bit `0x40` at the recode (E4→A4, 60→20), so that bit plausibly means "currently present". `0xE4 & 0x1F = 4` would match the usual "004 – no signal/communication" elaboration of 01521. [web: https://wiki.ross-tech.com/wiki/index.php/01521, https://wiki.ross-tech.com/wiki/index.php/02214, https://forum.rs246.com/viewtopic.php?p=914884] Neither decoding is certain. **The codes stayed stored through the whole learning drive (status A4/20, read every ~3 min). Learning does not clear them; `14 FF 00` does.** [measured, F23, F24]

## 7. Why a third wheel set needs a recode

[web, F2] Per Ross-Tech's R8 page and several R8Talk owners, J502 keeps two wheel sets (summer/winter). A new third set does not learn by driving alone. The documented fix is VCDS → 65 → Coding → "Do It!" with the existing coding unchanged, then a drive of at least 10 min above 40 km/h without stop-and-go. Sources: https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42)_Tire_Pressure_Monitoring_System, https://www.r8talk.com/threads/tpms-sensor-help.6922/, https://www.r8talk.com/threads/installed-new-wheels-and-the-tpms-is-not-working.4731/

On this car [measured, F22]: re-sending the same coding **immediately set groups 3/6/9/12 to `0.000.000.000`**, which is learning mode. Group 16 kept receiving the winter sensors. So the recode is effectively the "forget stored IDs, learn on next drive" command.

Login [web, F11]: Ross-Tech's procedure and two owner reports (https://www.r8talk.com/threads/tpms-and-vcd-vag-com.92353/, https://www.r8talk.com/threads/tpms-sensor-adaptation.7701/) contain no login step. One owner reported a password lock. On this car **no login was needed** [measured]: session `10 89`, then `3B 9A` → `7B 9A`.

## 8. The write: how `vag-recode-same` works

KWP2000 service `0x3B` (writeDataByLocalIdentifier), local id `0x9A`, layout from kw1281test (`Tester.Kwp2000Diag.cs`) and ovtsuite (`diag/kwp2000.py`). [web/code, F10] Every byte is copied from a fresh `1A 9B` read in the same session [code: `audi_service/coding.py`]:

```
3B 9A | WSC field (6, from 1A 9B [20:26]) | SW (4, [12:16]) | 03 | coding (3, [17:20])
J502:  3B 9A <WSC×6> 30 30 33 30 03 06 72 1A          ("0030", type 03, 0x06721A = 0422426)
positive reply: 7B 9A
```

(The WSC bytes are the workshop code of whoever coded the module last. Do not publish them.)

Safeguards in `coding.recode_same` [code]:
1. Refuses unless the module reports exactly `--expect` (the coding is never typed in, only confirmed).
2. Without `--send` it only prints the request (dry run).
3. It aborts below 12.0 V, then asks you to type `RECODE 0422426`.
4. It sends the request, waits 4 s (the module re-initialises), reopens the channel and reads `1A 9B` back. Coding, part number and SW must be unchanged.
5. It logs to the `action` table with request/response hex and `approved_by`.
6. Results: `ok`, `refused` (negative response → nothing changed), `unverified` (no 7B 9A but reads back same), `mismatch`.

`kwp.call()` refuses every service except `10 89`, `1A 9B`, `18`, `21`, `3E`. The write and the clear live only in `coding.py`. [code]

Clearing [code: `coding.clear_dtcs`]: shows the stored codes, asks you to type `CLEAR 29`, sends `14 FF 00` (expects `54 FF 00`), reads the codes again and logs `clear_dtc`.

## 9. The procedure that fixed it, with times (2026-12-13, UTC as stored in the DB)

Preconditions: engine idling (13.9–14.1 V), car stationary, nothing else on the serial port (`pgrep -fl audi-service` empty). At 11:40 another Claude session held the port and broke replies: one session per adapter.

| Time | Step | Command / bytes | Result |
|---|---|---|---|
| 12:00–12:11 | Make TP 2.0 work (protocol B) | `raw …`, `vag-info 01` | GO on engine 0x01 |
| 12:11:34 | Find modules | `vag-scan` | J502 at 0x29, tx 0x322 |
| 12:28:35 | Faults | `vag-dtc 29` | 01521 `E4`, 02214 `60` |
| 12:28:47–12:31:45 | Groups 1–20 | `vag-blocks 29 1 … 20` | slots = summer IDs (005–008); group 16 empty (stationary) |
| 12:39:15–12:58:44 | Drive 1, read-only log (groups 1–17 + DTC) | drive logger | All 4 winter sensors heard `iO`, 2.47–2.90 bar; slots unchanged → **diagnosis: received, not learned** (F21) |
| 12:58:50 | Dry run | `vag-recode-same 29 --expect 0422426` | prints `3B 9A … 03 06 72 1A`, nothing sent |
| 12:59:26 → 12:59:46 | **Write** (owner approved) | `vag-recode-same 29 --expect 0422426 --send`, typed `RECODE 0422426` | `7B 9A`; read-back 0422426 / 420910273 / 0030 unchanged; action #1 `ok` |
| 12:59:54–13:00:29 | Post-write check | `vag-dtc 29`, `vag-blocks 29 3 6 9 12 15 16` | slots 3/6/9/12 all `0.000.000.000`; codes `A4`/`20`; group 16 hears 1.000.000.001 at 2.82 bar |
| 13:01:51–13:22:12 | **Learning drive**, read-only log every ~17 s (groups 3 6 9 12 16 17 + DTC every ~3 min) | drive logger | slot 3 filled 13:05:32 (+3.7 min), slot 6 13:06:06 (+4.3), slot 9 13:11:45 (+9.9), slot 12 13:14:39 (+12.8) |
| 13:22:55 → 13:23:06 | **Clear codes** (owner approved) | `vag-clear 29`, typed `CLEAR 29`; `14 FF 00` | `54 FF 00`; re-read: no codes; action #2 `ok` |
| 13:23:11 | Verify | `vag-blocks 29 3 6 9 12` | slots = 1.000.000.001–004 (winter set) |
| 13:42:38 | Owner note | — | **TPMS warning gone from the dashboard** |

Each slot filled between two consecutive log reads (e.g. slot 9 was empty at 13:11:28 and filled at 13:11:45), so the times are accurate to about 17 s. The memory note says "drive ≥10 min above 40 km/h"; actual speeds were not logged.

### Before / after

| | Before (12:28) | Just after write (13:00) | After drive + clear (13:23) |
|---|---|---|---|
| Coding | 0422426 | 0422426 | 0422426 |
| Slots 3/6/9/12 | 1.000.000.005–008 (summer) | all `0.000.000.000` | 1.000.000.001–004 (winter) |
| Group 16 | stationary: nothing (`niO 0.00bar`) | 1.000.000.001 `iO` 2.82 bar | heard sensors `iO` 2.47–2.90 bar |
| Group 17 field 1 | `0448` | `0140` | `0140` |
| Faults | 01521 E4, 02214 60 | 01521 A4, 02214 20 | none |
| Dashboard | warning on | warning on | warning off (13:42) |

## 10. What failed or misled along the way

- **First TP 2.0 attempts got no reply** (protocol 6/ISO 15765 mode, frames padded to 8 bytes). The fix was user protocol B with raw variable-DLC frames. [measured]
- **F8's STN advice was wrong for this car.** `STCMM 1` caused CAN ERROR and `STBC '|STM'` batching gave no `D0`. `docs/tpms-recode-plan.md` still lists them as "implemented fixes". The working `tp20.CONFIG` has neither. [measured, code]
- **Port contention**: two sessions on one adapter produced garbage. [measured]
- **"Not received" while parked is not conclusive.** Parked sensors transmit rarely, and group 16 was empty for the first ~45 s of each drive. [measured]
- **Text groups are partly mis-decoded by `kwp.read_group`.** It applies `FORMULAS` to every triplet, including ASCII continuation triplets of a `5F` text group. Any triplet whose first character is `6` (0x36), `A` (0x41), or a byte 0x01/0x05/0x06/0x07 gets "decoded". Slot 9/12 IDs containing `.068.` were stored as `14382.0 count (raw 36 38 2E)`. The raw bytes are kept in the string, and `ui/server.group_text` re-extracts them, so whole-group reads still decode. [measured, code]
- **UI bug (found while writing this; verified by calling `server.module_detail` read-only on the real DB).** `vag-blocks` stores per-field keys (`kwp:block:003:1…14`). `server._groups` joins those fields **without** passing them through `group_text`. After the 13:23 CLI read, groups 3/6/9/12 come back as raw `raw 5F 28 20 | raw 20 20 20 | …`, `renderTyres`' ID regex finds nothing, and the tyre view would show "0 of 4 sensors learned / empty, learning", even though all four are stored. The drive-logger reads (whole-group keys) decode fine. Fix: apply `group_text` to the joined field text in `_groups`. Not fixed here.

## 11. Repeat at the next wheel change

Applies to any wheel set J502 has not stored (a third set, or new sensors). Need: engine running (≥ 12.0 V, ideally 13.9+), car stationary, nothing else on the port, **the owner's explicit OK for steps 3 and 6**.

```bash
pgrep -fl audi-service                          # must be empty
.venv/bin/audi-service vag-info 29              # expect 420910273 / 0030 / coding 0422426
.venv/bin/audi-service vag-dtc 29
.venv/bin/audi-service vag-blocks 29 3 6 9 12 15 16
# optional: drive a few minutes and read group 16 to confirm each new sensor is heard 'iO'
.venv/bin/audi-service vag-recode-same 29 --expect 0422426          # 1. dry run
.venv/bin/audi-service vag-recode-same 29 --expect 0422426 --send   # 2. write (type RECODE 0422426)
.venv/bin/audi-service vag-blocks 29 3 6 9 12                       #    slots must now read 0.000.000.000
# 3. drive >= 10 min above 40 km/h, no stop-and-go (here: all 4 stored after 12.8 min)
.venv/bin/audi-service vag-blocks 29 3 6 9 12                       # 4. all four slots filled with the new IDs
.venv/bin/audi-service vag-clear 29                                 # 5. type CLEAR 29; then verify
.venv/bin/audi-service vag-dtc 29                                   #    "No fault codes stored."
```

Or use the UI: module 29 → Repair actions. The steps shown there are: re-send coding (dry run first) → drive ~15 min → Read now (4 of 4 learned?) → clear fault codes.

Decision rules:
- **Group 16 never shows a new sensor while driving** → the sensors are not transmitting or are incompatible (frequency/protocol). That is a tyre-shop job; a recode won't help.
- **Sensors heard but slots stay empty after 20+ min** → drive longer at a steady speed; re-read. Then consider the VCDS fallback.
- **Coding is not `0422426`** → stop; the tool refuses anyway. A coding starting with `05` means 315 MHz.
- **Write refused (`7F 3B …`, e.g. securityAccessDenied)** → stop. Do not guess logins. Fallback: VCDS/ODIS at a shop, about 5 min (65 → Coding → Do It! unchanged → drive).

Risk notes [plan doc]: a refused write changes nothing. A coding write is one short message, not a flash, so a dropped connection leaves the old or new (identical) value. The worst plausible case is a broken TPMS until recoded; engine, brakes and driving are unaffected.

## 12. Driver-side menu, the 2011 question, and the E492 button

[web, hypothesis, F3] Pre-mid-2011 R8s (42) have no tyre-pressure menu ("store pressures") in the cluster or MMI. Later cars and the 2015 manual describe MMI functions that a 2008 car lacks (https://www.r8talk.com/threads/oem-tpms.180046/). The E492 button exists, but no report shows it doing anything on a 2008 car. **On this car the owner has no TPMS menu**, so a diagnostic tool is the only way to force relearning. The exact cut-over date is not verified.

## 13. Aftermarket sensors

- Must be **433 MHz** and speak the **Beru protocol** (the R8 system is a revised A6 4F Beru system). [web, F5]
- OE part `4F0907275B/D`, superseded by `7PP907275F`. Huf (Beru's successor) works; Huf aftermarket equivalent `45144000`. [web, F5]
- Programmable sensors (Autel MX etc.) give mixed results on Gen 1 R8s. They must be programmed or cloned for the R8 with a handheld tool (125 kHz LF link). Some owners failed. https://www.r8talk.com/threads/tpms-cloning-and-programming-for-gen-1-and-gen-2-r8.177408/ [web]
- This adapter **cannot** program or clone sensors (no 125 kHz LF). It can only recode J502 and read what J502 hears. [web/plan]
- The winter sensors' brand is unknown (F13, open). Valve: metal clamp-in, hex union nut with collar, grey ribbed Audi-style cap. That is consistent with Huf/Beru but not proof (the "emblem" was a water droplet). [observation]
- The result proves this sensor set works with J502: 433 MHz, compatible protocol, plausible pressures, learned. [measured, F21, F23]

## 14. The UI's tyre view (`audi-service ui`, module 29)

[code: `ui/static/app.js` `renderTyres`, `ui/server.py` `build_commands`, `module_detail`]
- **Read now** on module 29 runs `vag-dtc 29` and `vag-blocks 29 3 6 9 12 15 16`.
- **Wheel sensors** panel shows "N of 4 sensors learned" from groups 3/6/9/12 (regex `\d\.\d{3}\.\d{3}\.\d{3}`; `0.000.000.000` = "empty, learning"). It also notes that "which wheel each sensor sits on is not known" with the age of the read.
- **Last pressure heard** comes from group 16: bar, sensor ID, "reported OK / not OK".
- The target line comes from `TPMS_CODING["0422426"]` = "Target 2.4 bar front · 2.6 bar rear (433 MHz sensors, rest-of-world)".
- Fault code names come from `CODES`: `01521` "Tyre pressure sensor", `02214` "Tyre pressure warning".
- **Repair actions** (module 29 only shows the 4-step list): "Check first (dry run)" → typed `RECODE <coding>` → `vag-recode-same 29 --expect <coding> --send`; "Clear codes" → typed `CLEAR 29` → `vag-clear 29`. The server only builds these argument lists (`build_commands`) and runs the CLI, so the same safeguards and recording apply.
- The "What we found out" panel lists `tpms` findings from the DB.
- Known bug: see section 10 (field-wise reads show 0 of 4 learned).

## 15. Where the evidence is

- DB `data/audi_service.sqlite` (open read-only): module `tp20:29` (module id 16). Sessions 45–66. `action` rows 1 (coding_write, `7B9A`) and 2 (clear_dtc, `54FF00`). `dtc_read`/`dtc` with status per read. Findings 1–13 and 15–24.
- Useful queries:
  ```sql
  SELECT ts, key, value_text FROM reading WHERE module_id=16 AND key IN ('kwp:block:003','kwp:block:016') ORDER BY ts;
  SELECT r.ts, d.code, d.status FROM dtc_read r LEFT JOIN dtc d ON d.dtc_read_id=r.id WHERE r.module_id=16 ORDER BY r.ts;
  SELECT ts, kind, before, after, result, response_hex FROM action;
  ```
- `docs/tpms-recode-plan.md` (scrubbed); `local/logs/2026-12-13-task3-vag-scan.txt` (scan).
- Code: `audi_service/coding.py`, `kwp.py`, `tp20.py`, `discover.py`, `ui/server.py`, `ui/static/app.js`; tests `tests/test_coding.py`, `tests/test_tp20.py`, `tests/test_ui.py`.
