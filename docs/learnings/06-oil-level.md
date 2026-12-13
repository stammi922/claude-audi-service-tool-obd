# 06 · Engine oil level: what we can read, and what is still unproven

**Summary.** This 2008 R8 4.2 has no oil-level menu in its MMI/RNS-E, so the owner cannot see the level electronically. The search ended at **engine ECU 0x01, measuring group 009, field 1**: formula `0x41` = `0.01·a·(b−127)` mm. It read 65.5 mm with the engine off and rose from 57.0 to 62.0 mm while idling as the coolant went from 84 to 93 °C. That matches the B7 RS4 4.2 pattern, where engine group 009 is "Oil level (G266)" in mm.
It is **still a hypothesis**. It has not been compared with a dipstick or workshop reading, and min/max are unknown. The tool reads it today (UI "Read now" on the engine runs groups 4, 9 and 11) and shows it with a caveat. Oil temperature was not found.

Confidence tags: **[measured]** = read on this car (DB `data/audi_service.sqlite` or `local/logs/`); **[code]** = repo code; **[web]** = forum, wiki or manual; **[hypothesis]** = our interpretation. `F<n>` = DB finding n.

## Key facts

- No oil menu in the car's MMI/RNS-E. Generic OBD-II has no oil PID (39 PIDs, no `0x5C`). [measured]
- Oil-level candidate: engine **logical id 0x01** (part `420910560L`, "4.2L V8HDZ/4V FS"), **group 009 field 1**, formula **0x41 → mm**. [measured + web formula, F14 = hypothesis]
- Readings: **65.5 mm** ignition on/engine off (12:03); **57.0 → 58.5 → 62.0 mm** idling (12:20 → 12:21 → 12:25 UTC) with coolant **84 → 86 → 93 °C**. [measured]
- Field 2 is also mm (34.0 off; 35.5 → 36.0 → 38.0 idling). Field 3 is a count that falls during warm-up (15228 → 14428 → 6388). Field 4 is 0 when off and 28 when running. [measured; meaning = hypothesis]
- Cluster 0x07 has no group 007 or 009 (requestOutOfRange), so the RS4's "Oil level II (ml)" cluster group does not exist here. [measured]
- Engine group 011 field 5 is a constant 45 °C through warm-up, so it is **probably not oil temperature**. [measured, hypothesis]
- The level changes with temperature. **Compare only readings taken at the same coolant temperature**, warm idle, level ground. [measured trend + web procedure]
- Not verified: dipstick/workshop comparison, min/max marks, whether field 2 is a threshold. [open]

---

## 1. Why it mattered

The owner wanted to check the oil level of a dry-sump V8 without a workshop. Later R8 manuals describe "Servicing & checks > Oil level" in the infotainment, read after ~2 min idle on level ground (https://www.instruccionesaudi.com/R8/en_GB/ba/page_00448.htm; model years not stated, the MMI wording suggests later cars). **This car's MMI/RNS-E has no such menu** [owner observation, DB notes 39–41]. An Audi TSB says R8 customers can check the level only via the MMI (https://static.nhtsa.gov/odi/tsbs/2018/MC-10138342-9999.pdf). Another bulletin limits R8 oil-consumption measurement to certified technicians (https://static.nhtsa.gov/odi/tsbs/2015/MC-10120687-9999.pdf). [web] Workshops use service dipstick T40178 → T40178-B/A for the R8 (https://static.nhtsa.gov/odi/tsbs/2019/MC-10157234-9999.pdf). [web]

So the goal became: read the oil-level sensor's value over diagnostics.

## 2. Hardware background [web]

- **G266**, part `420 907 660`: combined oil level + temperature sensor in the dry-sump oil tank. It measures thermally: it heats an element and times the cool-down, and a longer cool-down means lower oil. On related platforms it is wired to the **instrument cluster** (DTC 00562 describes G266 ↔ dash panel insert). (https://forum.rs246.com/viewtopic.php?t=123049, https://www.volkswagenforum.co.uk/threads/oil-temp-level-temp-sensor-fault-00562-with-video-and-vcds-diagnostics.33992/)
- **G664**: oil temperature at the oil-filter housing, feeding the engine ECUs. An R8 forum claim says engine and cluster each show their own oil temperature (https://www.r8talk.com/threads/r8-v8-oil-temp-question.180817/, search snippet only, because r8talk redirects to a paywall).
- Two MED9.1 engine ECUs (VCDS addresses 01 and 11). On this car they answer TP 2.0 logical ids **0x01** and **0x15**, both `420910560L`. [measured]

## 3. Where we searched

| Place | Result | Confidence |
|---|---|---|
| Generic OBD-II (7E0/7E2) | 39 PIDs, no oil temp PID `0x5C`, no oil level | measured |
| MMI / RNS-E menus | No oil-level menu on this car | owner |
| DIS / FIS in the cluster; FIS-Control-type add-ons; RNS-E text injection | Web searches 2026-12-13 12:30–12:31 (R8 DIS oil temperature/level, FIS-Control compatibility, RNS-E/cluster CAN ids 0x261/0x363). Nothing found that gives a 2008 R8 an oil-level display path; not pursued. | web, inconclusive |
| Cluster **0x07** groups 001–010 | 007 and 009 **requestOutOfRange**. No mm/ml field. Cluster identity unreadable ("ECU closed the channel"). | measured (`local/logs/2026-12-13-task4-cluster07.txt`) |
| Engine **0x01** groups 001–012 | **Group 009 has two mm fields (formula 0x41)**. Group 012 timed out. | measured (`local/logs/2026-12-13-task4-engine01.txt`) |
| Engine **0x15** | Fault codes only (none stored). **Measuring groups not read.** | measured |
| Fault codes 01 / 15 / 07 | None stored. 01 and 15 reject `18 02 FF 00` (subFunctionNotSupported) and need `18 00 FF 00`. | measured (`local/logs/2026-12-13-dtc.txt`) |
| Web: R8 measuring-block maps | None public. The BYH label file (`079-910-560-BYH.clb`) content is not public. | web |
| Web: B7 RS4 4.2 FSI (sibling MED9.1) | Engine group 009 = "Oil Level (G266)" mm + "Warning Threshold" 50.0 mm; cluster group 007 = "Oil level II" ml | web (see §6) |

## 4. How group 009 is read (bytes)

Engine 0x01, user protocol B (see the TP 2.0 chapter). From `local/logs/2026-12-13-task1-retest.txt`, step 3g, ignition on, engine off [measured]:

```
setup   0x200: 01 C0 00 10 00 03 01      reply 0x201: 00 D0 00 03 40 07 01  -> tester TX 0x740, RX 0x300
> A00F8AFF4AFF            300 A1 0F 8A FF 4A FF
> 10 00 02 10 89          300 B1 ; 300 10 00 02 50 89             (session 10 89 -> 50 89)
> 11 00 02 21 09          300 B2
                          300 21 00 1A 61 09 41 83 B1             (len 0x1A = 26 = 61 09 + 8 triplets)
                          300 22 41 44 B1 36 00 00 36
                          300 23 00 00 25 00 00 25 00
                          300 14 00 25 00 00 25 00 88             (last frame 1x -> ACK B4)
```

Group 009 = 8 triplets `[formula, a, b]`: `41 83 B1 | 41 44 B1 | 36 00 00 | 36 00 00 | 25 00 00 | 25 00 00 | 25 00 00 | 25 00 88`.

Formula table: community KWP1281/KWP2000 table (https://gist.github.com/mnaberez/453fb349a9a46283ac4f789181b792ac, copied from Nefarious Motorsports; secondary and partly garbled) [web]:
- `0x41`: `0.01·a·(b−127)` mm. With b = 0xB1 = 177, (b−127) = 50, so **value = a × 0.5 mm**.
- `0x36`: `a·256 + b` count.
- `0x05`: `a·(b−100)·0.1` °C. `0x01`: `0.2·a·b` rpm.

These are in `kwp.FORMULAS` with the comment "seen on the R8 engine, group 009 … Unit meaning there (oil level?) still unverified". Unknown formulas are always printed `raw ff aa bb`. [code]

## 5. All readings

DB `reading` rows for module `tp20:01` (module id 4), keys `kwp:block:009:F`, `kwp:block:004:3`, `kwp:block:011:2`, plus the engine-off log. Times are UTC as stored. [measured]

| Time | Session | State | 009:1 (mm) | 009:2 (mm) | 009:3 (count) | 009:4 | Coolant | Raw 009:1 / 009:2 |
|---|---|---|---|---|---|---|---|---|
| 12:03 | log only | ignition on, engine off | **65.5** | 34.0 | 0 | 0 | — | `41 83 B1` / `41 44 B1` |
| 12:20:42 | 34 | idling ~12 min | **57.0** | 35.5 | 15228 | 28 | 84 °C (004:3) | `41 72 B1` / `41 47 B1` |
| 12:21:40 | 36 | idling | **58.5** | 36.0 | 14428 | 28 | 86 °C (011:2) | `41 75 B1` / `41 48 B1` |
| 12:25:21 | 42 | idling ~25 min | **62.0** | 38.0 | 6388 | 28 | 93 °C (004:3) | `41 7C B1` / `41 4C B1` |

Fields 5–8 were constant: `25 00 00 ×3`, `25 00 88`. The 12:20 row has no `value_num` in the DB because the `0x41` formula was added to the code after that read, so it is stored raw only. The 12:03 row exists only in the log file.

Rough rate: +5 mm over +9 °C coolant (≈ 0.55 mm/°C) in this one warm-up. This is one data set, not a calibration.

### Other fields read alongside [measured; meanings = hypothesis]

| Group:field | Values | Likely meaning |
|---|---|---|
| 004:1, 011:1 | 720–760 rpm | Engine speed (formula 0x01) |
| 004:2 | `15 5E 95`/`94` → 14.0 V by formula 0x15 | Supply voltage (the adapter read 13.9–14.1 V) |
| **004:3**, 004:5, 011:2, 001:2, 003:5, 007:3 | 84 → 86 → 93 °C | **Coolant temperature** (tracks warm-up). The UI uses 004:3 or 011:2. |
| 004:4, 011:3, 006:3, 007:7 | 24 → 27 °C | Probably intake air temperature |
| 007:6 | 3.0 °C | Probably ambient (the cluster showed 3–4 °C in 002:4 and 004:3) |
| **011:5** | **45.0 °C constant** (`05 0A 91`) while coolant went 84 → 93 | **Probably not oil temperature**: oil would rise during warm-up. Could be a substitute/default value. |
| 011:7 | 0.0 km/h | Vehicle speed |
| cluster 003:1 | 85.0 °C at 12:21 (coolant 84–86 then) | Coolant, or the cluster's G266 tank-oil temperature. **Unverified, worth a trend read.** |

No oil-temperature field was identified (F14).

## 6. The B7 RS4 4.2 analogy [web]

- RS4 engine (01) group 009 "General (Oil Level && Fuel Consumption)": "Oil Level (G266)" = 38.0 mm, "Oil Level (G266) Warning Threshold" = 50.0 mm (https://forum.rs246.com/viewtopic.php?t=133810).
- RS4: engine 009 field 1 read 77.5 mm after topping up. Cluster (17) group 007 field 1 "Oil level II" read 2540 ml and appears to cap at a maximum (https://forum.rs246.com/viewtopic.php?t=122426).
- Same MED9.1 generation of the 4.2 FSI, but a different label family (R8 `079-910-560-BYH`). The group layout could differ. On the R8 the group number and the mm unit match; the cluster group does not exist.

What matches: group 009, field 1 in mm, a second mm field beside it, values in the RS4's 38–77 mm range. What does not match: our field 2 moves with temperature (34 → 38 mm), so it is probably not a fixed warning threshold like the RS4's 50.0 mm. It may be a second level value or a temperature-dependent threshold. [hypothesis]

## 7. Interpreting the trend [hypothesis]

- **Engine off higher (65.5) than idling (57–62).** That fits a dry sump: with the engine stopped, oil drains back into the tank, and while running part of it is in the engine. It also fits G266's thermal method being unreliable when cold or stopped. The 2026-12-13 decision note calls the engine-off value "not a valid level reading".
- **Rising while warming (57 → 62 mm).** Oil expands and drains back faster when hot. Audi's procedure reads at warm idle: the owner's manual says idle ~2 min on level ground; the 2015 maintenance summary says oil at about 100–110 °C, idle ~2 min, wait ~2 min after switch-off (https://www.manualslib.com/manual/2516703/Audi-R8-2015.html?page=59, not fetched directly). Forum variants say 1–10 min.
- **Field 3 count falling (15228 → 6388)** could be a measurement-cycle timer or the G266 cool-down time. That fits the sensor principle, but this is a guess.

## 8. How to measure correctly

1. Level ground, engine warm. Wait until coolant is stable at operating temperature (≥ 90 °C; oil reaches ~90 °C only after 10+ miles of driving per an owner report), then idle about 2 min.
2. Read groups 004, 009 and 011 **in the same session**, so each level has a coolant value next to it.
3. Compare readings only at the **same coolant temperature** (±1–2 °C), ideally also after the same idle time.
4. Engine-off and cold readings are not comparable to warm-idle ones.

```bash
pgrep -fl audi-service          # nothing else on the port
.venv/bin/audi-service vag-blocks 01 4 9 11 --note "oil: warm idle, level ground, N min idle"
```

## 9. What the tool does now

- **Setup/discovery** (`audi_service/discover.py`) [code]: after the module sweep, `_oil_group` opens engine `01` and reads `OIL_GROUPS = (9,)`. If field 1's unit is `mm`, it writes `AUDI_SERVICE_OIL_GROUP=9` to `.env`. Engines are 01 plus any id with the same part number (here `01,15`). The module docstring states the 009 field 1 mapping more firmly than the evidence supports.
- **CLI**: no dedicated `oil` command yet (plan Task 6 not done; `docs/oil-fields.md` not created). Use `vag-blocks 01 4 9 11`. Readings are stored as `kwp:block:009:1` etc. with `value_num`, `unit='mm'` and the raw triplet in the text.
- **UI refresh** (`ui/server.build_commands`) [code]: for the first engine with an oil group, "Read now" runs `vag-info 01`, `vag-dtc 01`, `vag-blocks 01 4 9 11`. Button hint: "Reads identity, fault codes and the oil level. Engine running."
- **UI data** (`ui/server._oil`) [code]: every `kwp:block:009:1` reading with a numeric value, paired with field 2 from the same second and with the coolant (`004:3` or `011:2`) nearest in time in the same session. Today it returns the 58.5 mm (86 °C) and 62.0 mm (93 °C) reads. The raw-only 57.0 and the log-only 65.5 are not shown.
- **UI panel** (`app.js renderOil`, shown only on the first engine when `oil_group` is set) [code]:
  - the latest value in mm, its age and "engine idling, coolant N °C";
  - a table of the last 6 reads (time, level, coolant);
  - the caveat: "Most likely the oil level sensor, in millimetres. Not yet checked against the dipstick, and the car has no oil menu to compare with. The value rises as the engine warms up, so compare readings taken at the same coolant temperature."
  - The "What we found out" list shows `oil` findings (F14).

## 10. What failed or misled

- The research expected the oil level in the **cluster** (G266 wired to the cluster, RS4 cluster group 007). On this car the cluster has no group 007 or 009. The engine reports the mm values. [measured vs web]
- The research guessed formula 13 (`0x0D`, mm), 65 (`0x41`, mm) or 54 (`0x36`, ml count) for the level. The report rated `0x0D` most likely. The car uses **`0x41`**. [measured]
- `discover.py` and the UI's "engine idling" wording assume the engine is running. An engine-off read gives a plausible-looking but different number (65.5 mm). [measured]
- The memory note says 009 field 1 read "57–62 idling". The 65.5 engine-off value is not a contradiction; it is a different state.

## 11. Still unverified / next steps

1. **Ground truth.** Have a workshop with VCDS/ODIS read engine 01 group 009. The label file names the fields and confirms "oil level" and the unit. Alternatively, have them check with the T40178-B service dipstick, and compare with our value at the same coolant temperature.
2. **Top-up test.** Read 009 at warm idle, add a measured 0.5 L (only if the level allows), read again at the same coolant temperature. One known volume gives mm per litre.
3. **Min/max.** Unknown. The RS4 had a 50 mm "warning threshold" field. Check whether our field 2 behaves like a threshold (does it stay put at a fixed temperature?).
4. **Engine 0x15 group 009.** Read it to see whether the second ECU reports the same value.
5. **Repeatability.** Collect several warm-idle reads at about 90 °C coolant on different days, then decide whether the value is stable enough for an `oil` command (plan Task 6: `oil.py`, "valid only at warm idle" caveat, `docs/oil-fields.md` with the evidence).
6. **Oil temperature.** Trend cluster 003:1 against engine coolant during warm-up (does it lag or differ?). Sweep the engine groups above 012 for a formula 0x05 field that differs from coolant.
7. Promote F14 from hypothesis only after step 1 or 2.

## 12. Evidence

- `local/logs/2026-12-13-task1-retest.txt` (engine-off bytes, decision), `…-task4-engine01.txt`, `…-task4-cluster07.txt`, `…-dtc.txt`.
- DB sessions 34, 36, 42 (engine), 35 (cluster), 37–41 (fault codes); notes 39–41, 44; finding 14.
  ```sql
  SELECT ts, key, value_num, unit, value_text FROM reading
   WHERE module_id = (SELECT id FROM module WHERE locator='tp20:01')
     AND key IN ('kwp:block:009:1','kwp:block:009:2','kwp:block:004:3','kwp:block:011:2','kwp:block:011:5')
   ORDER BY ts;
  ```
- `research_notes/VAG diagnostics on OBDLink EX/r8_transport_oil_blocks.md` (sensors, RS4, formula table), `reports/VAG diagnostics on OBDLink EX.md`, `docs/superpowers/plans/2026-12-13-tp20-protocol-b-oil.md` (Tasks 4–6).
