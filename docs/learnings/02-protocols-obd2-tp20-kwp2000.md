# Protocols: OBD-II on CAN, VW TP 2.0, KWP2000 (and why not K-line or UDS)

The 2008 R8 (type 42) OBD socket carries one 500 kbit/s 11-bit CAN bus behind gateway J533 (1K0 907 530). On it, two ECUs answer legislated OBD-II (ISO 15765-4, ids 7E8/7EA); everything manufacturer-specific (identity, coding, VAG fault codes, measuring blocks, the TPMS fix) goes through **VW TP 2.0** channels carrying **KWP2000**. There is no UDS and no K-line on this car's socket.
TP 2.0 is a channel protocol: a setup frame on 0x200 addressed to a module's TP 2.0 **logical id** (not the VCDS address), a parameter exchange (A0/A1), then sequenced data frames with ACKs, keep-alive (A3) and disconnect (A8). It works through the OBDLink EX in user protocol B (see `01-adapter-obdlink-stn.md`).
Confidence tags: **[measured]** this car, **[code]** repo code, **[web-1]/[web-n]** one/several web sources, **[hypothesis]**. Findings F1-F24 are the `finding` rows in `data/audi_service.sqlite`.

## Key facts

- OBD-II: functional request on 0x7DF, answers from **0x7E8** (engine) and **0x7EA**; 39 supported PIDs, no oil temperature (PID 0x5C). VIN from mode 09 PID 02 as three ISO-TP frames. [measured]
- Only generic OBD-II answers directly on the socket: ISO-TP KWP/UDS on 0x7E0 silent, UDS sweep 0x700-0x7FF silent, K-line silent, bus idle when no tester talks. [measured, F7]
- TP 2.0 setup: tester sends `[dest, C0, 00, 10, 00, 03, 01]` (DLC 7) on **0x200**; module answers on **0x200 + dest** with `[00, D0, 00, 03, txLo, txHi, 01]` = "I send on 0x300, you send on 0x(txHi txLo)". [measured, web-n]
- `dest` is the **TP 2.0 logical id**, not the VAG address: J502 tire pressure = VCDS address 65 but logical id **0x29**; gateway (address 19) = 0x1F; engine (address 01) = 0x01. [measured F15, F9]
- The tester TX id differs per module: 0x740 engine, 0x744 engine 2, 0x32E gateway, 0x322 J502, 0x4DA RNS-E ... always read it from the D0 reply. [measured]
- KWP2000 services used: `10 89` session, `1A 9B` identity, `18 02 FF 00` fault codes (MED9.1 engines need `18 00 FF 00`), `21 xx` measuring group, `14 FF 00` clear, `3B 9A` coding write. [measured]
- Same-coding write on J502 works with no login: `3B 9A <WSC 6> <SW 4> 03 <coding 3>` -> `7B 9A`. [measured F22]
- On this car a measuring group returns **8** fields (`61 gg` + 24 bytes), not the 4 that K-line/VCDS documentation shows. [measured]
- KW1281 is impossible on an STN; KWP2000 on K-line would be possible in principle; neither matters because the R8 has no K-line modules. [web-n, measured]

## 1. Legislated OBD-II on CAN

Code: `audi_service/obd.py`, `cli.cmd_scan/dtc/clear/live`.

### Ids and addressing

| Request id | Response id | Who | Source |
|---|---|---|---|
| 0x7DF (functional) | 0x7E8 and 0x7EA | both ECUs answer every functional request | [measured] |
| 0x7E0 (physical) | 0x7E8 | engine ECU | [measured, F7] |
| 0x7E2 (physical) | 0x7EA | second ECU | [measured per research report; DB module `can:7E2`] |

Which unit 0x7EA is, is **open**: the research report calls it "almost certainly" the second MED9.1 engine ECU (the R8 V8 has two, addresses 01 and 11), while the DB module row says "likely transmission". The TP 2.0 scan found two modules with the engine part number (logical ids 0x01 and 0x15), which supports two engine ECUs but does not prove 0x7EA is one of them. [measured + conflicting interpretations]

Ignition must be on: with ignition off (12.1 V at the socket) `ATSP6`, `ATSP7` and `ATSP0` all gave `UNABLE TO CONNECT` / `NO DATA`. [measured session 2]

### Frame format (`ATH1`, `ATS0`, `ATCAF1`)

`7E8064100BF9FE813` = id `7E8`, PCI `06` (single frame, 6 bytes), `41 00` (positive reply to 01 00), bitmask `BF 9F E8 13`. With headers on, `Adapter.request()` strips the 3-char id and returns the bytes from the PCI on; `obd._payload()` searches for the positive-response byte (`0x40 + mode`) and returns what follows. [code, measured]

Measured mode 01 PID 00 replies: `7EA 06 41 00 BF 9F E0 83` and `7E8 06 41 00 BF 9F E8 13`. [measured]

### Services

| Mode | Request | Positive reply | Use in the tool | Result on this car |
|---|---|---|---|---|
| 01 | `01 pp` | `41 pp data` | live PIDs (`obd.PIDS`: 04 load, 05 coolant, 0B MAP, 0C rpm = (256A+B)/4, 0D speed, 0F IAT, 10 MAF, 11 throttle, 2F fuel, 42 module voltage = (256A+B)/1000, 5C oil temp) | Supported (union of both ECUs, 39): `01 03 04 05 06 07 08 09 0C 0D 0E 0F 10 11 12 13 19 1F 20 23 2E 30 31 33 38 3D 40 41 42 43 44 45 46 47 49 4A 4C 56 58`. **0x5C (oil temp) and 0x0B (MAP) not supported.** [measured session 3] |
| 01 00/20/40... | supported-PID bitmasks | `41 00 b1 b2 b3 b4` | `supported_pids`: bit 31-n set = PID base+n+1 supported; continue while the last bit (next range) is set | as above |
| 03 | `03` | `43 n DTC...` | stored DTCs | none [measured session 3] |
| 07 | `07` | `47 ...` | pending DTCs | none |
| 0A | `0A` | `4A ...` | permanent DTCs | none |
| 04 | `04` | `44` | clear DTCs + freeze frames (CLI asks `yes`) | not run on the car |
| 09 02 | `09 02` | `49 02 01 + 17 ASCII` | VIN | works [measured] |

DTC decoding: 2 bytes per code; on CAN the first byte after `43/47/4A` is a count, removed when the body length is odd. `decode_dtc(b1, b2)` = letter `PCBU[b1>>6]`, digit `(b1>>4)&3`, then hex nibbles: `01 43` -> `P0143`, `C1 23` -> `U0123`. [code, tests/test_obd.py]

### VIN reassembly (mode 09 PID 02)

With `ATCAF1` the STN still prints the raw ISO-TP frames when headers are on, and on multi-line replies may prefix line numbers (`0:`, `1:`), which `obd._clean` strips. [code]

```
0902 ->
7E8 10 14 49 02 01 V1 V2 V3          first frame: type 1, length 0x014 = 20 bytes
7E8 21 V4 V5 V6 V7 V8 V9 V10         consecutive frame 1
7E8 22 V11 V12 V13 V14 V15 V16 V17   consecutive frame 2
```
`read_vin` concatenates: type 1 -> bytes from index 2, type 2 -> from index 1, type 0 -> `1 .. 1+len`; finds `49 02`, skips `49 02 01`, keeps 0x30-0x5A characters and takes the first 17-character VIN match `[A-HJ-NPR-Z0-9]{17}`. Result `<VIN>`; the model-year letter reads 2008. [code, measured]

### Why only generic OBD-II answers on this socket

Measured on 2026-12-13 (session 4, engine running, 14.2 V) [measured, F7]:
- ISO-TP on 0x7E0 with KWP `10 89`, `1A 9B`, `21 01` and UDS `22 F1 87`: no reply.
- UDS physical sweep 0x700-0x7FF (`uds.scan`, `22 F1 87` per id), also with an accept-all filter: 0 modules.
- K-line 5-baud and fast init: no key bytes.
- `ATMA`: bus silent when no tester talks.

Explanation [web-n + inference]: Ross-Tech classes the 2007+ R8 (42) as a CAN-diagnostics car with module 19 = CAN gateway (label `1K0-907-530.lbl`); VCDS prints "Chassis Type: 42 (1K0)". In this PQ35-era gateway family, 0x7E0/0x7E8 carry only legislated services; manufacturer diagnostics are KWP2000 over TP 2.0 routed by J533 to the internal CAN buses (drivetrain, comfort, infotainment). Measured TP 2.0 identities confirm it: gateway `1K0907530L 0180 E J533__Gateway H15` at logical id 0x1F. Sources: https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42), https://www.ross-tech.com/vcds/canbus.php.

## 2. VW TP 2.0

Code: `audi_service/tp20.py` (`Channel`), tests `tests/test_tp20.py` (simulated module, plain-ELM and batched modes). Public references: https://jazdw.net/tp20 (reverse engineered), vag-blocks `tp20.cpp`, ecu_diagnostics `vwtp.rs`; formal spec SAE J2819 (paywalled, not read). [web-n]

### 2.1 Frame summary

| Phase | CAN id | Bytes | Notes |
|---|---|---|---|
| Channel setup request | 0x200 | `dest C0 00 10 00 03 01` | DLC **7** (needs `ATV1`). Bytes 2-3 `00 10`: tester's RX slot 0x000 marked invalid (validity nibble 1); bytes 4-5 `00 03`: "send to me on 0x300", valid; byte 6 `01` app type |
| Setup reply | 0x200 + dest | `00 D0 rxLo rxHi txLo txHi 01` | `D0` positive, `D6`/`D7`/`D8` negative (individual meanings only in J2819). Byte 0 is `00`, not dest. ECU TX = `rxLo | rxHi<<8` (0x300), tester TX = `txLo | txHi<<8`, masked to 11 bits |
| Parameters | tester TX | `A0 BS T1 T2 T3 T4` | ECU answers `A1 ...` on 0x300 |
| Data | both | `(op<<4 | seq) payload...` | first frame of a message starts with a 2-byte length |
| ACK | both | `B(seq+1)` | `9(seq+1)` = ACK but not ready |
| Channel test / keep-alive | both | `A3` | answered with `A1 ...` |
| Disconnect | both | `A8` | |

[code, measured, web-n]

### 2.2 Channel setup, measured

Engine (dest 0x01), ignition on:
```
ATSH200 / ATCRA201
01 C0 00 10 00 03 01            ->  201: 00 D0 00 03 40 07 01      ECU TX 0x300, tester TX 0x740
```
All 20 modules that answered the sweep of logical ids 0x00-0xEF (session 33, engine idling, no D6/D7/D8 during the sweep) [measured]:

| Logical id | D0 reply (bytes 2-6) | Tester TX | Identity (`1A 9B`) | Likely VCDS address |
|---|---|---|---|---|
| 0x01 | `00 03 40 07 01` | 0x740 | `420910560L` SW 0030 "4.2L V8HDZ/4V FS" (coding type 0x10, long) | 01 Engine [measured ident] |
| 0x03 | `00 03 90 07 01` | 0x790 | not readable (reply frames lost) | 03 ABS? [hypothesis] |
| 0x05 | `00 03 68 07 01` | 0x768 | not readable | ? |
| 0x07 | `00 03 50 07 01` | 0x750 | not readable via `1A 9B` ("ECU closed the channel"); groups readable | 17 Instruments [hypothesis: group 001 = speed, rpm; group 003 = 85 °C; group 004 = 13.8 V] |
| 0x0C | `00 03 73 07 01` | 0x773 | `420910376` SW 0080 "J250 Raddaempfung", coding 0000062 | 14 Wheel damping [inference from J250] |
| 0x14 | `00 03 81 07 01` | 0x781 | not readable | ? |
| 0x15 | `00 03 44 07 01` | 0x744 | `420910560L` SW 0030, same as 0x01 | 11 Engine II [inference: same part] |
| 0x1F | `00 03 2E 03 01` | 0x32E | `1K0907530L` SW 0180 "J533__Gateway H15" | 19 Gateway [measured ident] |
| 0x20 | `00 03 39 03 01` | 0x339 | not readable | ? |
| 0x21 | `00 03 28 03 01` | 0x328 | not readable | ? |
| 0x22 | `00 03 10 03 01` | 0x310 | `420959801A` SW 060 "Tuer-SG H02", coding 0000117 | 42 Door electronics driver [inference] |
| 0x23 | `00 03 12 03 01` | 0x312 | `420959802A` SW 060 "Tuer-SG H02", coding 0000117 | 52 Door electronics passenger [inference] |
| 0x29 | `00 03 22 03 01` | 0x322 | `420910273` SW 0030 "Reifendruck 3 H05", coding 0422426 | **65 Tire pressure J502** [measured F15, F22] |
| 0x2A | `00 03 FC 02 01` | 0x2FC | not readable | ? |
| 0x2C | `00 03 3D 03 01` | 0x33D | `420820043A` SW 0060 "J255 Klima 1 Zone", coding 1572872 | 08 A/C [inference] |
| 0x2D | `00 03 32 03 01` | 0x332 | `8P0919283B` SW 020 "Parkhilfe 8-Kan H12", coding 0000051 | 76 Park assist [inference] |
| 0x52 | `00 03 DA 04 01` | 0x4DA | `423035192C` SW 600 "RNS-E HIGH EU H11", coding 0710717 | 56 Radio/navigation [inference] |
| 0x53 | `00 03 DE 04 01` | 0x4DE | `420035223` SW 0060 "J525 Amp Std H02", coding 0026111 | 47 Sound system [inference] |
| 0x5A | `00 03 F0 04 01` | 0x4F0 | not readable (`10 89` -> `7F 10 78`, then channel closed) | ? |
| 0x5B | `00 03 D8 04 01` | 0x4D8 | same identity as 0x52 (RNS-E answers on two ids) | 37 Navigation? [hypothesis] |

Observations [measured]: tester TX ids cluster by bus: 0x7xx for drivetrain modules, 0x3xx/0x2FC for comfort, 0x4xx for infotainment. So jazdw's "VW modules reply with 0x740" holds only for the engine; never hard-code 0x740. The ECU always sent to 0x300 as requested.

### 2.3 Lesson: logical id is not the VAG address word

The first TP 2.0 attempts (session 4) used the VCDS address numbers as `dest`: 01, 02, 03, 08, 17, 19, 46, 65. Those happened to be in protocol 6, so nothing answered anyway; but even in protocol B, J502 (address 65) answers only on logical id **0x29**, the gateway (address 19) on **0x1F**, the probable cluster (address 17) on 0x07. Only the engine (01 -> 0x01) coincides. Community sources agree that the destination byte is a logical id (OVMS uses "8-bit logical ECU ID", gateway 0x1F; PyVCDS maps power steering 0x09 = address 44). The only reliable way to find a module is a sweep `vag-scan` over 0x00-0xEF (~9 min) and matching on the component text (`discover.pick_roles`: `/reifen|rdk|tpms|tyre|tire/i` -> TPMS, part equal to 0x01's -> second engine). [measured F15; web-1 F9]

### 2.4 Channel parameters (A0/A1)

| | Bytes | Decoded |
|---|---|---|
| Tool sends (`tp20.PARAMS`) | `A0 0F 8A FF 32 FF` | block size 15 frames before an ACK is required; T1 (ACK timeout) 0x8A = 10 ms x 10 = 100 ms; T2 = FF; T3 (inter-frame gap) 0x32 = 0.1 ms x 50 = 5 ms; T4 = FF |
| Manual tests sent | `A0 0F 8A FF 4A FF` | same, T3 0x4A = 1 ms x 10 = 10 ms (vag-blocks value) |
| ECU answer (every module, both variants) | `A1 0F 8A FF 4A FF` | ECU states block size 15, T1 100 ms, T3 10 ms |

Timing byte: top 2 bits = unit (0 = 0.1 ms, 1 = 1 ms, 2 = 10 ms, 3 = 100 ms), low 6 bits = multiplier. [web-n: jazdw, ecu_diagnostics; measured replies]. The tool's 0x32 was chosen because PoloCornering needed 5 ms on a module that rejected 1 ms [code comment, web-1]. Because the tool limits a message to one block (`len(chunks) > 15` raises), a request may be at most 15 x 7 - 2 = 103 payload bytes. [code]

Before `A0` the receive filter must already be `ATCRA300`; with a cleared filter in protocol B the `A1` was not shown (session 30 -> "no A1 reply"). `A0` must reach the gateway within about 1 s of its first `D0`. [measured; details in 01 §5]

### 2.5 Data frames and sequencing

`byte0 = (op << 4) | seq`, seq 0-F wrapping, one counter per direction. [web-n, code]

| op | Meaning | Who sends it here |
|---|---|---|
| 0x0 | more follow, block end, ACK wanted | ECU when its block is full (seen once: `0F` after `27..2E` in the confused manual run, session 14) |
| 0x1 | last frame, ACK wanted | tester for the last frame of every request; ECU for the last frame of every reply |
| 0x2 | more follow, no ACK | both, leading frames of a long message |
| 0x3 | last frame, no ACK | not seen |
| 0xB | ACK, ready, carries next expected seq | both |
| 0x9 | ACK, not ready | ECU (seen `92` when the tester sent a new request while the ECU still waited for its ACK) |

The first two payload bytes of a message are its KWP length (big-endian). The tool splits `len(2) + payload` into 7-byte chunks: all but the last go out as `0x2n` (with `ATR0` so the adapter does not wait after each), the last as `0x1n`. [code, measured]

Worked example, KWP `10 89` (start session) [measured session 13]:
```
740: 10 00 02 10 89          tester seq 0, last frame, ACK wanted, len 2, payload 10 89
300: B1                      ECU ACK, expects seq 1 next
300: 10 00 02 50 89          ECU seq 0, last frame: positive reply 50 89
740: B1                      tester ACK
```

Worked example, multi-frame reply to `1A 9B` (J502, session 62; workshop field masked):
```
740: 11 00 02 1A 9B
300: B2
300: 21 00 30 5A 9B 34 32 30          len 0x0030 = 48: "5A 9B" + "420"
300: 22 39 31 30 32 37 33 20          "910273 "
300: 23 20 20 30 30 33 30 03          "  0030" + coding type 03
300: 24 06 72 1A 00 00 00 00          coding 06 72 1A, WSC field starts (masked)
300: 25 00 00 52 65 69 66 65          WSC end (masked), "Reife"
300: 26 6E 64 72 75 63 6B 20          "ndruck "
300: 27 33 20 20 20 48 30 35          "3   H05"
300: 18 20                            last frame, ACK wanted
740: B9                               ACK = seq 8 + 1
```

Worked example, multi-frame **request** (the same-coding write, session 62; workshop field masked):
```
ATR0
740: 22 00 10 3B 9A 00 00 00      len 0x0010 = 16, more follow, no ACK
740: 23 00 00 00 30 30 33 30      WSC (masked) + SW "0030"
ATR1
740: 14 03 06 72 1A               coding type 03 + coding 0x06721A, last, ACK wanted
300: B5
740: A3            300: A1 0F 8A FF 4A FF
740: A3            300: A1 0F 8A FF 4A FF | 19 00 02 7B 9A     positive reply after ~0.6 s
740: BA
```

### 2.6 ACK rules and what goes wrong

- ACK = `0xB0 | ((seq + 1) & 0xF)` of the frame being acknowledged; send it only for op 0x0/0x1 frames. The tool ACKs the final frame before acting on the message. [code, web-n]
- Wrong ACK number -> the ECU repeats its last frame (manual `B4` for ECU frame `14` -> two repeats). [measured session 14]
- No ACK in time -> the ECU repeats the frame (3 times seen) and then sends `A3` and/or `A8` = channel gone. Happened when the adapter was still in a listen window (`ATAT0` + `ATST32`, session 31) and with module 0x5A after a `7F 10 78`. [measured]
- New request while the ECU waits for an ACK -> `9n` (not ready). [measured session 14]
- Frames that arrive between two adapter commands are lost (no buffering in plain ELM mode); a reply can then never be completed -> "timeout waiting for ECU reply". [measured module 0x03, session 33]

### 2.7 Keep-alive (A3) and disconnect (A8)

- Public sources: keep-alive at least about once per second (NI), vag-blocks every 500 ms, ecu_diagnostics after 1000 ms idle. [web-n]
- Tool policy: send `A3` only if no traffic for `KEEPALIVE_IDLE = 0.8 s` before a request, or as the "listen" action when waiting (plain-ELM mode cannot listen without sending). Reason from OBDCracker: an `A3` sent between the ECU's ACK and its answer can make the ECU drop the channel. [code, web-1]
- **ECUs send `A3` themselves** while waiting for the tester or between frames (`300: A3` mid-reply in sessions 14, 33, 62, 65). The tool ignores incoming `A3`/`A1` (`request()` skips `0xA1`, `0xA3`); vag-blocks instead answers a module `A3` with `A3`. No failure was traced to ignoring it. [measured, code, web-1]
- `A8` from the tester closes the channel; the ECU sends no reply to it in most cases (`NO DATA`), once it echoed `A8` (session 32). The ECU sends `A8` when it gives up (after missing ACKs). `request()` treats an incoming `A8` as "ECU closed the channel" unless a complete non-pending reply was already received. [measured, code]
- The gateway allows **one channel at a time**. A channel left open after an aborted run blocks new setups (`NO DATA`, or `D7` refused) for at least 15 s; `A8` on 0x740 cleared it here. `Channel.open()` therefore always sends `ATCRA`, `ATSH740`, `A8` first. [measured, web-1 OVMS]
- One engine channel died without warning after ~15 s / 11 group reads (`21 0C` and five `A3` unanswered). Cause unknown; reading fewer groups per channel avoids it. [measured session 34, hypothesis]

### 2.8 Response pending

`7F <sid> 78` means "busy, answer follows". `request()` ACKs it, clears the buffer and keeps listening (sending `A3` only if idle > 0.8 s). Seen on module 0x5A (`10 89 -> 7F 10 78`, twice, then the channel closed because the second frame could not be ACKed in time). Covered by the simulated-module test (`18 02 FF 00 -> 7F 18 78` then the codes). [measured, code]

## 3. KWP2000 services

Code: `audi_service/kwp.py` (read-only allowlist), `audi_service/coding.py` (the two write-type actions). `kwp.call()` refuses anything not in the allowlist **before** it reaches the bus: `10 89`, `1A`, `18`, `21`, `3E`. `14 FF 00` and `3B 9A` bypass `call()` and only run after a typed confirmation (`CLEAR <id>`, `RECODE <coding>`). [code, tests]

| Request | Reply | Meaning | Status on this car |
|---|---|---|---|
| `10 89` | `50 89` | startDiagnosticSession, VAG session 0x89 | works on every module that opened a channel except 0x5A (`7F 10 78`, then closed) [measured] |
| `1A 9B` | `5A 9B + record` | readEcuIdentification, VAG option 0x9B | works; layout below [measured] |
| `18 02 FF 00` | `58 n (code_hi code_lo status) x n` | readDiagnosticTroubleCodesByStatus, all groups (`FF 00`) | J502, cluster 0x07: works. MED9.1 engines 0x01, 0x15: `7F 18 12` [measured] |
| `18 00 FF 00` | `58 00` | same with status byte 00 | engines 0x01, 0x15: works (`58 00`, no codes) [measured]; tool falls back to it on `subFunctionNotSupported` [code] |
| `21 gg` | `61 gg + (formula a b) x 8` | readDataByLocalIdentifier = measuring group gg | works; cluster groups 7, 9 and J502 groups 18, 19 -> `7F 21 31` [measured] |
| `14 FF 00` | `54 FF 00` | clearDiagnosticInformation, all groups | J502: works, codes gone, learned sensors stay [measured F24] |
| `3B 9A ...` | `7B 9A` | writeDataByLocalIdentifier 0x9A = coding record | J502: works, no login [measured F22] |
| `3E` | `7E` | tester present | allowlisted, not used (A3 does the job at TP 2.0 level) [code] |

The meaning of the status byte in `18 xx FF 00` (00 vs 02) is not documented in the sources read; the tool only knows that MED9.1 rejects 02 and accepts 00. [measured; meaning open]

### 3.1 `1A 9B` identity record

Layout of the body after `5A 9B` (from kw1281test / ovtsuite, matches J502 exactly) [code, measured]:

| Offset | Length | Field | J502 example |
|---|---|---|---|
| 0 | 12 | part number, ASCII | `420910273   ` |
| 12 | 4 | software version, ASCII | `0030` |
| 16 | 1 | coding type: `03` = short coding | `03` |
| 17 | 3 | coding, 24-bit big-endian | `06 72 1A` = 422426 -> shown as `0422426` |
| 20 | 6 | workshop-code (WSC) field: bits 0-16 workshop code, 17-26 importer, 27-46 equipment number | `00 00 00 00 00 00` (masked) |
| 26 | .. | component text | `Reifendruck 3 H05` |

Engines and gateway use a different coding type byte (engine: `0x10`, long coding), so `parse_ident` leaves coding unparsed and `ident_fallback` only extracts part, SW and component at the same offsets. Writing coding to those modules would need a different record; the tool refuses (`build_same_coding_request` requires `03`). [measured, code]

### 3.2 Fault codes (`18 .. FF 00`)

Reply `58 <count> {code_hi code_lo status}`; code = VAG 5-digit decimal number. Example J502 before clearing [measured session 65]:
```
740: 11 00 04 18 02 FF 00
300: B2 | 21 00 08 58 02 05 F1 A4 | 12 08 A6 20
-> 2 codes: 0x05F1 = 01521 status 0xA4, 0x08A6 = 02214 status 0x20
```
01521 = "Sensor for Tire Pressure", 02214 = "Tire Pressure Warning: Defective" (Ross-Tech). Status-byte meaning not decoded with certainty; `0xE4 & 0x1F = 4` would match "no signal" [hypothesis, F18]. The status changed from E4/60 to A4/20 after the coding write and stayed during the learning drive. [measured F22, F23]

### 3.3 Measuring groups (`21 gg`)

Reply: `61 gg` then 3-byte fields `[formula, a, b]`. VCDS/K-line documentation shows 4 fields per group; **this car's engine (0x01) and cluster (0x07) return 8 fields** (reply length 0x1A = 26 = 2 + 24). Unused fields read `25 00 00`. [measured]

Example engine group 009, ignition on / engine off [measured session 14]:
```
61 09 | 41 83 B1 | 41 44 B1 | 36 00 00 | 36 00 00 | 25 00 00 | 25 00 00 | 25 00 00 | 25 00 88
field 1: formula 0x41 -> 0.01 * 0x83 * (0xB1 - 127) = 0.01 * 131 * 50 = 65.5 mm
field 2: 0.01 * 0x44 * 50 = 34.0 mm
```

Formulas the tool decodes (`kwp.FORMULAS`; everything else is shown raw `raw ff aa bb`):

| Formula (hex = gist decimal) | Value | Unit | Evidence |
|---|---|---|---|
| 0x01 = 1 | 0.2·a·b | rpm | engine/cluster `01 C8 13` = 760 rpm at idle [measured plausible] |
| 0x05 = 5 | a·(b−100)·0.1 | °C | coolant `05 0A B8` = 84 °C [measured plausible] |
| 0x06 = 6 | 0.001·a·b | V | cluster `06 64 8A` = 13.8 V with engine running [measured plausible] |
| 0x07 = 7 | 0.01·a·b | km/h | `07 64 00` = 0 km/h stationary |
| 0x36 = 54 | a·256 + b | count | engine group 009 fields 3-4 [meaning unknown] |
| 0x41 = 65 | 0.01·a·(b−127) | mm | engine group 009 fields 1-2; field 1 likely oil level [hypothesis F14] |

Other formula ids seen raw: 0x10, 0x11 (gist 17 = two ASCII chars; cluster `11 2D 2D` = "--"), 0x12, 0x13, 0x14, 0x15, 0x17, 0x19, 0x1A, 0x1B, 0x21, 0x24, 0x25 (empty field), 0x2C, 0x4F, 0x68. Formula table: mnaberez gist (copy of a Nefarious Motorsports post, partly garbled), https://gist.github.com/mnaberez/453fb349a9a46283ac4f789181b792ac . J502 groups use text-type fields (sensor id + "Status xxh"; group 16 "<id> Status 21h UB. iO 2.70bar"), see the TPMS learnings and F17/F20. [measured, web-1]

Not every group exists: `7F 21 31` (requestOutOfRange) for cluster 007 and 009, J502 18 and 19. The RS4-derived lead "cluster group 007 = oil level II" therefore does not apply to this car. [measured]

### 3.4 `14 FF 00` clear

`14 FF 00` -> `54 FF 00`, then `18 02 FF 00` -> `58 00`. On J502 it cleared 01521/02214 after the learning drive; the four learned sensor IDs stayed in groups 3/6/9/12. The ECU sent an `A3` right after the positive reply. [measured session 65, F24]

### 3.5 `3B 9A` coding write

Request layout (kw1281test `Tester.Kwp2000Diag.cs`, ovtsuite `diag/kwp2000.py`; derived from K-line captures, same application layer over TP 2.0) [web-n, code]:

```
3B 9A | WSC field (6, copied from 1A 9B [20:26]) | SW version (4 ASCII, [12:16]) | 03 | coding (3 bytes BE, [17:20])
```
`coding.build_same_coding_request()` builds all 16 bytes from a fresh `1A 9B` read; nothing is typed in. J502 (session 62): `3B 9A 00 00 00 00 00 00 30 30 33 30 03 06 72 1A` (WSC masked) -> `7B 9A` after ~0.6 s; identity read back 4 s later unchanged (coding 0422426, part, SW). Effect: the stored sensor IDs in groups 3/6/9/12 were cleared at once (learning mode), and the new wheel set was learned within ~13 min of driving. [measured F22, F23]

Session `10 89` was enough; **no login / security access (`27`) needed** on J502. [measured F22; matches F11 web-n]

Procedure guards in `coding.recode_same` [code]: dry run by default; refuses if the module's coding differs from `--expect`; refuses below 12.0 V; typed confirmation `RECODE <coding>`; after sending waits 4 s, opens a new channel, re-reads `1A 9B` and compares coding, part and SW; writes an `action` row with request/response hex.

### 3.6 Negative response codes seen

| Reply | NRC | Where | Source |
|---|---|---|---|
| `7F 18 12` | 0x12 subFunctionNotSupported | `18 02 FF 00` on MED9.1 engines 0x01, 0x15 | [measured sessions 37, 38, 40, 41] |
| `7F 21 31` | 0x31 requestOutOfRange | group does not exist (cluster 007/009, J502 18/19) | [measured] |
| `7F 10 78` | 0x78 responsePending | `10 89` on module 0x5A | [measured session 33] |
| `7F xx 11` | 0x11 serviceNotSupported | only in the simulated module | [code] |
| `7F 3B 33` | 0x33 securityAccessDenied | expected if a module needs login; not seen | [code, hypothesis] |
| `D7` (setup) | channel refused | setup while a stale channel was open | [measured session 24] |

`kwp.NRC` names 0x10, 0x11, 0x12, 0x22, 0x31, 0x33; `uds.NEGATIVE` adds 0x13 and 0x78. [code]

## 4. K-line: KW1281 and KWP2000 verdict

- KW1281: after 5-baud init at the module address (odd parity) the ECU sends `55 01 8A`, the tester returns `75` (~0x8A), and from then on **every byte except the block end `03` must be acknowledged with its complement** within a few ms (kw1281test waits 2 ms; J2818 range 1-50 ms). Group read: title `0x29`, response title `0xE7` with 4 triplets. [web-n: blafusel.de, kw1281test]
- The STN's 5-baud engine is the ISO one: after ~KB2 it waits for the inverted address (`STITW` R4 = 51 ms), which a KW1281 ECU never sends; the OBDLink manual has no per-byte complement mode, no KW1281, no raw K-line UART. So KW1281 on the OBDLink EX is a **firmware limitation**, not a missing transceiver. Tools that do KW1281 (kw1281test) need a dumb FTDI KKL cable. [web-n: FRPM rev F full-text search, kw1281test README]
- KWP2000 on K-line (ISO 14230, key bytes like `EF 8F`, even parity, inverted address returned) fits the STN engine and would be configurable (`ATSP4`/`STP 24`, `ATIIA`, `STIIAP E`, `ATKW0`, `STPBR 10400`). Not shown done on an OBDLink anywhere. [web-1 + inference]
- On this car: no key bytes on any address with any init (§1). Ross-Tech lists only CAN interfaces for the R8 and no K-line modules; VCDS calls it "42 (1K0)". Verdict: **the R8 has nothing on K-line; do not spend time here.** The B7 A4 is a mixed CAN + K-line car; do not transfer its behaviour to the R8. [measured, web-n]

## 5. UDS attempts

`uds.py`: ISO-TP in raw mode (`ATSP6 ATCAF0`, own reassembly), adapter sends flow control (`ATCFC1 ATFCSM1 ATFCSD300000`), services `22` (read DID, e.g. F187 part number, F190 VIN), `19 02 mask` (DTCs) and `3E` only; single-frame requests only. CLI `modules`, `read-did`, `uds-dtc`. [code]

Result: scan 0x700-0x7FF found **0 modules**, also with an accept-all filter; `22 F1 87` on 0x7E0 silent. The R8 (2008) predates UDS at VAG (UDS arrives with later MQB/MLB-evo cars; ediabaslib limits TP 2.0 to "cars until 4.2012"). The UDS code is kept for other cars and is irrelevant here. [measured session 4, F7, web-1]

## 6. Stale or conflicting statements in the repo (as of 2026-12-13)

| Statement | Where | Reality |
|---|---|---|
| "Adaptive timing ends listens too early. Fix: ATAT0" | `tp20.py` module docstring | Code uses `ATAT1`; `ATAT0` lost the channel on the car (session 31). Docstring is outdated. |
| `CONFIG_B` with `ATAT0` | plan `2026-12-13-tp20-protocol-b-oil.md`, Task 2 | Superseded by `ATAT1` for the same reason. |
| `configure()` issues `ATSP6, ATCAF0, ATCFC0, ATV1, ATAT0, ATR1, ATST32, STCMM1` | research report | Old code; now protocol B without `STCMM1`. |
| "STCMM1 caused CAN ERROR; batched setup got no D0" | `tp20.py` comments, test docstring, task-1 log | Raw traffic shows those runs never applied protocol B (config sent as one string, answered `?`); not a valid test (see 01 §7.1). |
| "Fixed in code with ATV1 and STCMM 1" / STN fixes STBC, STCMM | `docs/tpms-recode-plan.md` adapter section, F8 | `ATV1` is in use; `STCMM1`/`STBC1` are opt-in and unused. The real fix was protocol B. |
| "after a while protocol B gives CAN ERROR; an OBD request in protocol 6 brings replies back" | task-1 log decision note | The CAN ERRORs were the `?` misconfiguration; the "wake" run simply configured correctly. |
| 0x7EA = second MED9.1 vs "likely transmission" | research report vs DB module `can:7E2` | Open. |
| "VW modules reply with 0x740 as the tester's TX id" | jazdw, research notes | Only the engine; each module assigns its own id. |
| Cluster group 007 = oil level II (RS4) | research report | `7F 21 31` on this car's 0x07. |
| `kwp.py` decodes only IDs 1, 5, 6, 7 | research report | Now also 0x36 and 0x41. |
| tp20 docstring: "~15-20 ms serial round trip" | `tp20.py` | That is OBDCracker's figure; this code measures ~200 ms per command (see 01 §5). |
| Gateway `1K0 907 530 P` | public autoscan of another 2008 R8 | This car reports `1K0907530L`. |

## Sources

- Code: `audi_service/obd.py`, `tp20.py`, `kwp.py`, `coding.py`, `uds.py`, `discover.py`, `cli.py`; `tests/test_tp20.py`, `tests/test_obd.py`, `tests/test_monitor.py`.
- Car data: history DB (`session`, `io_log` sessions 2-66, `dtc_read`, `action`, `finding` F7, F9-F11, F14-F24), `local/logs/2026-12-13-*.txt`.
- Docs: `reports/VAG diagnostics on OBDLink EX.md`, `research_notes/VAG diagnostics on OBDLink EX/*.md`, `docs/tpms-recode-plan.md`, `docs/superpowers/plans/2026-12-13-tp20-protocol-b-oil.md`, `docs/database.md`.
- Web: https://jazdw.net/tp20 ; https://github.com/jazdw/vag-blocks ; https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs ; OVMS TP 2.0 thread https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC ; https://github.com/gmenounos/kw1281test ; https://github.com/bbear3d/ovtsuite ; https://www.blafusel.de/obd/obd2_kw1281.html ; https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42) ; https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42)_Tire_Pressure_Monitoring_System ; OBDLink FRPM rev F https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf ; SAE J2819 (not read).
