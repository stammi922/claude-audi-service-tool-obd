# OBDLink EX (STN2232) adapter: what works, what failed, and why

The OBDLink EX is a USB (FTDI) adapter with an STN2232 chip that emulates an ELM327 v1.4b and adds ST commands. On this car (2008 Audi R8 type 42) it handles generic OBD-II on ISO 15765 (protocol 6) and VW TP 2.0 on raw 11-bit CAN when switched to user protocol B (`ATPBC001`, `ATSPB`) with variable DLC (`ATV1`). Everything goes through one serial command/response loop; the adapter only sees CAN frames during the listen window of the command it is running. That single fact explains most TP 2.0 failures and timing rules below.
Confidence tags used throughout: **[measured]** = seen on this car/adapter (history DB `data/audi_service.sqlite`, `local/logs/`), **[code]** = what the repo code does, **[web-1]/[web-n]** = one / several web sources, **[hypothesis]** = inference not yet tested.

## Key facts

- Port: first match of `/dev/cu.usbserial*` then `/dev/ttyUSB*`, here `/dev/cu.usbserial-<ADAPTER_SERIAL>`; the adapter answers at **115200 baud** (first value tried). [measured, code]
- Identity: `ATI` -> `ELM327 v1.4b`, `STI` -> `STN2232 v5.12.4`, `STDI` -> `OBDLink EX r2.7.1`, `STSN` -> `<ADAPTER_SERIAL>`. [measured]
- `ATRV`: `0.0V` on USB only (no car), 11.7-12.1 V ignition on / engine off, 13.9-14.2 V engine idling. [measured]
- Generic OBD-II: `ATSP6` (or auto `ATSP0`), header `7DF`, answers from `7E8` and `7EA`. Needs ignition on: with ignition off the adapter says `UNABLE TO CONNECT`. [measured]
- TP 2.0 only works in **user protocol B** (`ATPBC001` + `ATSPB`), not in `ATSP6` + `ATCAF0`. In protocol 6 no module ever answered the 0x200 channel setup; in protocol B the engine answered at the first try. [measured, F7, session 4 vs session 6]
- The configuration that works (now `tp20.CONFIG`): `STFAC ATPBC001 ATSPB ATH1 ATS0 ATCAF0 ATCFC0 ATV1 ATAT1 ATR1 ATST32`, plus `ATST05` only around the setup frame. [measured, code]
- Receive filter matters in protocol B: `ATCRA2xx` for the setup reply, then `ATCRA300` **before** `A0`. With the filter cleared (`ATCRA`), the `A1` reply was not shown. [measured, session 30 vs 31]
- One command costs ~200 ms in this codebase (pyserial `read(256)` with a 0.2 s timeout); frames that arrive between two commands are lost. TP 2.0 still works because the gateway and modules tolerate it, but long or interrupted multi-frame replies get lost. [measured timestamps; cause = code analysis]
- `STCMM1` and STN batching (`STBC1`, `<frame>|STM`) were thought to break things on this car. The raw traffic shows those tests were confounded (the config line was sent as one string and answered `?`). They have **not** been tested cleanly. [measured, io_log sessions 17-19]
- K-line (KW1281) cannot work on an STN by design (no per-byte complement handshake); irrelevant here because nothing on the R8 answers on K-line. [web-n, measured]

## 1. Opening the adapter

Code: `audi_service/adapter.py` (`find_port`, `Adapter.open`).

| Step | Command | Why | Source |
|---|---|---|---|
| Find port | glob `/dev/cu.usbserial*`, then `/dev/ttyUSB*`; or `--port` / `AUDI_SERVICE_PORT` in `.env` | The EX shows up as an FTDI usbserial device on macOS | [code] |
| Baud probe | try `115200, 38400, 500000, 9600`; for each send `ATZ` (2.5 s timeout) and accept if a line contains `ELM` | EX default is 115200 and answers on the first try | [code, measured] |
| Reset | `ATZ` | Clears every setting a crashed earlier run left behind (protocol B, filters, headers). Important: settings do not survive into the next CLI run | [code; consequence measured, see §7] |
| Echo off | `ATE0` | Otherwise every reply starts with the command | [code] |
| Linefeeds off | `ATL0` | Lines end in `\r` only | [code] |
| Spaces off | `ATS0` | Replies look like `7E8064100BF9FE813`; parsing relies on this | [code] |
| Headers on | `ATH1` | Needed to know which CAN id answered (7E8 vs 7EA; 300 vs 2xx) | [code] |
| Auto formatting on | `ATCAF1` | Default for OBD-II; the TP 2.0 and UDS setups switch it off | [code] |
| Identify | `ATI`, then `STI`; if `STI` does not answer `?`, also `STDI`, `STSN` and set `is_stn = True` | Distinguish STN (OBDLink) from plain ELM327 clones | [code] |

`Adapter.cmd()` writes `command + "\r"`, reads until the buffer ends in the `>` prompt, strips the echo line and returns the non-empty lines. A missing prompt within the timeout (default 3 s) raises `AdapterError`. Every tx/rx line is passed to an optional `on_io` hook, which the recorder stores in the `io_log` table of the history DB. [code]

`Adapter.request()` (OBD helper) raises `NoData` on `NO DATA`, `UNABLE TO CONNECT`, `BUS INIT`, `CAN ERROR`, `BUS BUSY` or `?`, and strips the CAN id: odd length -> 3 hex chars (11-bit), even -> 8 hex chars (29-bit). [code]

### Identification output (measured, 2026-12-13)

```
Port:      /dev/cu.usbserial-<ADAPTER_SERIAL> @ 115200 baud
Device     OBDLink EX r2.7.1          (STDI)
Chip       STN2232 v5.12.4            (STI)
Elm        ELM327 v1.4b               (ATI)
Serial     <ADAPTER_SERIAL>           (STSN)
Voltage:   12.1 V                     (ATRV)
```

vag-blocks additionally uses `ST MFR` and `AT @1`; this project does not. [web-1: jazdw vag-blocks tp20.cpp]

## 2. Voltage (`ATRV`) and what it means

`ATRV` returns e.g. `12.1V`; `Adapter.voltage()` parses it to a float or `None`. It measures OBD pin 16 (battery) at the adapter. [code]

| Reading | Meaning on this car | Used as a gate where | Source |
|---|---|---|---|
| `0.0V` | Adapter on USB only, not plugged into the car | `cli._require_power`: below 6 V -> "plug into the car and switch ignition on" | [measured session 1, code] |
| ~12.1 V, ignition **off** | Battery present but OBD does not answer (`UNABLE TO CONNECT`, `NO DATA` on CAN 11/500 and 29/500) | voltage alone does not tell ignition state | [measured session 2] |
| 11.7-12.1 V, ignition on, engine off | All diagnostics work. Voltage sags ~0.1 V per few minutes of testing (12.1 -> 11.7 V over ~8 min) | `discover.MIN_VOLTS = 11.0` | [measured sessions 5-24] |
| 13.9-14.2 V, engine idling | Alternator charging; preferred state for long sessions and writes | `coding.MIN_VOLTAGE = 12.0` for the coding write | [measured sessions 25-66, code] |

Every CLI car command records `ATRV` at session start and end (`session.voltage_start/_end`). [code]

## 3. AT/ST commands used, and why

### 3.1 Generic OBD-II (`obd.py`, `cli._connect_car`)

| Command | Purpose | Note |
|---|---|---|
| `ATSP0` / `ATSP6` | Protocol auto / ISO 15765-4 CAN 11-bit 500k | Auto search lands on "ISO 15765-4 (CAN 11/500)" [measured] |
| `ATDP` | Print the protocol found | Recorded as `obd:protocol` |
| `0100` | Supported PIDs 01-20; also triggers the protocol search (10 s timeout) | |
| `ATSH7DF` | Functional request header (used in manual tests) | Both ECUs answer |
| `ATH1` + `ATS0` + `ATCAF1` | Headers shown, no spaces, adapter adds/strips the ISO-TP PCI | Multi-frame replies (VIN) still arrive as raw ISO-TP frames with headers; `obd.read_vin` reassembles them |

### 3.2 VW TP 2.0 (`tp20.py`)

`tp20.CONFIG = ("STFAC", "ATPBC001", "ATSPB", "ATH1", "ATS0", "ATCAF0", "ATCFC0", "ATV1", "ATAT1", "ATR1", "ATST32")`; replies of `?` are ignored so the same list runs on a plain ELM. [code]

| Command | Meaning | Why it is there | Evidence |
|---|---|---|---|
| `STFAC` | Clear all STN filters (pass/block/flow) | Stale filters from earlier commands narrow what the adapter shows | [web-1: OBDLink FRPM; code] |
| `ATPBC001` | User protocol B parameters: options byte `C0` = 11-bit TX id, variable DLC, 11-bit RX id, no formatting; baud divisor `01` = 500 kbit/s | Raw CAN without any ISO 15765 behaviour | [web-1: ELM327 datasheet PB/PP 2C-2D; measured works] |
| `ATSPB` | Select user protocol B | **The fix that made TP 2.0 work.** In `ATSP6` + `ATCAF0` the gateway never answered | [measured: session 4 (protocol 6) all silent; session 6 (protocol B) D0 at once] |
| `ATH1` | Show CAN ids | Needed to tell 0x2xx setup replies from 0x300 data | [code] |
| `ATS0` | No spaces | Parser expects `300B1` style lines | [code] |
| `ATCAF0` | CAN auto formatting off | No PCI byte added or stripped; TP 2.0 has its own framing | [web-n; code] |
| `ATCFC0` | No automatic ISO-TP flow control | Adapter must not answer 0x300 frames with `30 xx xx` | [code; harmless in protocol B] |
| `ATV1` | Variable DLC | Without it ELM/OBDLink pad every frame to 8 bytes; the TP 2.0 setup frame must be DLC 7, `A3`/`A8`/ACKs are DLC 1 | [web-n: ELM datasheet, FRPM "OBDLink still adds padding bytes ... use ATV1"; measured `ATD1` showed DLC 7 on the wire] |
| `ATAT1` | Adaptive receive timing on | With `ATAT0` + `ATST32` the adapter held the line ~800 ms after `10 89`, the ECU's frame went un-ACKed, the ECU repeated `50 89` three times, sent `A3`, then `A8` (closed) | [measured: session 31 (ATAT0) failed, session 32 (ATAT1) worked] |
| `ATR1` | Responses on | In plain-ELM mode each sent frame doubles as the listen window | [code] |
| `ATST32` | Receive timeout 0x32 x 4 ms = ~205 ms | Long enough for multi-frame replies after a request | [measured] |
| `ATST05` (setup only) | ~20 ms timeout | With `ATST32` the gateway's D0 repeats keep the adapter listening ~1.2 s (11 copies) and `A0` is then too late. With `ATST05` the command returns after the first `D0` | [measured: sessions 6, 10, 12 (11x D0, A0 -> NO DATA) vs 13, 14 (1x D0, A1 received)] |
| `ATSH<id>` | Transmit header: `200` for setup, then the TX id the module assigned (e.g. `740`, `322`) | `Channel._header()` caches the last header to save a round trip | [code] |
| `ATCRA<id>` | Receive filter: `2xx` (0x200 + dest) during setup, `300` after | Cleared filter before `A0` -> `A1` not shown; `ATCRA300` before `A0` -> `A1` received | [measured sessions 30/31; code comment] |
| `ATCRA` (no arg) | Reset the hardware filter | Used before the stale-channel close `A8` on `740` | [code] |
| `ATR0` / `ATR1` | Responses off/on around the leading frames of a multi-frame request | With `ATR0` the adapter does not wait ~ATST after each `0x2n` frame | [code; measured in the coding write, session 62] |
| `STCMM1` | STN CAN monitor mode 1 = normal node that ACKs frames | Recommended by OBDCracker for TP 2.0 on the same firmware; **opt-in only** (`configure(batch=True)`) | [web-1; car test confounded, see §7] |
| `STBC1` | STN command batching: `<frame>|STM` = send then monitor in one serial command | Avoids the serial gap between sending and listening; **opt-in only** | [web-1: OBDCracker; car test confounded, see §7] |

Commands tried in manual tests but not used by the tool: `ATD1` (show DLC; useful once to verify DLC 7 but it breaks `parse_frames`, which expects `id + data`), `ATCF200` + `ATCM600` (one wide filter 0x200-0x3FF), `ATCSM0` (ELM "CAN silent monitoring off" = adapter ACKs), `STPX h:<id>, d:<hex>` (STN send with inline header). None of these produced a reply where the plain path did not; see §7. [measured sessions 7, 11, 12]

### 3.3 UDS on ISO-TP (`uds.py`)

`uds.setup()`: `ATSP6 ATH1 ATCAF0 ATCFC1 ATFCSM1 ATFCSD300000 ATAT1 ATST19`; per request `ATSH<tx>` and `ATFCSH<tx>`; requests are padded to 8 bytes (`02 22 F1 87 00 00 00 00`). `ATFCSM1` + `ATFCSD300000` = user-defined flow control frame `30 00 00` (clear to send, no block limit, no gap), `ATST19` = ~100 ms. `teardown()` restores `ATCAF1 ATFCSM0`. Result on this car: **no module answered** anywhere in 0x700-0x7FF, also with an accept-all filter. Expected for a 2008 KWP2000/TP 2.0 car. [code, measured session 4, F7]

### 3.4 K-line (tried by hand, not in the tool)

`ATSP4` (5-baud) with `ATIIA01` / `ATIIA17` / `ATIIA19`, `ATKW0`, `ATIB10`, header `81 xx F1` -> `BUS INIT: ...ERROR`, `ATKW` shows `1:-- 2:--` (no key bytes at all). `ATSP3` + `ATIIA33` and `ATSP5` (fast init) also failed. [measured session 4; research_notes/.../kline_kw1281_stn.md]

## 4. Raw CAN frames: sending, receiving, monitoring

### 4.1 Plain mode (what the tool uses on this car)

- Send: `ATSH<id>` once, then the data bytes as hex, e.g. `01C00010000301`. With `ATV1` the DLC equals the number of bytes. [code, measured]
- Receive: with `ATR1` the adapter listens after sending until `ATST`/adaptive timing expires and prints one line per received frame that passes `ATCRA`: `300B1` = id `300`, data `B1`. With `ATD1` the DLC digit is inserted: `3001B1`, `201700D00003400701`. [measured]
- `tp20.parse_frames()` accepts only odd-length hex lines (3 hex id + whole bytes) -> `(id, bytes)`. Lines like `OK`, `NO DATA`, `CAN ERROR` are dropped; `CAN ERROR`/`BUS ERROR` raise `TP20Error` in `_xfer`. [code]
- **A plain ELM cannot listen without sending.** `_xfer(data=None)` returns `[]` in plain mode; when the tool needs to wait for more frames it sends `A3` (keep-alive) to open a new listen window. [code]
- Frames sent back-to-back without waiting for an ECU reply (leading `0x2n` frames of a long request) are sent with `ATR0`, then `ATR1` before the last frame. Seen on the car: `ATR0` -> `2200103B9A......` (empty reply) -> `23..........` (empty) -> `ATR1` -> `14........` -> `300B5`. [measured session 62]

### 4.2 Batched STN mode (implemented, opt-in, not validated on the car)

- `STBC1` enables batching; then one serial line `<frame>|STM` transmits the frame and immediately starts monitoring (`STM`). `Adapter.monitor()` reads complete lines until a `stop(lines)` predicate is true or the window ends, then writes any character (`X`) to stop monitoring, waits for `>` and drops the `STOPPED` line. If the adapter ends by itself (e.g. `CAN ERROR` + `>`), no interrupt is sent. [code, tests/test_monitor.py]
- Plain `STM` (no frame) listens without sending, which a plain ELM cannot do. [code]
- Requires `STCMM1` so the adapter ACKs frames while monitoring; in silent monitor mode (`STCMM0`, default) the module does not see a CAN ACK and repeats the frame until it reports an error. [web-1: OBDCracker docs/design/tp20-stn-listen.md; FRPM]
- Selected by `tp20.configure(a, batch=True)`; the CLI always calls `configure(a)` with `batch=False`, so the car only ever ran plain mode. [code]

### 4.3 Monitoring the bus

`ATMA` showed **no traffic at all** on the OBD-socket CAN while no tester talked (session 4). This is expected: the gateway isolates the internal buses and the diagnostic CAN is silent until a tester speaks. Note `ATMA` obeys `ATCRA`/`ATCF`/`ATCM` filters, so a stale filter can also fake silence. [measured; web-1: ELM datasheet]

## 5. Timing: what the serial loop costs and what the car tolerates

All times are from `io_log` timestamps (history DB) unless noted.

| Item | Value | Source |
|---|---|---|
| Round trip of any AT command (`OK` reply) | ~200-205 ms | [measured] |
| Reply that ends in `NO DATA` with `ATST32` | ~400-410 ms | [measured] |
| Cause of the ~200 ms floor | `Adapter.cmd` calls `ser.read(256)` on a port opened with `timeout=0.2`; pyserial returns after 256 bytes or 0.2 s, so nearly every read waits the full 0.2 s even after `>` arrived | [code analysis; hypothesis that reading `in_waiting` / `read_until(b">")` would cut this to ~15-20 ms, the figure OBDCracker reports for the same firmware [web-1]] |
| Gateway: gap from `D0` received to `A0` sent that still worked | ~610 ms (`D0` at .945, `A0` at 01.555; three commands in between) | [measured session 13] |
| Gateway: how long it repeats `D0` waiting for `A0` | ~1.1-1.2 s, about 11 copies (~every 100 ms), then gives up; `A0` after that -> `NO DATA` | [measured sessions 6, 10, 12] |
| ECU: un-ACKed data frame | repeated 3 times within ~0.8-1 s, then `A3` and/or `A8` (channel closed) | [measured sessions 31, 33 (module 0x5A)] |
| ECU: ACK sent ~200 ms after its last frame (ATAT1) | accepted | [measured session 32 and all later sessions] |
| Stale channel lifetime | still blocking 15 s later (setup -> `NO DATA`, once `D7`); `A8` on 0x740 clears it | [measured sessions 8, 10, 24] |
| Engine channel lifetime under steady traffic | one channel died after ~15 s / 11 group reads (no reply to `21 0C`, no `A1` to `A3`) | [measured session 34; cause unknown] |
| Coding write: final frame -> `7B 9A` | ~600 ms; the module first ACKs (`B5`), tool sends `A3` twice, reply arrives with the second `A1` | [measured session 62] |
| Full TP 2.0 sweep of logical ids 0x00-0xEF | ~8.7 min (each absent id: ~6 commands x 200 ms) | [measured session 33] |

**The consequence of the serial gap (measured):** frames that arrive while no command is listening are lost, the adapter has no buffer for them in plain mode. Module 0x03 (vag-scan, session 33) answered `1A 9B` with `B2`, then sent its own `A3`; the tool answered with `A3`, and during that ~200 ms round trip the ECU sent seven `0x2n` data frames that were never seen; only the final `18 20` arrived, so the reply could not be reassembled ("timeout waiting for ECU reply"). The same pattern likely explains the other modules that opened a channel but returned no identity (0x05, 0x14, 0x20, 0x21, 0x2A: timeout; 0x07, 0x5A: "ECU closed the channel"). For 0x5A the traffic shows the variant where the ECU's second `7F 10 78` frame arrived inside a listen window, could not be ACKed in time, was repeated three times and the module sent `A8`. Not checked module by module. [measured 0x03 and 0x5A, rest hypothesis]

## 6. Command sequences that worked (copy these)

### 6.1 OBD-II

```
ATZ  ATE0  ATL0  ATS0  ATH1  ATCAF1      (Adapter.open)
ATSP6  ATH1  ATSH7DF
0100   -> 7EA064100BF9FE083 | 7E8064100BF9FE813
```
Two ECUs answer (engine on 7E8, a second ECU on 7EA; whether that is the second MED9.1 or the transmission is open, see 02 §1). [measured sessions 9, 24]

### 6.2 TP 2.0 channel to the engine and one measuring block (manual, `raw` command, ignition on)

Every token must be a separate argument to `audi-service raw` (see §7.1).

```
STFAC ATPBC001 ATSPB ATH1 ATD1 ATCAF0 ATV1 ATR1
ATCRA  ATSH740  A8                 -> NO DATA          (close a stale channel; no reply expected)
ATST05 ATSH200  ATCRA201
01C00010000301                     -> 201 7 00D00003400701       (D0: tester TX 0x740, ECU TX 0x300)
ATSH740 ATCRA300 ATST32
A00F8AFF4AFF                       -> 300 6 A10F8AFF4AFF
1000021089                         -> 300 1 B1 | 300 5 1000025089   (ACK, then 50 89)
B1                                 -> NO DATA          (our ACK; no reply expected)
1100022109                         -> 3001B2 | 300821001A61094183B1 | 3008224144B136000036
                                      | 30082300002500002500 | 3001A3 | 30081400250000250088
                                      (id 300, DLC digit, then data: 21 00 1A 61 09 ..., 22 ..., 23 ..., ECU A3, 14 ...)
B5                                 (the correct ACK for ECU frame 0x14; the manual run sent B4, see §7.4)
A8
```
[measured session 14; DLC digits shown because `ATD1` was on]

### 6.3 What the tool sends for one channel (plain mode, as recorded for J502, logical id 0x29)

```
STFAC ATPBC001 ATSPB ATH1 ATS0 ATCAF0 ATCFC0 ATV1 ATAT1 ATR1 ATST32   (configure)
ATCRA  ATSH740  A8                  -> NO DATA        (stale-channel close)
ATCRA229  ATST05  ATSH200
29C00010000301                      -> 22900D00003220301   (tester TX 0x322)
ATST32  ATCRA300  ATSH322
A00F8AFF32FF                        -> 300A10F8AFF4AFF
ATCRA300
1000021089                          -> 300B1 | 3001000025089
B1                                  -> NO DATA
1100021A9B                          -> 300B2 | 8 data frames (0x21..0x27, 0x18)
B9                                  -> NO DATA
...
A8
```
[measured session 62]

## 7. What failed, and why

### 7.1 `raw` with a quoted multi-command string -> `?` -> every later result is meaningless

Sessions 17, 18, 19, 22, 23, 26 and 27 passed the protocol-B setup as one quoted argument (`"STFAC ATPBC001 ATSPB ... A8"`). The adapter received it as one line and answered `?`, so protocol B was never selected; `Adapter.open()` had just done `ATZ`, so the adapter was in its default protocol. Every one of those sessions then reported `CAN ERROR` on the setup frame. These are the **only** sessions in the whole DB with `CAN ERROR`. [measured: `io_log` text `?` right after the combined line; `CAN ERROR` count per session]

Consequences for conclusions written elsewhere:
- "STCMM1 caused CAN ERROR" (session 17), "batched `frame|STM` got no D0" (sessions 18, 19), "ATAT0 breaks the setup" (session 22), and "after a while protocol B gives CAN ERROR; a protocol-6 OBD request first brings replies back" (sessions 23-24) all come from these confounded runs. They are **not evidence**. The tool's defaults (no `STCMM1`, no batching) are safe because plain mode is proven, not because the alternatives are proven bad. [analysis]
- The `ATAT0` problem is still real, but from a clean run: session 31 (properly configured, `ATAT0`) lost the channel after `10 89`; session 32 (`ATAT1`) worked. [measured]

### 7.2 Protocol 6 + `ATCAF0` for TP 2.0: gateway silent

Before the switch, setups `[dest C0 00 10 00 03 01]` on 0x200 with `ATSP6`, `ATCAF0`/`ATCFC0`, `ATCRA201`/`2XX`, `STFAP 200,700` and `STPX` got no reply for any dest 0x00-0x7F, also DLC 8 padded. Cause not isolated; leading hypotheses were padding to DLC 8 without `ATV1` and a PCI byte inserted by `STPX` in legislated-CAN mode. Switching to protocol B fixed it on the first try. [measured session 4; hypotheses from research_notes/.../tp20_can.md, web-1 FRPM]

### 7.3 Setup timing and stale channels

- `ATST32` during setup: adapter keeps listening while the gateway repeats `D0`; `A0` is sent after the gateway gave up -> `NO DATA`. Fix: `ATST05` for the setup frame only. [measured]
- A channel left open (or half-open) by an aborted run: next setup -> `NO DATA` (sessions 7, 8, 25) or `D7` refused (session 24: `20100D70003400701`). Fix: `ATCRA`, `ATSH740`, `A8` before every setup (`Channel.open`). In the recorded sessions after that change, setups failed only for ids where no module exists. [measured]
- 0x740 is only the engine's TX id. A stale channel to another module (e.g. J502 on 0x322) is not closed by `A8` on 0x740. [hypothesis; not observed to cause a problem]

### 7.4 ACK numbering errors

In a manual run the ECU's last frame was `0x14` (seq 4) and the tester sent `B4`; the ECU repeated the `0x14` frame twice. The correct ACK is `B(seq+1)` = `B5`. A new request sent while the ECU still waited for its ACK was answered `0x92` (op 9 = "ACK, not ready"). [measured session 14; rule from web-n]

### 7.5 STPX and wide filters in protocol B (inconclusive)

`ATCF200` + `ATCM600` with `STPX h:740, d:...` got `NO DATA` everywhere (sessions 7 and 11). Session 7 was blocked by a stale channel; session 11 sent `A8` first and still got nothing, while the plain `ATSH`/hex path worked 20 s later. Not isolated whether `STPX` or the `ATCF/ATCM` filter was the problem. Avoid both; the plain path works. [measured]

### 7.6 Another process on the port

Another agent session held the serial port during probing on 2026-12-13 and replies became garbage. Only one process may open the port; check with `pgrep -fl audi-service` before any car step. [measured, note 2026-12-13 11:40]

### 7.7 K-line

5-baud and fast init never returned key bytes (§3.4). The STN's ISO 5-baud state machine also cannot do KW1281: after sending ~KB2 it waits for the inverted address (`STITW` R4 = 51 ms), which a KW1281 ECU never sends, and no ST command implements the per-byte complement handshake. KW1281 needs a "dumb" FTDI KKL cable (kw1281test). Parity side note: STN default init-address parity (`STIIAP`) is none, so `ATIIA17` went out with the wrong parity for KW1281. Irrelevant on the R8, a CAN-diagnostics car. [web-n: FRPM, blafusel.de, kw1281test; measured silence]

## 8. Open questions for the adapter

- Clean retest of `STCMM1` + `STBC1` batching in protocol B (one token per argument). If it works it should fix the lost-frame problem of §5 (modules 0x03, 0x05, 0x07 ...). [open]
- Replace the 200 ms read loop in `Adapter.cmd` with a prompt-driven read; would speed up every command ~10x and shrink the lost-frame window. [hypothesis]
- Whether `A8` should be sent to the TX id of the module last used, not just 0x740, for the stale-channel close. [open]

## Sources

- Code: `audi_service/adapter.py`, `tp20.py`, `uds.py`, `obd.py`, `cli.py`, `discover.py`; tests `tests/test_tp20.py`, `tests/test_monitor.py`.
- Raw traffic: history DB `io_log` sessions 5-66 (2026-12-13); `local/logs/2026-12-13-task1-retest.txt`, `-task2.txt`, `-task3-vag-scan.txt`.
- Findings: F7 (only generic OBD on the socket), F8 (ATV1/STCMM1/STBC hypothesis), F12 (coding writes not a hardware limit), F15/F22 (TP 2.0 + write work on this adapter).
- Web: OBDLink Family Reference and Programming Manual rev F, https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf ; ELM327 datasheet, https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf ; vag-blocks, https://github.com/jazdw/vag-blocks ; OBDCracker, https://github.com/DaSonOfPoseidon/OBDCracker ; PoloCornering, https://github.com/victorwitkamp/PoloCornering ; kw1281test, https://github.com/gmenounos/kw1281test ; research notes in `research_notes/VAG diagnostics on OBDLink EX/`.
