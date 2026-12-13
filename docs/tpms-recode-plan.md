# TPMS warning on the R8 after the winter-wheel swap: findings and plan

Status as of 2026-12-13. Nothing has been written to the car yet.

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
- The first TP 2.0 attempts got no reply. The likely cause is that frames were padded to 8 bytes. Fixed in code with `ATV1` and `STCMM 1`, but **not yet tested on the car**.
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
3. **Confirm the write format.** Establish it from a reliable source or a captured VCDS session, then test it against the simulated module in `tests/`. The tool may only re-send the exact coding read in step 2; no hand-entered values.
4. **Write, only with explicit owner approval.** Send the identical coding, then read it back and compare with the backup.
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

## Code involved

- `audi_service/tp20.py`: TP 2.0 transport (channel setup, A0/A1 parameters, ACKs, keep-alive, response-pending)
- `audi_service/kwp.py`: read-only KWP2000 allowlist (`10 89`, `1A 9B`, `18 02 FF 00`, `21 xx`, `3E`). Everything else is refused before reaching the bus.
- CLI commands: `vag-scan`, `vag-info`, `vag-dtc`, `vag-blocks`
- Tests: `tests/test_tp20.py` with a simulated TP 2.0 module (15 tests pass in total)
