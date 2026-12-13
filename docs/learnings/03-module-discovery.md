# 03 — Module discovery: finding and identifying the R8's control modules

**Summary.** On the 2008 Audi R8 (type 42) only the two engine ECUs answer directly on the OBD socket, and only for generic OBD-II. Everything else sits behind the CAN gateway J533 and is reached with VW TP 2.0 + KWP2000. Modules are found by opening a TP 2.0 channel to every logical id 00–EF (one try each), then reading identity with KWP `1A 9B`. On 2026-12-13 this found 20 modules in 8 min 44 s. 11 of them returned a parseable short-coding identity; 4 returned a long-coding identity (type `0x10`); 5 gave no identity the tool could parse. `audi-service init` (`audi_service/discover.py`) automates the sweep and writes each module's role to `.env`.

Confidence tags used below: **[measured]** = seen on this car (history DB / `local/logs`), **[code]** = what the code does, **[web]** = public sources, **[hypothesis]** = our inference, not verified. `Fn` = finding n in the history DB `finding` table (copy in the learnings scratch `findings.md`).

## Key facts

- The TP 2.0 destination byte is a **logical id**, not the VAG address you know from VCDS. On this car: gateway `1F` (VCDS 19), engine `01` and `15` (VCDS 01/11), cluster `07` (VCDS 17), tire pressure J502 `29` (VCDS 65). [measured; F9, F15]
- Discovery only works in adapter **user protocol B** (raw 11-bit CAN, 500 k, variable DLC, `ATV1`). In ATSP6 the gateway never answered. [measured; code `tp20.CONFIG`]
- A hit is a `D0` reply on CAN id `0x200 + dest`. Its bytes 4–5 give the CAN id the tester must transmit on (for example `0x740` for engine 01, `0x322` for J502). [measured]
- Sweep timing: about 2.2 s per silent id and 5–10 s per hit. The full sweep is about 9 min. `retries=0`, a 0.3 s listen window, and `ATST05` during setup. [measured io_log session 33; code]
- Identity record `1A 9B` → `5A 9B` + 46 bytes: `part(12) | SW(4) | coding type(1) | coding(3) | workshop field(6) | component text(20)`. Coding is parsed only when the type byte is `03` (short coding). [measured + code `kwp.parse_ident`]
- Long-coding modules (gateway, engines, comfort module) carry type `0x10` and `00 00 00` in the coding slot. The tool shows part, SW and text via `kwp.ident_fallback` and **cannot read or write their coding**. [measured + code]
- Five modules answered setup but gave no identity. On at least four of them the reply was lost to a **TP 2.0 length word with bit 15 set** (`0x8030` and similar), which the transport reads as a 32 KB message. [measured io_log; the meaning of bit 15 is a hypothesis]
- No UDS anywhere on 0x700–0x7FF and no K-line. Generic OBD-II answers on 7E0→7E8 and 7E2→7EA. [measured; F7]
- `init` writes `AUDI_SERVICE_GATEWAY_ID=1F`, `TPMS_ID=29`, `ENGINE_IDS=01,15`, `CLUSTER_ID=07` and `OIL_GROUP=9` for this car, by heuristics that are R8-shaped (see the end of this chapter for other cars). [code + tests]

---

## 1. Why a sweep at all: what the OBD socket shows

| Probe | Result on this R8 | Source |
|---|---|---|
| Generic OBD-II, auto protocol (`ATSP0`, `0100`) | ISO 15765-4 CAN 11/500. Engine 7E0→7E8 plus a second ECU 7E2→7EA. 39 PIDs, no 0x5C (oil temp). | [measured] sessions 3, 4; report §Summary |
| UDS `modules` sweep 0x700–0x7FF (`22 F1 87`), default filter and accept-all | 0 modules | [measured] session 4, readings `uds:scan_count*` |
| ISO-TP on 7E0 with `22 F187`, `10 89`, `1A 9B`, `21 01` | no reply | [measured] report line 10 |
| K-line 5-baud init on 01/17/19, ATSP3/ATSP5 | `BUS INIT: ERROR` | [measured] session 4 |
| Passive monitor `ATMA` with ignition on | bus silent | [measured] session 4 |
| First TP 2.0 attempt in ATSP6, using VAG addresses `01 02 03 08 17 19 46 65` as dest bytes | no reply (frames padded to DLC 8, and wrong ids) | [measured] session 4 reading `tp20:setup_no_reply` |

Ross-Tech classes the 2007+ R8 (42) as a CAN-diagnostics car with a 1K0 907 530 (PQ35-family) gateway at address 19 [web: ross-tech.com/vcds/canbus.php, wiki "Audi_R8_(42)"]. PQ35-family cars do manufacturer diagnostics as KWP2000 over TP 2.0. That was an inference until it worked here [measured].

The second OBD-II responder on 7EA is recorded in the DB as module `can:7E2` with the name "likely transmission". The research report argues it is the second MED9.1 engine ECU (one per cylinder bank) [hypothesis, contradicts the DB name; unresolved].

## 2. The TP 2.0 sweep

### 2.1 Adapter setup (once per process)

`tp20.configure(a)` sends, ignoring `?` replies [code]:

```
STFAC ATPBC001 ATSPB ATH1 ATS0 ATCAF0 ATCFC0 ATV1 ATAT1 ATR1 ATST32
```

- `ATPBC001` + `ATSPB`: user protocol B = 11-bit, 500 kbit/s, raw CAN. In ATSP6 the gateway never answered channel setup [measured, comment in `tp20.py`].
- `ATV1`: variable DLC. Without it the 7-byte setup frame goes out padded to 8 bytes [web: OBDLink FRPM; F8].
- `ATCAF0`, `ATCFC0`: no ISO-TP formatting or flow control. TP 2.0 frames are raw.
- Batching (`STCMM1` + `STBC1`, `<frame>|STM`) is **off by default**. On this car `STCMM1` caused `CAN ERROR`, and batched setup got no `D0` [measured sessions 15, 17–19; F8 stays a hypothesis for other cars]. `tests/test_tp20.py::test_default_config_has_no_stcmm_or_batching` pins this.

### 2.2 What one probe sends (`Channel.open(retries=0)`)

Exact sequence for one logical id, copied from io_log session 33 (dest `01`) [measured]:

```
ATCRA            -> OK          clear receive filter
ATSH740          -> OK
A8               -> NO DATA     close any stale channel (gateway allows only one)
ATCRA201         -> OK          accept only 0x200+dest
ATST05           -> OK          short receive timeout (5 x 4 ms) for setup only
ATSH200          -> OK
01C00010000301   -> 201 00 D0 00 03 40 07 01      <- the hit
ATST32           -> OK          back to 200 ms
ATCRA300 / ATSH740
A00F8AFF32FF     -> 300 A1 0F 8A FF 4A FF          parameters accepted (A1)
ATCRA300
```

Setup frame: `[dest, C0, 00, 10, 00, 03, 01]`: opcode C0, tester RX 0x000 marked invalid (`10`), "please transmit to me on 0x300" (`00 03`), application type 01 [web: jazdw.net/tp20; code].

Reply `201 | 00 D0 00 03 40 07 01`:

| Byte | Value | Meaning |
|---|---|---|
| 0 | `00` | tester's logical address (not dest; a payload filter must not expect dest here) |
| 1 | `D0` | positive (`D6`, `D7`, `D8` = refused; the tool raises `channel refused`) |
| 2–3 | `00 03` | the ECU will transmit on 0x300 |
| 4–5 | `40 07` | **tester must transmit on 0x740** (`byte4 | byte5<<8`, masked to 11 bits) |
| 6 | `01` | application type |

Then `A0 0F 8A FF 32 FF` (block size 16, ACK timeout 100 ms, inter-frame gap 5 ms). The ECU answers `A1 0F 8A FF 4A FF`. The modules here answer `4A` (or `54` for cluster 07) for the gap even though we ask for `32` [measured].

A silent id produces `NO DATA` after the setup frame. `open()` raises `TP20Error("no reply to channel setup …")` and the sweep moves on. **retries=0** in the sweep; `Channel.open` defaults to 2 retries elsewhere, and `_oil_group` uses 1.

### 2.3 Timing

- Every adapter command costs about **0.2 s** round trip in this setup (io_log timestamps step 0.20–0.21 s) [measured].
- A silent id needs about 9 commands plus 0.2–0.4 s listen windows, so **about 2.2 s**. 240 ids came to **8 min 44 s** (session 33, 12:11:34 → 12:20:18, 4466 io_log lines) [measured].
- A hit adds `10 89`, `1A 9B`, ACKs and `A8`. That is 5–10 s, longer when the identity times out (5 s request timeout).
- `discover.run` warns "This takes a few minutes". `--range LO HI` narrows it, e.g. `audi-service vag-scan --range 29 29` for a 2 s check of one id.

### 2.4 Why the setup timeout is short (what failed first)

From `local/logs/2026-12-13-task1-retest.txt` and sessions 5–32 [measured]:

| Attempt | Result | Lesson |
|---|---|---|
| ATST32 (200 ms) during setup | Gateway repeated `D0` ~11 times; `A0` arrived too late; `NO DATA` | Setup with `ATST05`, then go back to `ATST32` |
| Wide filter `ATCF200/ATCM600` + `STPX` | `NO DATA` | Keep `ATCRA201` for the setup |
| `ATCRA` cleared before `A0` | A1 reply hidden (`no A1 reply to parameter request`) | Narrow the filter to the ECU id (0x300) before `A0` |
| `STCMM1` | `CAN ERROR` | Leave monitor mode at default |
| `STBC1` + `frame|STM` | no `D0` | Batching off |
| ATAT0 | `ECU closed the channel` | `ATAT1` (session 32 was the first good `vag-info 01`) |
| Setup right after an aborted run | `D7` refused | Send `A8` on 0x740 before every setup |
| Long runs in protocol B | eventually `CAN ERROR` | A protocol-6 `0100` (ATSP6, ATSH7DF) brings replies back |

## 3. Identity read: `10 89` then `1A 9B`

After the channel is open: `10 89` (start the VAG diagnostic session) → `50 89`. Then `1A 9B` (readEcuIdentification, option 9B) → `5A 9B` + body [measured, code `kwp.read_ident`].

### 3.1 Byte layout of the `1A 9B` body (after `5A 9B`)

Worked example: J502 tire pressure module, logical id 29, 46 bytes [measured; workshop field replaced with zeros]:

```
34 32 30 39 31 30 32 37 33 20 20 20   [0:12]  part number   "420910273   "
30 30 33 30                           [12:16] SW version    "0030"
03                                    [16]    coding type   03 = short coding
06 72 1A                              [17:20] coding        0x06721A = 422426 -> "0422426"
00 00 00 00 00 00                     [20:26] workshop field (WSC/importer/equipment; PRIVATE)
52 65 69 66 65 6E 64 72 75 63 6B 20   [26:46] component     "Reifendruck 3   H05 "
33 20 20 20 48 30 35 20
```

- Layout per kw1281test / ovtsuite, confirmed on this car [web: github.com/gmenounos/kw1281test, github.com/bbear3d/ovtsuite; measured; F10].
- Coding is shown as 7 decimal digits (`f"{coding:07d}"`).
- `kwp.parse_ident` fills `part_number, sw_version, coding_type, coding, wsc_field, component` **only if `len >= 26` and byte 16 == `0x03`**. Otherwise you get `{"raw", "text"}` only, and the CLI prints "identity layout not recognised; coding not parsed" [code].
- The workshop field (WSC: bits 0–16 workshop code, 17–26 importer, 27–46 equipment number per the plan in `docs/tpms-recode-plan.md`) is stored in `module_ident.wsc_field` and treated as private. `db export` leaves it out [code `store.export_shareable`].
- **SW high bit.** Several modules return the first SW byte as `0xB0` or `0xB1` (= `'0'`/`'1'` | 0x80). `_ascii` drops non-printable bytes, so SW `B0 30 36 30` shows as `060`, not `0060`. Affected: doors 22/23, park assist 2D, RNS-E 52/5B, and the 21 and 2A sub-records [measured]. What the flag means is unknown [hypothesis]. The coding write copies the raw 4 bytes, so the flag is preserved (see chapter 04).

### 3.2 Long-coding fallback (`kwp.ident_fallback`)

Modules with coding type `0x10` (gateway 1F, engines 01/15, comfort 21, central electronics 20) use the same offsets, but the coding slot [17:20] is `00 00 00`. The real long coding is not in this record [measured]. `ident_fallback(raw_hex)` returns `(part[0:12], SW[12:16], text[26:])`, with non-printables blanked and `__` collapsed to a space:

```
gateway 1F raw:  "1K0907530L  " "0180" 10 00 00 00 <6 bytes> "J533__Gateway   H15 "
-> ("1K0907530L", "0180", "J533 Gateway H15")         (tests/test_ui.py::test_ident_fallback_...)
```

The CLI prints the raw text line instead (`1K0907530L 0180 E J533__Gateway H15`). The UI module list and `discover._sweep` both use the fallback [code]. On the engines, bytes [20:26] are not the workshop field seen on other modules; they hold a different 6-byte value [measured]. What it is is unknown; treat it as private. Reading or writing long coding would need another service (the plan notes `22 F1 87` / `22 06 00` on some 2005+ body modules [web: ovtsuite note]); **not implemented and not tried** [hypothesis].

## 4. The module map of this R8 (sweep 2026-12-13, engine idling, session 33)

TX = the CAN id the tester transmits on (from `D0`). The ECU always answered on 0x300. "VCDS addr" is our mapping to the address word VCDS shows. It is measured only where noted, otherwise inferred from part numbers and a public 2008 R8 autoscan (addresses 01 02 03 08 09 11 14 15 16 17 19 25 37 42 46 47 52 56 6C 76 77) [web: forums.ross-tech.com thread 5012].

### 4.1 Short-coding modules (identity and coding parsed)

| Logical id | TX | Part number | SW | Coding | Component text | What it is | VCDS addr |
|---|---|---|---|---|---|---|---|
| 0C | 0x773 | 420910376 | 0080 | 0000062 | J250 Raddaempfung | Magnetic ride damping control J250 | 14 [hypothesis] |
| 22 | 0x310 | 420959801A | 060 (B0-flag) | 0000117 | Tuer-SG H02 | Door control module, driver | 42 [hypothesis] |
| 23 | 0x312 | 420959802A | 060 (B0-flag) | 0000117 | Tuer-SG H02 | Door control module, passenger | 52 [hypothesis] |
| 29 | 0x322 | 420910273 | 0030 | 0422426 | Reifendruck 3 H05 | Tire pressure monitoring J502 | **65** [measured: the module the VCDS-65 recode procedure fixed; F15, F22] |
| 2C | 0x33D | 420820043A | 0060 | 1572872 | J255 Klima 1 Zone | Climate control J255 | 08 [hypothesis] |
| 2D | 0x332 | 8P0919283B | 020 (B0-flag) | 0000051 | Parkhilfe 8-Kan H12 | Parking aid, 8 channel (A3 8P part) | 76 [hypothesis; web: Ross-Tech R8 page "parking aid is 76 up to MY2009"] |
| 52 | 0x4DA | 423035192C | 600 (B0-flag) | 0710717 | RNS-E HIGH EU H11 | RNS-E navigation/radio | 37 or 56 [hypothesis] |
| 53 | 0x4DE | 420035223 | 0060 | 0026111 | J525 Amp Std H02 | Sound amplifier J525 | 47 [hypothesis] |
| 5B | 0x4D8 | 423035192C | 600 (B0-flag) | 0710717 | RNS-E HIGH EU H11 | Same RNS-E, second logical id | 56 or 37 [hypothesis] |

The 2D park-assist workshop field is all `FF` (never written by a tester) [measured]. All other short-coding modules carry the same workshop field [measured; value private]. The RNS-E answers on two ids with identical identity; it is one unit serving both radio and navigation roles [hypothesis].

J502 coding `0422426` decodes with the `0ABCDEF` layout: A=4 433 MHz, B=2 rest of world, CD=24 → 2.4 bar front, EF=26 → 2.6 bar rear [measured value; layout from web, Ross-Tech R8 TPMS wiki; F4, F16].

### 4.2 Long-coding modules (type 0x10; part/SW/text via fallback, no coding)

| Logical id | TX | Part number | SW | Component text | What it is | VCDS addr |
|---|---|---|---|---|---|---|
| 01 | 0x740 | 420910560L | 0030 | 4.2L V8HDZ/4V FS | Engine ECU 1 (Bosch MED9.1, 4.2 FSI) | 01 [measured: `D0` and groups] |
| 15 | 0x744 | 420910560L | 0030 | 4.2L V8HDZ/4V FS | Engine ECU 2 (identical identity) | 11 "Engine II" [hypothesis; web autoscan shows 11 = same part as 01] |
| 1F | 0x32E | 1K0907530L | 0180 | J533 Gateway H15 | CAN gateway J533 (PQ35 family) | 19 [web: PyVCDS mapping 0x1F = address 19; F9] |

### 4.3 Answered setup, identity not (or not fully) parsed

io_log session 33 shows what came back [measured]. Where a partial identity was visible, it is decoded below; the tool itself recorded nothing for these.

| Logical id | TX | Tool error | What io_log shows | Likely module |
|---|---|---|---|---|
| 03 | 0x790 | timeout waiting for ECU reply | ECU ACKs `1A 9B` (`B2`), then sends its own `A3`, then only a final frame `18 20` | unknown; ABS (03) is plausible [hypothesis] |
| 05 | 0x768 | timeout | same pattern as 03 | unknown (airbag 15? R tronic 02?) [hypothesis] |
| 07 | 0x750 | ECU closed the channel | `B2`, then A3/A1 exchanges, then `A8` from the ECU | Instrument cluster (17). Groups read fine in session 35: speed + rpm in group 001, odometer (formula 0x24) in 002, coolant 85 °C in 003, 13.8 V in 004. Groups 007 and 009 are out of range [measured; role inferred] |
| 14 | 0x781 | timeout | same pattern as 03 | unknown [hypothesis] |
| 20 | 0x339 | timeout | First frame `21 80 30 5A 9B …`: length word **0x8030**; part `8P0907279L`, SW `1901`, type `0x10` | Central electronics (09), part matches the public R8 autoscan [measured partial; mapping hypothesis] |
| 21 | 0x328 | timeout | Three identity records in a row: `8J0959433B` SW `080` type 0x10 "KSG H10" (first length **0x8030**), then `1K0951605C` "LIN BACKUP HORN H03", then `8J0951177` "DWA-Sensor H03" (last length 0x0030). Between them, 1-byte messages `80 01 5A` | Comfort module KSG (46) with alarm horn and interior alarm sensor as LIN sub-systems [measured partial; hypothesis on roles] |
| 2A | 0x2FC | timeout | First record length **0x8030**: `8P0953549F`, SW `070` (B0), type 03, coding 0004041, "J0527 … H36". Second record (length 0x0030): part `XXXXXXXXXXX`, type 00, "E0221 H06" | Steering column electronics J527 (16) plus multifunction steering wheel E221 [measured partial] |
| 5A | 0x4F0 | ECU closed the channel | `10 89` answered with `10 80 03 7F 10 78` (length **0x8003**, "response pending") repeated, then `A8` | unknown (telephone 77? camera 6C?) [hypothesis] |

**The length-bit finding.** In TP 2.0 the first data frame carries a 2-byte message length. `Channel.request` takes it as `int.from_bytes(data[:2], "big")`. Here several modules set **bit 15**: `0x8030` for a 48-byte identity and `0x8003` for a 3-byte `7F 10 78`. So `need` becomes 32 816 bytes, the reply never "completes", and the read times out or the ECU gives up and closes. Every multi-record reply had bit 15 set on all records except the last, which suggests bit 15 means "more messages follow" [hypothesis from measured pattern]. Likely fix: `need = length & 0x7FFF`, and stop after the first complete record for `1A 9B`. **Not implemented**; modules 20, 21, 2A and 5A would probably become readable. Modules 03, 05 and 14 show a different pattern: the data frames between the ECU's ACK and the final frame never reached us, probably because in plain-ELM mode the adapter only listens right after it sends (`tp20.py` docstring), and the tool does not answer the ECU's own `A3` [hypothesis].

### 4.4 Gateway (1F) and cluster (07) roles

- **Gateway 1F** (J533, 1K0907530L): every TP 2.0 channel is set up through it. It allows **one open channel at a time**, so a channel left open by a crashed run makes it ignore or refuse (`D7`) new setups [web: OVMS dev list; measured `D7`]. That is why `Channel.open` always sends `A8` on 0x740 first. The UI "check" action reads its identity (`vag-info 1F`) as a "car reachable" probe [code `build_commands`]. The status page shows "gateway seen" from the latest `module_ident` of `tp20:1F` [code `server.status`].
- **Cluster 07**: the role is fixed by id in `pick_roles` (`"07" if "07" in ids`), not by identity, because its identity read fails [code; measured]. The UI labels it "Instruments" and gives it no special refresh: refresh = `vag-info 07` + `vag-dtc 07` [code]. Research says oil level G266 feeds the cluster on the RS4 (cluster group 007 "Oil level II" ml) [web: rs246 t=122426]. On this R8, cluster group 007 is **requestOutOfRange** [measured], so the oil level was taken from the engine instead (F14).

### 4.5 Twin engines (01 and 15)

Both answer with byte-identical identity: 420910560L, SW 0030, "4.2L V8HDZ/4V FS", type 0x10 [measured]. This matches the public autoscan where 01 and 11 share part and coding (one MED9.1 per bank) [web]. Fault-code reads: `18 02 FF 00` → `7F 18 12` (subFunctionNotSupported) on both, `18 00 FF 00` → `58 00` (no codes) on both [measured sessions 37–41]. `discover.pick_roles` finds the second engine as "any other module with the same part number as 01" and stores `AUDI_SERVICE_ENGINE_IDS=01,15` [code; `test_pick_roles_r8_like`]. Only the first engine gets the oil view [code `module_detail`: `roles["engines"][:1]`].

## 5. `audi-service init` / `audi_service/discover.py`

Command: `.venv/bin/audi-service init [--json] [--no-car] [--range LO HI]`. It is **read-only towards the car**; it writes only `.env` and the history DB [code]. Note: **no `init` run is recorded in the history DB yet**. Discovery is covered by unit tests with fake adapters, and the same steps were done by hand (vag-scan, vag-blocks), but `init` itself has not run against the car [measured: DB sessions].

### 5.1 Steps

`cmd_init` [code]:
1. Copy `.env.example` → `.env` if missing (or create it empty). Emit `files ok`.
2. `--no-car`: save `AUDI_SERVICE_DB` and stop.
3. Port: `--port` or `adapter.find_port()` (first `/dev/cu.usbserial*`, then `/dev/ttyUSB*`). None → `adapter fail` "No adapter found…", exit 1.
4. Open the adapter (records the session, adapter row and voltage), then `discover.run(a, emit, lo, hi, on_ident=_record_ident)`.
5. `AUDI_SERVICE_SETUP_DONE=<date>` only if no step failed. Save non-empty values with `config.save` (rewrites known keys in place, keeps comments and unknown keys). Exit 0 or 1.

`discover.run` steps, each emitting `{"step", "state": run|ok|warn|fail, "text", "value"?}` [code]:

| Step | What it does | Stops on |
|---|---|---|
| `adapter` | `AUDI_SERVICE_PORT` = port; `AUDI_SERVICE_ADAPTER_SERIAL` from `STSN` (read in `Adapter._read_info`) | — |
| `power` | `ATRV`; needs ≥ **11.0 V** (`MIN_VOLTS`) | fail: "Plug it into the car's OBD port and switch the ignition on" |
| `vin` | `ATSP0` + `0100` (protocol search, 10 s), then `0902` (reassembled ISO-TP frames) | NoData/AdapterError → **warn**, continue |
| `modules` | `_sweep`: `tp20.configure` (no batching), then for each id `Channel.open(retries=0)` → `10 89` → `1A 9B` → close; fallback for long coding; `on_ident` records a `module` + `module_ident` row | AdapterError/TP20Error that escapes (e.g. CAN ERROR) → fail; no hits → warn and return |
| `roles` | `pick_roles(mods)` → `.env` role keys | warn if neither engine nor tpms found |
| `oil` | `_oil_group(engines[0])`: open (retries=1), `10 89`, read group 9; field 1 unit `mm` → `AUDI_SERVICE_OIL_GROUP=9` | warn "No oil level group found" |

With `--json` each event is one JSON line; the status page runs `init --json` as its "setup" job and renders the steps [code `server.build_commands("setup")`].

### 5.2 Role heuristics (`pick_roles`)

```python
tpms    = first module whose component matches /reifen|rdk|tpms|tyre|tire/i, else "29" if it answered
engines = ["01"] + every other id with the same part number as 01      (only if 01 answered)
gateway = "1F" if answered;  cluster = "07" if answered
```

`OIL_GROUPS = (9,)`: the only group tried is 009, because the 4.2 V8 reports oil level there with formula `0x41` (mm). Measured: 57.0 → 58.5 → 62.0 mm while warming at idle; 65.5 mm ignition on, engine off. Not checked against a dipstick [measured; F14 is a hypothesis].

### 5.3 `.env` keys

| Key | This car | Notes |
|---|---|---|
| `AUDI_SERVICE_PORT` | `/dev/cu.usbserial-<ADAPTER_SERIAL>` | contains the adapter serial: private |
| `AUDI_SERVICE_ADAPTER_SERIAL` | `<ADAPTER_SERIAL>` | private; UI masks it |
| `AUDI_SERVICE_VIN` | `<VIN>` | private; UI shows only the first 6 and last 3 characters (`server.mask_vin`) |
| `AUDI_SERVICE_DB` | `data/audi_service.sqlite` | |
| `AUDI_SERVICE_GATEWAY_ID` | `1F` | two hex digits (validated by `config.HEX_ID`) |
| `AUDI_SERVICE_TPMS_ID` | `29` | |
| `AUDI_SERVICE_ENGINE_IDS` | `01,15` | comma list |
| `AUDI_SERVICE_CLUSTER_ID` | `07` | |
| `AUDI_SERVICE_OIL_GROUP` | `9` | 1–255 |
| `AUDI_SERVICE_SETUP_DONE` | ISO date | set only when no step failed |

Real environment variables win over `.env` (`config.apply` uses `setdefault`). The UI re-reads `.env` on every request, so finishing setup shows up without a restart [code].

### 5.4 Known gaps in `discover.py` (from code)

- `_sweep` calls `on_ident(dest, ch.tx, ident)` **after** `ch.close()`, which sets `ch.tx = None`. Modules found by `init` are recorded without `can_tx`. `cmd_vag_scan` saves `tx` before closing and does not have this problem.
- The identity-length issue (§4.3) applies here too: on this car 20/21/2A/5A would come back without part or text, and 07 without anything. The cluster role still works because it is chosen by id.
- `AdapterError` (e.g. `CAN ERROR` mid-sweep) aborts the whole module step. There is no "recover with ATSP6 0100 and continue" yet, although that recovery worked by hand [measured task1 log].

## 6. Commands for discovery by hand

```bash
.venv/bin/audi-service info                          # adapter, chip, voltage (no car needed)
.venv/bin/audi-service vag-scan                      # full sweep 00-EF, ~9 min
.venv/bin/audi-service vag-scan --range 1F 1F        # is the gateway reachable? (~3 s)
.venv/bin/audi-service vag-info 29                   # identity + coding of one module
.venv/bin/audi-service modules                       # UDS sweep 0x700-0x7FF (finds nothing on this R8)
.venv/bin/audi-service --note "engine idling" vag-scan
sqlite3 -readonly data/audi_service.sqlite \
  "SELECT locator, part_number, sw_version, component, coding, coding_type FROM v_module_ident_latest ORDER BY locator"
```

Rules: ignition on (engine running is better: ≥ 13.5 V), nothing else holding the serial port, one TP 2.0 channel at a time.

## 7. What a different VAG car would likely look like

| Car family (examples) | Diagnostics | What the tool would do | Confidence |
|---|---|---|---|
| PQ35/PQ46 with 1K0 907 530 gateway (Golf V/VI, A3 8P, TT 8J, Passat B6, Scirocco) | TP 2.0 + KWP2000 behind gateway 1F, same channel setup | Sweep should work as here. Ids 01 (engine) and 1F (gateway) likely the same; other ids differ by car | [web + hypothesis] |
| Gallardo/RS4 B7-era Audis with the same MED9.1 | TP 2.0 for engine; RS4 oil level in engine group 009 too | `OIL_GROUP=9` might be right | [web: rs246 threads; hypothesis] |
| MQB and later (2013+) | UDS over ISO-TP on 0x7xx (gateway 0x710) | TP 2.0 sweep finds nothing; use `audi-service modules` (UDS `22 F187`), `read-did`, `uds-dtc` (all read-only). No coding support | [web + code] |
| MLB (A4 B8, A5, Q5, 2008+) | mixed; different gateway family | unknown | [hypothesis] |
| Pre-2004 K-line cars (Golf IV, A4 B5/B6) | KW1281 / KWP2000 on K-line | not supported (K-line init only probed by hand) | [web; code] |
| Single-engine cars | — | `ENGINE_IDS=01` only | [code] |
| Cars without a "Reifendruck/RDK" module | — | **Caution:** if anything answers on 29, `pick_roles` labels it TPMS anyway (fallback), and the UI would offer the TPMS refresh (DTCs + groups 3/6/9/12/15/16) for the wrong module. Writes still need the typed confirmation | [code] |
| MY2010+ R8 (BCM instead of central electronics) | BCM blocks diagnostics unless all doors are unlocked | unlock doors before scanning | [web: Ross-Tech R8 (42) wiki] |

Expect different logical ids per car. There is no fixed formula from VAG address to logical id: on this car 01→01, 11→15, 17→07, 19→1F, 65→29. Always sweep; never guess an id from the VCDS address (the first failed attempt did exactly that: session 4).
