# 09 · Pitfalls, dead ends and open questions

Everything that cost time on this project, with its cause and its fix. The list spans the
adapter and TP 2.0 transport, KWP2000 and the car's modules, TPMS procedure, the tool and its
status page, the shared history DB, research and docs. The last part lists every question still
open or only a hypothesis, and how to settle each one. Sources: DB notes and findings F1–F24,
commit messages, code comments, the plans, the research notes and the drive logs.

## Key facts

- **TP 2.0 on the OBDLink EX works only with this combination:** user CAN protocol B
  (`STFAC ATPBC001 ATSPB`, `ATCAF0 ATV1`), `ATST05` during setup so `A0` follows `D0`
  quickly, `A8` on 0x740 first (closes a stale channel), `ATCRA<rx>` before `A0`, and `ATAT1`.
  Protocol 6 and `ATAT0` break it (clean comparisons). `STCMM1` and `STBC` batching are
  *unproven*: the tests that seemed to show `CAN ERROR` sent the setup as one string the adapter
  rejected with `?` (see `01-adapter-obdlink-stn.md`). The working config uses neither.
- **TP 2.0 destination = logical id, not the VAG address.** On the R8: address 01 → 0x01,
  11 → 0x15, 17 → 0x07, 19 → 0x1F, 65 → 0x29.
- **Bosch MED9.1 rejects `18 02 FF 00`** (subFunctionNotSupported). Use `18 00 FF 00`.
- **The TPMS fix sequence** is same-coding write → learning drive (about 13 min) → clear DTCs.
  The learning drive does not clear the fault codes.
- **Biggest open item:** engine 0x01 group 009 field 1 is *probably* oil level in mm (F14).
  It has not been checked against ground truth. Oil temperature has not been found.
- **Data hygiene debt:** F8 should be refuted. F4/F9/F10/F11/F12 are confirmed by later
  measurements but still say "hypothesis". F17/F20/F22/F23 are flagged shareable but contain
  sensor IDs or the workshop-code bytes.

---

## 1. Adapter and TP 2.0 transport pitfalls

| # | Pitfall / symptom | Cause | Fix / rule | Source |
|---|---|---|---|---|
| A1 | Gateway silent to every channel setup `[dest C0 00 10 00 03 01]` on 0x200 (dest 00–7F), even though OBD on 0x7E0 answers | Adapter in ISO 15765 (`ATSP6`) with `ATCAF0`/`ATCFC0`, `ATCRA2XX`, `STFAP`, and `STPX` for some frames. The gateway never answered in that envelope. | User protocol B: `STFAC`, `ATPBC001`, `ATSPB`, `ATH1`, `ATS0`, `ATCAF0`, `ATCFC0`, `ATV1`, `ATR1`. Found via vag-blocks `tp20.cpp` and a plain-ELM `D0` report on the jazdw-software group. | report; commit c436cfb; `tp20.CONFIG` |
| A2 | Setup frame may go out as DLC 8 | Without `ATV1`, ELM/OBDLink pad to 8 bytes. TP 2.0 setup is DLC 7. | Keep `ATV1`. Check with `ATD1` (prints the DLC) in a manual `raw` test only, because `parse_frames()` does not expect the DLC digit. Was **not** the root cause. | tp20_can.md; plan Task 1 |
| A3 | `STPX` in protocol 6 may prepend an ISO-TP PCI byte (`07 01 C0 ...`) | STPX turns segmentation on (FRPM) | Moot in protocol B (raw, no PCI). Never verified on the wire. | report |
| A4 | `D0` arrives, then `A0` gets no `A1` / NO DATA, or the gateway keeps repeating `D0` | With `ATST32` the setup command waits so long that the channel times out before `A0`. The gateway repeats `D0` until `A0` arrives. | `ATST05` for setup only, then `ATST32`. Send `A0` immediately; avoid extra serial round trips between `D0` and `A0`. | commit c436cfb; `SETUP_ST`/`DATA_ST` |
| A5 | New setups ignored or refused with `D7` after an aborted run | VW gateways allow only one open channel. A leftover one blocks the next. | `Channel.open()` first sends `A8` on 0x740 (`USUAL_TX`) with a short listen. After an abort, wait about 5 s. Always close with `A8`. | commit 04cbe7f; OVMS |
| A6 | `A1` reply on 0x300 never shows up | In protocol B, a cleared `ATCRA` (accept-all) hid it | Set `ATCRA<rx>` (the ECU's id from `D0`) **before** sending `A0` | commit 04cbe7f |
| A7 | ECU ACK timeouts, channel drops | `ATAT0` with a fixed `ATST` gave about 200 ms of waiting per frame, longer than the ECU's ACK timeout | `ATAT1` (adaptive timing) | commit 04cbe7f |
| A8 | `CAN ERROR` as soon as monitoring starts | Blamed on `STCMM1` (ACKing monitor mode, copied from OBDCracker/PoloCornering); the io_log later showed the protocol-B setup in those sessions was sent as one string and rejected with `?`, so the cause is unproven | Not needed: `configure(batch=False)` is the default and works. Re-test cleanly only if speed matters (Q13). | notes 12:04–12:05; commit c436cfb |
| A9 | Batched `<frame>\|STM` setup gets no `D0` | STN `STBC1` batching (same origin) | Batching is opt-in only, and the plain path uses `ATR1` (each sent frame is a short listen window). F8 in the DB still claims these settings are needed. **Refute it.** | notes; F8 |
| A10 | `A3` keepalive makes the ECU drop the channel | An `A3` sent between the ECU's ACK and its answer | Send `A3` only after an idle gap (`KEEPALIVE_IDLE` 0.8 s) or while a response-pending is outstanding | tp20.py docstring and `request()` |
| A11 | Multi-frame send stalls on a plain ELM | The adapter waits ~ATST for a reply after each frame | `ATR0` while sending the 0x2n (no-ACK) frames, `ATR1` for the final 0x1n | commit 675a3db; `_send_unacked` |
| A12 | Reply lost because the ECU closes the channel right after answering | `A8` from the ECU arrives in the same listen as the last data frame | Keep and return a complete message even if `A8` follows. ACK the last frame on the old tx id. | commit 675a3db |
| A13 | Messages longer than 15 frames | Block size 0x0F negotiated in `A0 0F 8A FF 32 FF` | `request()` refuses them. Not needed for KWP reads or `3B 9A`. | tp20.py |
| A14 | Filter matching on the setup reply fails | Reply byte 0 is `00` (the tester), not `dest` | Match on CAN id 0x200+dest, not on byte 0 | tp20_can.md |
| A15 | Gateway answers `CAN ERROR` after the car idled a while | Unknown (bus sleep?). A protocol-6 `0100` seemed to wake it. | Unproven. Retry, or run an OBD `0100` first. See Q11. | memory; notes 12:07 |
| A16 | Garbage or broken replies | Another process (another Claude session) held the serial port | One adapter user: `pgrep -fl audi-service`, check the status page's port holder (lsof), coordinate sessions | note 11:40 |
| A17 | Next run fails after a crash left the adapter in protocol B or monitor mode | Adapter state persists | `Adapter.open()` always sends `ATZ` first | plan Review Focus |
| A18 | K-line 5-baud init: `BUS INIT: ...ERROR`, `ATKW` `1:-- 2:--` | The R8 has no K-line modules (a CAN-diagnostics car). Also, KW1281's per-byte complement handshake is a firmware limit of ELM/STN, and the STN init-address parity defaults to "none" (KW1281 needs odd, KWP2000 even). | Don't use K-line on this car. For K-line cars, use an FTDI KKL cable (kw1281test). | kline_kw1281_stn.md |
| A19 | `10 89` / `1A 9B` / `21 01` / UDS `22 F187` on 0x7E0 get no reply. The UDS sweep 0x700–0x7FF finds nothing. | 0x7E0 carries only legislated OBD. Manufacturer diagnostics go through TP 2.0 via the gateway. | Use TP 2.0. `modules`/`read-did` are for UDS-era cars. | F7 |
| A20 | `ATMA` shows nothing | A gatewayed diagnostic bus is silent until a tester speaks | Not an error | report |
| A21 | Adapter reports ~0 V | Plugged into USB only (desk), or ignition off | `_require_power` (< 6 V). Discovery needs ≥ 11 V, recode ≥ 12 V. | cli.py, discover.py, coding.py |

## 2. KWP2000, module and car pitfalls

| # | Pitfall | Cause | Fix / rule | Source |
|---|---|---|---|---|
| K1 | **Destination byte taken as the VAG address word** (e.g. TPMS "0x65") | TP 2.0 dest is a logical id. A search phrased "tire pressure 0x65 logical address" and the backfill (`vag:65`) carried that assumption. The report also called the cluster "17" and the second engine "11". | Sweep logical ids 00–EF with `vag-scan` and identify modules by `1A 9B` text. R8 map: engine 0x01 + 0x15 (420 910 560 L), cluster 0x07, gateway 0x1F, TPMS 0x29 (420 910 273, "Reifendruck 3 H05", tester TX 0x322). Others answering: 0C, 22, 23, 2C, 2D, 52, 53, 5B. The DB has two J502 module rows (`vag:65` from backfill, `tp20:29` live). | F9, F15; backfill.py |
| K2 | Engine DTC read fails with subFunctionNotSupported | Bosch MED9.1 rejects `18 02 FF 00` | `kwp.read_dtcs` falls back to `18 00 FF 00` | commit 519699f |
| K3 | Coding not parsed for the gateway and engines | Their `1A 9B` coding-type byte is not `03` (long coding) | `ident_fallback()` still shows part/SW/component. `build_same_coding_request` **refuses** when the 03 marker is missing, so no write can be built for these modules. | kwp.py, coding.py |
| K4 | Some 2005+ body modules refuse `1A 9B` | They use `22 F1 87` / `22 06 00` instead (ovtsuite note) | Not seen on J502. If seen, the 3B 9A layout does not apply. | tpms-recode-plan |
| K5 | Text measuring groups look like garbage | J502 groups 3/6/9/12/15/16/17 use formula 0x5F text spread over raw triplets, and some carry trailing junk bytes | `server.group_text()` decodes the ASCII after the first triplet. Keep the raw value. | server.py; tpms timeline |
| K6 | Unknown formulas (0x25, 0x53, 0x15 on J502) | Not in the public table | Always show and store `raw FF AA BB`. Never guess units. | kwp.py; F17 |
| K7 | "Oil temperature" candidate turned out flat | Engine group 011 field 5 stays at 45 °C | Not oil temperature (F14). Keep looking (Q4). | F14 |
| K8 | No oil temperature over OBD | PID 0x5C not supported. 39 PIDs only. | Need KWP groups | lab result |
| K9 | Channel drops in the middle of a long group sweep ("ECU closed the channel" at J502 group 008) | The ECU closes idle or slow channels | Re-open and retry the group. Read one group per session in long sweeps (the drive logger did this). | tpms timeline 2026-12-13 12:29 |
| K10 | Module re-initialises after a coding write | Normal (kw1281test waits ~3 s) | `recode_same` waits 4 s (`settle`), then opens a new channel to read back | coding.py |
| K11 | A write's reply gets lost when the channel drops | Transport, not the write | Read back coding/part/SW. Result `unverified` if no `7B 9A` but the coding is unchanged. | coding.py |
| K12 | **Oil level menu not in the MMI.** The owner's manual describes an oil-level check in the DIS/MMI. | This car's MMI has no oil-level menu. Searches for DIS/FIS/RNS-E alternatives found nothing. | Ground truth must come from elsewhere (Q1) | notes 12:23; searches 12:30 |
| K13 | Oil level read with the engine cold or off | Level depends on state: 65.5 mm with the engine off vs 57–62 mm warming | Compare only at warm idle, level ground, about 2 min idle (owner's manual procedure). The UI states a caveat. | F14; manual p.448 |

## 3. TPMS-specific pitfalls

| # | Pitfall | Cause | Fix | Source |
|---|---|---|---|---|
| T1 | Warning persists after driving more than 10 min above 40 km/h with correct pressures | J502 stores two wheel sets and does not learn a third by driving. It still held the summer IDs. | Same-coding write (`vag-recode-same 29 --expect <coding> --send`), then drive ≥ 10 min above 40 km/h without stop-and-go | F2, F19, F21 |
| T2 | "Tyre pressure: fault" read as a pressure problem | It is the system-fault message (sensors not received or not learned) | Read J502 groups, not the pressure gauge | F1 |
| T3 | "Sensor not received" while stationary is taken as a dead sensor | Parked sensors transmit rarely. Group 16 shows `0.000.000.000 ... niO 0.00bar` when stationary. | Read group 16 while driving. IDs appear within about 30 s. | F20 |
| T4 | Expecting the warning to clear after learning | 01521 and 02214 stay stored after the learning drive | `vag-clear 29` (`14 FF 00`) afterwards. The learned IDs survive. | F23, F24 |
| T5 | Panic after the write: stored IDs read `0.000.000.000` | The same-coding write clears the stored set (learning mode) | Expected. Slots fill one by one during the drive (+4, +4.5, +10, +13 min). | F22, F23 |
| T6 | Fault status bytes change after the write (E4→A4, 60→20) | Probably a "not present now" or "intermittent" flag change. Not decoded. | See Q10 | F22 |
| T7 | Pre-2011 R8 has no TPMS "store" menu; the E492 button does nothing documented | Model generation | Use the diagnostic recode | F3 |
| T8 | Assuming a login is needed (and risking a lockout by guessing) | Generic VCDS "login" lore | J502 accepted `3B 9A` with no login (F22). Never guess logins. | F11, F22 |
| T9 | Programmable aftermarket sensors not recognised | Must be programmed or cloned for the R8 protocol at 433 MHz (needs a handheld TPMS tool, 125 kHz LF) | Tire shop. The adapter cannot program sensors. | F5; tpms-recode-plan |

## 4. Tool, UI and data pitfalls

| # | Pitfall | Cause | Fix / status | Source |
|---|---|---|---|---|
| U1 | Hiding the battery-trace `<svg>` with `el.hidden = true` did nothing | `hidden` is an `HTMLElement` property. `SVGElement` has no `.hidden` property, so the assignment only set a JS property. | `svg.setAttribute("hidden", "")` / `removeAttribute("hidden")`, plus global CSS `[hidden] { display: none !important; }` so component `display` rules cannot override `hidden` | app.js `drawTrace`, app.css line 41 |
| U2 | "Sticky panels" | Mentioned in the session summary. **No trace in the code, docs or git history** (no `position: sticky` anywhere). Cause and fix are not recorded. | If it reappears, check `position: sticky` vs `overflow` on ancestors, and the 1180 px / 760 px breakpoints in DESIGN.md | — |
| U3 | Poll interval never speeds up while a job runs | `setInterval(() => poll(), running ? 1000 : 2000)` evaluates `running` once at page load | Minor. Use a self-rescheduling `setTimeout`. | app.js ~line 551 |
| U4 | Measuring groups missing from the panel | Some sessions stored whole groups (`kwp:block:GGG`), others only fields (`kwp:block:GGG:F`) | `_groups()` joins both. Fields of one read land within milliseconds, so compare `ts[:19]`. | commit 5eaf3ab |
| U5 | Module panel read like a VCDS dump (critique score 20/40) | Generic template: no purpose line, sensor IDs buried among 17 raw rows, writes described by mechanism | Plain name + purpose, a module summary, one Read-now button, closed disclosures | commit 388a6eb; `.impeccable/critique` |
| U6 | Tests or reviewers could fire car commands | `POST /api/run` spawns CLI jobs | Tests monkeypatch `Jobs._run`. Reviewers are told never to POST or click action buttons. The server accepts JSON only (blocks cross-site form posts). | test_ui.py |
| U7 | A developer's `.env` (VIN, port, roles) leaks into tests | `config.apply` reads `./.env` | `tests/conftest.py` sets `AUDI_SERVICE_ENV` to a missing file and clears `AUDI_SERVICE_*` | conftest.py |
| U8 | `.env` not found | `ENV_PATH` is relative to the cwd | Run from the project root or set `AUDI_SERVICE_ENV` | config.py |
| U9 | `status()` uses `tp20:1F` literally for "gateway seen" | Left over from before roles existed | Use `roles["gateway"]` (another car's gateway may differ) | server.py |
| U10 | macOS-only assumptions | `find_port`/`port_state` glob `/dev/cu.usbserial*`, `lsof`, `open` | Linux: `/dev/ttyUSB*` is searched by `find_port`, but not by the UI port state | adapter.py, server.py |
| U11 | `--port` from `.env` silently ignored | The default is used only if the path exists | Auto-detect fallback. Check `audi-service info`. | cli.py |
| U12 | Two sessions writing one DB | Concurrency | WAL + `busy_timeout` 10 s + per-line `io_log` commits. Insert-only rule. `.backup` + `integrity_check` before the day's first writes. `Store` refuses a newer schema. | store.py; plan |
| U13 | Planned `--trace FILE` never built | `io_log` (raw traffic per session in the DB) replaced it | Query `io_log` | store.py |
| U14 | `finding set` changes only the status | By design | F19 still has the title "Open: ..." although it is confirmed. Add a new finding for new evidence. | cli.py |
| U15 | **Shareable findings leak identifiers into exports** | F17, F20, F22, F23 have `shareable=1`, and their bodies contain wheel-sensor IDs. F22 contains the full `3B 9A` request including the workshop-code bytes. `export_shareable` copies bodies verbatim. | Unflag or scrub before the next `db export`. Better: scrub sensor-ID patterns in export. | DB query 2026-12-13 |
| U16 | Car identifiers in the repo history | VIN, serial, sensor IDs, workshop code and home paths had been committed | 2026-12-13 rewrite with `git filter-repo --replace-text` + `--invert-paths logs/`, force-push, backup bundle in `local/`. Old commit hashes in notes and memory are now invalid. | spec/plan privacy |
| U17 | VIN in subagent briefs | Early briefs pasted the full VIN as "context" | Use `<VIN>` / model year + type code | search log |

## 5. Research and documentation pitfalls

| # | Pitfall | Fix |
|---|---|---|
| R1 | Copying adapter settings from projects for other cars (A8/A9) | Treat other projects' STN tweaks as hypotheses. Isolate one variant per car run. |
| R2 | Related-model data presented as R8 fact (A6 4F RDK, B7 RS4 groups) | Label "related model". The RS4 engine 009 lead held; cluster 007 is unverified. |
| R3 | r8talk behind a Tollbit paywall for automated fetches; obdeleven.com 403; SAE J2819 paywalled; forum.obdlink.com yields nothing | Mark snippet-only claims, use other primary sources, respect site terms |
| R4 | Workshop manuals are scans without a text layer | OCR (macOS Vision `VNRecognizeTextRequest`) worked for wiring and location pages. The OCR text has **no** oil-level or measuring-block content. Don't expect R8 display-group tables there. |
| R5 | The formula gist is a garbled secondary copy | Trust only formulas whose behaviour matches the car (0x36, 0x41 so far) |
| R6 | Stale docs contradict the code (see the list below) | Code comments + commit messages + DB findings are the current truth. Fix the docs when you touch them. |

Known stale statements:

- `tp20.py` module docstring still lists `STBC 1`, `STCMM 1` and `ATAT0` as the "fixes". The
  code and its comments say the opposite.
- `docs/tpms-recode-plan.md` "Adapter" section: "likely cause is padding … fixed with ATV1 and
  STCMM 1, not yet tested" and "STN fixes implemented". Superseded by the protocol-B result
  further down the same file. It also mentions "28 tests" and "56 tests"; there are now 91.
- `reports/VAG diagnostics on OBDLink EX.md`: "`kwp.py` decodes only IDs 1, 5, 6 and 7" (now
  also 0x36, 0x41). "`tp20.configure()` issues ATSP6 …" (now protocol B). It uses cluster "17"
  and engine "11" as TP 2.0 dests. It calls gateway 1F "unverified" (now confirmed).
- `docs/superpowers/plans/2026-12-13-tp20-protocol-b-oil.md`: `CONFIG_B` with `ATAT0` (now
  `ATAT1`), `--trace` (replaced by io_log), `logs/` paths (moved to `local/logs/`), and a
  ground-truth step that assumes an MMI oil display (none on this car). Tasks 4–6
  (`vag-sweep`, formula 0x0D/0x13, `oil` command) are not built.
- `backfill.py` names the 7EA responder "likely transmission". The report and the TP 2.0 scan
  point to the second engine ECU (0x15, same part number). See Q6.
- Memory notes cite pre-rewrite commit hashes.

---

## 6. Open questions and unverified hypotheses

| # | Question / hypothesis | Current evidence | Confidence | How to verify |
|---|---|---|---|---|
| Q1 | **Engine 0x01 group 009 field 1 = engine oil level (mm)** (F14) | Formula 0x41 mm. 65.5 mm ignition on/engine off. 57.0 → 58.5 → 62.0 mm while warming (coolant 84 → 93 °C). Matches the B7 RS4 group 009 "Oil level (G266)". | Medium | (a) Read 009 at warm idle on level ground, add a measured 0.5 L, run about 2 min, read again: the value should rise consistently. (b) Compare with a shop VCDS/ODIS reading of 01 group 009 (label text). (c) Log over several days at the same conditions. Then build the planned read-only `oil` command (plan Task 6). |
| Q2 | Field 2 of group 009 (34 → 38 mm) is the warning threshold, or a second level | RS4 shows level + 50 mm threshold. Ours moves slightly. | Low | Log through warm-up and a top-up. A threshold should not respond to oil added. VCDS labels would settle it. |
| Q3 | Field 3 of group 009 is a counter that falls during warm-up | Observed only | Low | Log over a full warm-up and after restarts. Compare with formula 0x36 count semantics. |
| Q4 | **Where is oil temperature?** Engine (G664) and/or cluster (G266) | 011:5 constant 45 °C (not it). There are two sensors per r8talk. | Unknown | Sweep engine 0x01 groups 1–255 cold and warm (the plan's `vag-sweep`). Look for a formula-0x05 field that rises after coolant and lags it. Do the same on cluster 0x07 and engine 0x15. |
| Q5 | Cluster 0x07 group 007 field 1 = "Oil level II" (ml), as on the RS4 | 0x07 groups 1–10 were read once while idling. No conclusion recorded. | Low | Re-read 0x07 groups 1–30 warm. Look for ml (formula 0x36/0x13) or a level-like field. Cross-check with Q1 during a top-up. |
| Q6 | The OBD responder 0x7E2/0x7EA is the second engine ECU (TP 2.0 0x15), not the transmission | Same part number on 0x01 and 0x15. The backfill label says "likely transmission". | Medium | Mode 09 PID 0A (ECU name) on 7E2, or compare the PID sets of 7E8/7EA (both engines report engine PIDs). Read `vag-info 15`. |
| Q7 | The second engine (0x15) carries the same group 009 | Not read | Unknown | `vag-blocks 15 4 9 11` warm |
| Q8 | J502 groups 1/4/7/10/13 and 2/5/8/11/14 (formulas 0x25/0x53), group 17 fields (`0448 0001/0405 0001 …`, last field counts about once a minute), group 20 (formula 0x15) | Raw only | Unknown | Log while driving with known pressure changes (e.g. let 0.3 bar out of one tyre). Correlate per slot. Compare with Ross-Tech/SSP 219 group labels. |
| Q9 | Group 16 status 21h/71h alternation | Observed while driving | Unknown | Correlate with a sensor's transmit mode (rolling vs parked), speed, and which wheel |
| Q10 | DTC status bytes: 01521 0xE4 → 0xA4, 02214 0x60 → 0x20 after the write | `0xE4 & 0x1F = 4` might be "no signal". The top bit may mean "currently present". | Low | Compare with VCDS decodes of the same codes (Ross-Tech wiki), or provoke and clear a known fault |
| Q11 | Gateway sometimes returns `CAN ERROR` after idle; a protocol-6 `0100` "wakes" it | Seen once or twice | Low | Reproduce: idle 10+ min, try setup. Retry once with and once without a preceding `0100`. Note the ignition state. |
| Q12 | Meanings of the `D6`/`D7`/`D8` refusals and the 0x23/0x24 broadcast frames | `D7` seen with a stale channel | — | SAE J2819, or capture a VCDS/ODIS session (Y-cable + CANable, log 0x200–0x7FF) |
| Q13 | Is STN batching usable with another mode (e.g. without STCMM)? | Not needed: the plain path works at about 1 group/s | — | Only if speed matters: test `STBC1` without `STCMM1` in protocol B, one variant per run |
| Q14 | Next wheel change: does J502 re-learn the summer set without a recode? | After the recode the old stored set was cleared; only the winter IDs are stored | Medium (expect "recode needed") | At the next swap: drive first, read groups 3/6/9/12/16. If no learning, run the same three steps (recode, drive, clear). Record both outcomes. |
| Q15 | Winter-sensor brand/model (F13) | 433 MHz, transmitting, Huf/Beru-style valve, no marking | — | Tire shop TPMS tool or rtl_433 (decoder output names the protocol) |
| Q16 | Address-65 coding digit B values other than 2 (rest of world) / 6 (USA), and the antenna digit semantics | Ross-Tech single source (F4); our EU car = 0422426 | Medium | Other owners' codings via shared exports; Ross-Tech label file |
| Q17 | E492 button function on pre-2011 cars (F3) | No report | Low | Press it with the J502 groups being logged; check for a DTC or status change |
| Q18 | Discovery heuristics on other cars (V10 BUJ, other VAG models) | Only tested on this car. Roles fall back to unset. | — | Run `init` on another TP 2.0 car. Check `pick_roles`, especially the oil group (`OIL_GROUPS = (9,)`). |
| Q19 | Live polling of measuring groups in the UI | Undecided (PRODUCT.md) | — | Owner decision |
| Q20 | Status cleanup in the DB | F8 (contradicted by measurement), F4/F9/F10/F11/F12 (confirmed by F16/F15/F22), F19 title | — | With the owner's OK: `finding set --id 8 --status refuted`, `--id 4/9/10/11/12 --status confirmed`. Unflag the shareable findings with identifiers (U15). |

### Hypotheses already settled (don't re-open)

- Coding writes need a login on J502: **no** (F22).
- TP 2.0 is impossible on an ELM/STN adapter: **no** (works in protocol B; F12, F15).
- The winter sensors are dead or on the wrong frequency: **no** (they are received at 2.5–2.85 bar
  and 433 MHz; F19, F21).
- The four stored IDs were the winter set: **no**, they were the summer set (F19).
- K-line is needed for the R8: **no** (CAN-only car; F7).
