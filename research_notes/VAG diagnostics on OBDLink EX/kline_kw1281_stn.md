# VAG K-line diagnostics (KW1281, KWP2000 on ISO 14230) and the OBDLink EX (STN, ELM327 v1.4b emulation)

Research date: 2026-12-13. Primary sources: the OBDLink Family Reference and Programming Manual (FRPM, revision "FRPMF", 78 pages, downloaded from https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf, which https://www.obdlink.com/frpm/ redirects to); the blafusel.de KW1281 page; the source of gmenounos/kw1281test (master, commit 43af848, Dec 2026) — https://github.com/gmenounos/kw1281test.

Our lab context (not re-tested): 2008 Audi R8 4.2, OBDLink EX. 5-baud init (ATSP4, ATIIA 01/17/19, ATKW0, ATIB10) gives "BUS INIT: ...ERROR" and ATKW shows "1:-- 2:--". ATSP3 + ATIIA33 and ATSP5 fast init also fail. CAN OBD works.

## KW1281 protocol: init, key bytes, block format, complement echo, timing, group read

### Takeaway
KW1281 (SAE J2818 "Keyword Protocol 1281") is a byte-handshaked block protocol. After a 5-baud address init, the ECU sends 55 01 8A. The tester returns ~8A = 75, and from then on **every byte except the block end 03 is acknowledged by the receiver with its bitwise complement**, in both directions, within a few ms. Group reading is title 0x29, and the response title is 0xE7 with 4 triplets (formula ID, a, b).

### Cited Findings
- 5-baud wake-up: the controller address (e.g. 0x01 = engine) is sent at 5 baud (200 ms per bit). Framing is 1 start bit, 7 data bits LSB first, **odd parity**, and 1 stop bit — [blafusel.de KW1281](https://www.blafusel.de/obd/obd2_kw1281.html)
- kw1281test bit-bangs the 5-baud address byte through the serial break line. It uses odd parity for KWP1281 and **even parity for KWP2000** ("False for odd parity (KWP1281), true for even parity (KWP2000)"). Utils.AdjustParity computes bit 7 as parity over the 7 low bits — [kw1281test KwpCommon.cs / Utils.cs](https://github.com/gmenounos/kw1281test)
- ECU response to the wake-up: `55` (sync), `01` (keyword LSB), `8A` (keyword MSB). The tester then sends `75` (= 0xFF − 0x8A) — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- kw1281test computes the protocol version as `((KB2 & 0x7F) << 7) + (KB1 & 0x7F)`, so 01 8A → 1281. It waits 25 ms, then writes ~KB2. **Only if the version is ≥ 2000 (KWP2000) does it then read the inverted address from the ECU.** For KW1281, no inverted address is expected, and the ECU starts sending its identification blocks — [kw1281test KwpCommon.cs WakeUpNoRetry](https://github.com/gmenounos/kw1281test)
- Baud rate: the ECU may use 4800, 9600 or 10400 baud. blafusel recommends listening at 4800 and, if `55 01 8A` is not seen, retrying 9600 and then 10400 — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html). kw1281test's troubleshooting hint says "Is the baud rate correct (unexpected sync byte errors)? Try 10400, 9600, 4800." — [kw1281test KwpCommon.cs](https://github.com/gmenounos/kw1281test)
- Per-byte acknowledgement: "The receiver acknowledges each byte by sending its complement to 0xFF", except the block end byte `0x03`, which is not acknowledged — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html). kw1281test writes block end 03 with the comment "Block end, does not get ACK'd" and sends `~b` after each received byte — [kw1281test KW1281Dialog.cs](https://github.com/gmenounos/kw1281test)
- Timing: blafusel inserts about a 5 ms pause before each byte sent to the ECU (communication errors without it) and reports that the link drops if a pause gets too long (< ~500 ms) — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html). kw1281test waits R6 = 2 ms after receiving a byte before sending the next, with the source comment "Valid range: 1-50ms (according to SAE J2818)" — [kw1281test KW1281Dialog.cs TimeInterval](https://github.com/gmenounos/kw1281test)
- Block format: `length, counter, title, data…, 03`. Length counts the bytes after the length byte, plus the length byte itself, but excludes 03. The counter increments on every block from either side and wraps FF→00 — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- Titles: 05 clear faults, 06 end output, 07 get faults, 09 ACK, 29 group read, E7 group read response, F6 ASCII/ID data, FC fault response — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html). kw1281test BlockTitle.cs confirms `GroupRead = 0x29`, `GroupReadResponse = 0xE7`, `SoftwareCoding = 0x10`, `ReadEepromResponse = 0xEF` — [kw1281test BlockTitle.cs](https://github.com/gmenounos/kw1281test)
- ACK block (counter 2), as it appears on the wire with complements interleaved: `03 FC 02 FD 09 F6 03` — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- After the handshake, the ECU sends ID data as ASCII blocks (title F6), usually 4 of them: part number, component name, software version, dealer/coding. It then sends an ACK block when it has nothing more to send — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- Group read request, on the wire: `04 FB cnt ~cnt 29 D6 grp ~grp 03` (group 01–FF) — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- Group read response: `0F F0 cnt ~cnt E7 …` followed by **4 triplets** (Kennzahl/formula ID, a, b), each byte followed by its complement, then 03. Example `01 FE C8 37 00 FF` → formula 1, a = 0xC8, b = 0x00. Formula 1 (RPM) = 0.2 × a × b. blafusel lists formulas 1–70, but says most of them are unconfirmed — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- End session: `03 FC cnt ~cnt 06 F9 03`. Read faults: title 07, with the response title FC carrying 3 bytes per fault (code hi, code lo, status). "No faults" is reported as FF 00 / 88. Clear faults: title 05, which the ECU answers with an ACK (09) — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- Error behaviour: on a communication error, the ECU sends two identical bytes and re-sends the init sequence, with the counter reset — [blafusel.de](https://www.blafusel.de/obd/obd2_kw1281.html)
- KW1281 is standardized as SAE J2818 — [SAE J2818 (2008-01)](https://saemobilus.sae.org/content/J2818_200801); also referenced in the [kw1281test source comment](https://github.com/gmenounos/kw1281test)

### Inferences
- "4 bytes per value" in the brief is not correct as wire data. Each value is a **3-byte triplet** (formula, a, b), so the payload is 12 bytes for 4 values. It becomes 6 wire bytes per value once the complement echoes are counted. The 0x0F length byte = 15 = 3 (len/cnt/title) + 12 data bytes, which supports this.
- On the wire, the first ECU block byte after `75` is the length of an ID block (title F6). The ECU sends no inverted-address byte, which ISO 9141/14230 expect at this point.

### Gaps
- I did not obtain the SAE J2818 text, so the official P/R timing limits are not verified. The only figures I have are blafusel's empirical ~5 ms, the < 500 ms timeout, and kw1281test's "1–50 ms per J2818" comment.
- The full formula table (blafusel lists 1–70) was not transcribed here.

## KWP2000 on VAG K-line (ISO 14230): init, key bytes, headers, VAG services

### Takeaway
VAG K-line KWP2000 ECUs are woken the same way (5-baud address, mostly **even parity**) or, for some engine ECUs, by ISO 14230 fast init. They answer with KWP2000 key bytes such as **EF 8F (KW 2031, EDC16)** or **6B 8F (KW 2027, EDC15)** and then **do** send the inverted address. Measuring blocks are read with 21 xx, typically after startDiagnosticSession 10 89. Identification uses 1A 9B.

### Cited Findings
- kw1281test treats KW1281 and KWP2000 as "the two VAG K-line diagnostic protocols; a given ECU speaks exactly one, decided by the keyword". It tries both address parities when unspecified ("The first parity that yields a valid keyword wins") — [kw1281test Tester.Kwp2000Diag.cs](https://github.com/gmenounos/kw1281test)
- Key bytes: "EDC15 answers KW 2027 (key bytes 6B 8F), EDC16 answers KW 2031 (EF 8F)". EDC16 is woken at 5-baud 0x01, but every framed request afterwards must be addressed to **0x10**, and a request to 0x01 is silently ignored. EDC15 keeps 0x01 — [kw1281test Kwp2000Addressing.cs](https://github.com/gmenounos/kw1281test)
- After ~KB2, KWP2000 ECUs return the inverted (parity-adjusted) address (`ReadComplement(AdjustParity(address, evenParity))` when version ≥ 2000) — [kw1281test KwpCommon.cs](https://github.com/gmenounos/kw1281test)
- Fast init: ISO 14230 low pulse, then StartCommunication at Twup = 50 ms, at 10400 baud. In kw1281test it is used only for the engine (fast-init target 0x10) and is off by default, because "an EDC15 also answers at 0x01 but must not be fast-inited". The README says it is needed only for later EDC16 units that ignore a cold slow init — [kw1281test Tester.Kwp2000Diag.cs / KwpCommon.cs](https://github.com/gmenounos/kw1281test), [kw1281test README](https://github.com/gmenounos/kw1281test)
- Service IDs: startDiagnosticSession = 0x10, readEcuIdentification = 0x1A, readDataByLocalIdentifier = 0x21 — [kw1281test Kwp2000/DiagnosticService.cs](https://github.com/gmenounos/kw1281test). Generic KWP2000 tables give 0x21 → positive response 0x61, and 0x1A = ReadECUIdentification — [IME-Actia KWP2000 on K-Line](https://www.ime-actia.de/en/?p=5089)
- VAG session 0x89: "Some EDC16 ECUs answer readEcuIdentification in the default post-wakeup state but then IGNORE readDataByLocalIdentifier (measuring blocks) until a startDiagnosticSession has been sent — so a startDiagnosticSession (session 0x89) is opened right after wakeup." Fallback subfunctions tried are 0x89, 0x81, 0x85. `10 89 <speed>` → `50 89 <speed>` can also raise the baud rate (0x50 = 38400, 0x87 = 124800, 0xA7 = 244898) — [kw1281test Tester.Kwp2000Diag.cs, Tester.Kwp2000DiagHelpers.cs](https://github.com/gmenounos/kw1281test)
- Identification: readEcuIdentification(0x9B) returns part number (12) + SW version (4) + …, with a minimum of 27 bytes starting with 0x9B — [kw1281test Tester.Kwp2000Diag.cs](https://github.com/gmenounos/kw1281test)
- Default STN KWP2000 fast-init message is `C1 33 F1 81 66`, and a sample reply is `C1 E9 8F BD`, i.e. key bytes E9 8F — [OBDLink FRPM, STIFI](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- K-line KWP2000 uses 5-baud or fast init, at 1.2–10.4 kbaud — [Wikipedia KWP2000](https://www.wikipedia.com/wiki/KWP2000)

### Inferences
- The ISO 14230 header format byte (8x = physical addressing with length in the low bits, Cx = functional, 80 + separate length byte) is general ISO 14230 knowledge and is not sourced here. Our lab's `81 xx F1` is a physical header with 1 data byte, so it is plausible. For an EDC16-style ECU, though, the target must be the header address (e.g. 0x10), not the wake-up address.
- With ATKW1 (default), the STN rejects key bytes that do not match ISO 9141-2/14230-4 ([FRPM ATKW](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)). VAG's xx 8F keywords may or may not pass, which makes ATKW0 the safe setting (our lab already used ATKW0).

### Gaps
- No VAG-official ISO 14230 documentation was found. The VAG-specific details (EF 8F, 0x89, 0x9B, 0x10 header) come from one well-maintained open-source tool, so treat them as community reverse-engineering.

## Why a stock ELM327 cannot do KW1281, and what STN firmware offers

### Takeaway
No documented STN/OBDLink command implements the KW1281 per-byte complement handshake or a raw byte-level K-line mode. The STN 5-baud init state machine is the ISO one: sync → KB1 → KB2 → send ~KB2 → **expect inverted address**. KW1281 ECUs never send that last byte. **For KW1281 this is a firmware (protocol engine) limitation, not a missing K-line transceiver.** KWP2000-on-K-line, by contrast, fits the STN's ISO 14230 engine and is configurable: init address and parity, init timings, baud rate, checksum, and the fast-init message.

### Cited Findings
- ELM327: "An ELM327 cannot do that byte-by-byte acknowledgement, so it does not work for KW1281". The complements must be returned "with timings of a few milliseconds", and "Bluetooth and WiFi add too much delay for KW1281 timings". A KKL cable "just turns the K-line into a serial port and lets the program handle the whole protocol" — [OBD2Desk KKL guide](https://www.obd2desk.com/en/guides/kkl-cable/)
- "KW1281 ist kein OBD-2 Protokoll" (blafusel forum moderator, answering whether OBD-II Bluetooth adapters support it) — [blafusel forum](https://www.blafusel.de/phpbb/viewtopic.php?f=15&t=3281). The AndrOBD author declined to add KW1281 because it is "NON OBD compliant". His KW1281 code works with a USB KKL adapter and needs a native library for 10400 baud — [AndrOBD issue #232](https://www.github.com/fr3ts0n/AndrOBD/issues/232)
- A Torque forum admin said ELM-based adapters probably cannot do KW1281 (keep-alive timing) and pointed to the WBH-BT4. The OBDKey vendor claimed its (non-ELM) adapter could — [torque-bhp VAGCOM thread](https://torque-bhp.com/community/main-forum/vagcom/paged/7/)
- kw1281test supports only "a dumb serial->KKL or USB->KKL cable" (FTDI with D2xx on macOS/Linux), not ELM/STN — [kw1281test README](https://github.com/gmenounos/kw1281test)
- **STN ISO commands (FRPM rev F, §8.7):**
  - `STIAT 0|1`: adaptive P1max — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
  - `STIFI ms, ms, message`: custom fast init (LOW time, HIGH time, full init message incl. header and checksum; default `25, 25, C133F18166`; protocol 25 only) — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
  - `STIIAP N|O|E`: parity of the **5-baud init address**, default None, for protocols 22/24 — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
  - `STIP N|O|E`: communication parity — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
  - `STIP1X ms`: Rx P1max, default 20 ms; `STIP4 ms`: Tx inter-byte P4, default 5 ms — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
  - `STITW` (5-baud init timing): R1 = 301 ms Rx timeout for sync, R2 = 21 ms for KB1, R3 = 21 ms for KB2, **T4 = 30 ms "Tx delay time for inverted key byte 2 and inverted address"**, **R4 = 51 ms "Rx timeout for inverted address"**, T5 = 305 ms delay to start/restart init — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- STN protocol presets: 21 ISO 9141 (no header, no autoinit), 22 ISO 9141-2 (5-baud autoinit), 23 ISO 14230-4 (no autoinit), 24 ISO 14230-4 (5-baud autoinit), 25 ISO 14230-4 (fast autoinit). "Presets without autoinit do not send automatic keep-alive messages." — [FRPM STP](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- `STPBR baud` sets the ISO/CAN baud rate to any value, rounded to the closest the chip can generate and clamped to min/max. `STPBRR` prints the actual rate. `ATIB 10|12|15|48|96` (10400/12500/15625/4800/9600) is deprecated in favour of STPBR — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- `STPCB 0|1` turns automatic checksum generation/checking off or on for all non-CAN protocols. `STPTRQ` sets P3, default 56 ms for ISO. `STPTO` sets the request timeout, default 102 ms — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- `STPX h:…, d:…, t:…, r:…, x:…, f:…` transmits an arbitrary message. For ISO 9141, `x` is the "expected response length in bytes", and the flags control auto checksum — [FRPM STPX](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- `ATKW` prints the keywords received during init. `ATKW 1` (default) requires them to match ISO 9141-2/14230-4, otherwise init fails with "UNABLE TO CONNECT" or "BUS INIT: ...ERROR". `ATIIA hh` sets the 5-baud init address (default 0x33). `ATSI` performs a 5-baud init. `ATSW hh` sets the keep-alive interval, with `ATSW 00` disabling it. `ATWM` sets a custom wake-up message (STN: longer than 6 bytes allowed) — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- PP 1A/1B: protocol 5 fast-init TiniL/TiniH (25 ms each by default) — [FRPM programmable parameters](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- I searched the full 78-page FRPM text for complement, acknowledge, echo, raw and key byte handling. Apart from the init-sequence inverted-KB2/inverted-address steps above, **there is no command for per-byte complement acknowledgement, KW1281, or a raw/transparent K-line UART mode**. Monitoring (`STM`, `STMA`) is receive-only — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf) (my own full-text search of the PDF)

### Inferences
- **Why our 5-baud init could never complete KW1281 on an STN (inferred from STITW + kw1281test):** the STN sends ~KB2 and then waits R4 (51 ms) for the inverted address. A KW1281 ECU instead starts transmitting its first ID block and waits for a complement after each byte. Even if init were "accepted", the STN would not complement-ACK the ECU's bytes, so the ECU would abort within tens of ms. Hardware can't fix this. It would need firmware that is not documented.
- **Parity of ATIIA:** STN default STIIAP = None, i.e. the 8-bit value is sent as-is. KW1281 needs odd parity and KWP2000 (per kw1281test) needs even parity:
  - ATIIA 01 with None equals 0x01 with odd parity on the wire, which is correct for KW1281 but wrong for even-parity KWP2000. That would need `STIIAP E` (0x81 on the wire).
  - ATIIA 17 sent as 0x17 is wrong for odd parity (0x97 would be correct).
  - ATIIA 19 happens to be correct for odd parity.
  - These are my own parity calculations. Our lab never set STIIAP.
- **Baud:** ATIB10 = 10400. KW1281 ECUs often run at 9600 or 4800, and the STN does not auto-detect from the 0x55 sync, so a 9600-baud sync could be missed. Still, "1:-- 2:--" (no key bytes at all) together with failed fast init and ATSP3 points more to "nothing on K-line answered" than to a framing problem (inference; see the R8 section).
- **Theoretical host-driven workaround (untested, speculative):** use protocol 21/23, `STPCB 0` and `STPX d:xx` with one byte per command to emulate complements from the host. It is doubtful, for three reasons:
  - Each STPX is a full UART command/response round trip, and the timing budget is about 1–50 ms per byte.
  - The STN would also need to return single received bytes immediately (STIP1X / `x:` length could help).
  - The 5-baud init cannot be produced outside the ISO init state machine, unless STPBR accepts ~5 baud, which is unknown.
  This would be a research hack, not a supported path.
- KWP2000-on-K-line VAG ECUs should be reachable with STN in principle: ATSP 4/STP 24, ATIIA addr, STIIAP E, ATKW0, STPBR 10400, header 8x/Cx with the target = header address, then 10 89 / 1A 9B / 21 xx. This is inferred from the FRPM feature set plus kw1281test. No source shows it done on an OBDLink.

### Gaps
- **forum.obdlink.com:** no thread with an OBDLink staff statement on KW1281/VAG support was found. Searches for "STN2232 KW1281" and "OBDLink KW1281" returned nothing from that forum. The forum may need login or may not be indexed.
- Newer FRPM revisions than "F" may add commands (e.g. STITW/STIIAP are relatively new). Command availability depends on the EX's firmware version (check with `STDI`/`STI`), which was not verified.
- The STPBR minimum baud rate (whether ~5 baud is possible) is not stated in the FRPM.
- I found no OBDLink statement on whether the ISO 5-baud engine can skip the inverted-address step.

## OBDLink EX hardware: K-line (pin 7) and L-line (pin 15)

### Takeaway
The OBDLink EX officially supports ISO 9141-2 and ISO 14230-4, so it must drive the K-line (OBD pin 7, an inference from the standards). I found no source on whether it wires the L-line (pin 15), and no teardown.

### Cited Findings
- Supported protocols: ISO 15765-4, ISO 14230-4 (KWP2000), ISO 9141-2, SAE J1850 VPW, SAE J1850 PWM, plus OEM Ford MS-CAN, with an "Electronic MS-CAN/HS-CAN switch". The product page names no chip and no pinout — [OBDLink EX product page](https://www.obdlink.com/products/obdlink-ex/)
- The OBDLink EX support page has no protocol matrix in its text, only a warning that "the latest production batch of OBDLink EX doesn't work correctly with some computers/laptops" — [OBDLink EX support](https://www.obdlink.com/support/ex/)
- A FORScan forum entry notes a 2020 EX firmware fix for ISO protocol detection failure (from a search snippet; not fetched in full) — [FORScan forum](https://forum.forscan.org/viewtopic.php?p=53242)

### Inferences
- ISO 9141-2/14230-4 use the K-line on pin 7, so the EX has a K-line transceiver. A missing physical layer is therefore not the reason KW1281 fails. The L-line is only used for some 5-baud init variants. KW1281 tools (kw1281test) bit-bang the init on the K-line TX (break), so pin 15 is not required for VAG (inferred from kw1281test BitBang5Baud using SetBreak on the single serial line).

### Gaps
- No teardown photos, schematic or OBDLink statement about the pin-15 L-line or the exact STN chip (STN2232 per our context; not confirmed on the product page) were found.

## Does a 2008 Audi R8 (Typ 42) / B7 A4 use K-line at pin 7?

### Takeaway
Ross-Tech classifies the 2007+ R8 (42) as a CAN-diagnostics car. VCDS identifies it as chassis "42 (1K0)", which is the gateway-based (J533) CAN diagnostic architecture. No source showed any R8 module on KW1281/KWP2000 K-line. The B7 A4 is different: it is a mixed CAN + K-line car.

### Cited Findings
- Ross-Tech lists "2007+ Audi R8 (42 chassis)" among CAN-diagnostic vehicles. B7 A4 is listed as "2005+ Audi A4/S4/RS4 ("B7" platform) (some control modules)". The K-line holdover footnote names other models, not the R8/B7 — [Ross-Tech CAN-bus page](https://register.ross-tech.com/vcds/canbus.php)
- A 2008 R8 4.2 VCDS 15.7.3 autoscan shows "Chassis Type: 42 (1K0)", VIN WUAZZZ4208N…, and addresses 01, 02, 03, 08, 09, 11, 14, 15, 16, 17, 19 (CAN Gateway), 25, 37, 42, 46, 47, 52, 56, 6C, 76, 77. The fetched excerpt contained **no "Protocol:" lines** — [Ross-Tech forum thread 5012](https://forums.ross-tech.com/index.php?threads/5012/)
- Ross-Tech wiki R8 (42): interfaces HEX-V2, HEX-NET, HEX+CAN; module 19 "CAN-Gateway"; DLC in the driver footwell behind a cover; no mention of K-line — [Ross-Tech Wiki Audi R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))
- The VCDS manual explains that "Protocol" in autoscans shows KWP-1281, KWP-2000, CAN or UDS per controller — [VCDS manual (mirror)](https://it.emcelettronica.com/wp-content/uploads/2015/02/VCDS-Manual.pdf). R8 owners describe the R8 as a "CAN car" — [r8talk VCDS thread](https://r8talk.com/forums/60-maintenance-service/8528-vcds-r8.html) (search snippet only; the page redirected to a paywall host)
- B7 A4: forum autoscans show ABS on CAN, but auto HVAC and central electronics on KW1281. kw1281test lists the A4 B6/B7 (8E) as known-working KW1281 platforms (central electric module may be KW1281, radio KW2000; "Audi concert II radio uses KW1281, the RNS-E … KW2000") — [Audizine thread (search snippet; page 403)](https://www.audizine.com/forum/showthread.php/698431-VCDS-issues-(control-module-not-available-blocks-not-returning-values)), [kw1281test wiki known platforms](https://github-wiki-see.page/m/gmenounos/kw1281test/wiki/Known-working-VW-Audi-platforms)

### Inferences
- "1K0" in "Chassis Type: 42 (1K0)" is VCDS's code for the Golf-V-style CAN-gateway diagnostic layout, in which all modules are reached through J533 via VW TP2.0 over CAN. This inference is based on the VCDS naming convention; the source does not explain it. Combined with Ross-Tech's CAN listing, **it is likely that no R8 module answers on pin 7**. The "1:-- 2:--" (zero key bytes) result on every address and init type then fits a K-line that is unwired or unused rather than an STN defect.
- Assuming the R8 shares the B7's electrical architecture is risky. The R8's chassis code 42 maps to 1K0 (CAN gateway), while the B7 A4 is 8E/8H with mixed K-line. Do not assume the R8 has KW1281 modules because the B7 does.
- Practical consequence (inferred): manufacturer diagnostics on the 2008 R8 likely need VW TP2.0 over HS-CAN through the gateway, not K-line. The STN supports raw 11-bit CAN at 500 kbps (STP 31/33, ATCAF0, STCSEGT), so that is the promising path for the OBDLink EX. It is outside this note's scope.

### Gaps
- No R8 (42) autoscan with "Protocol:" lines was found. Measuring pin 7 voltage at the R8 DLC (about 12 V idle if a K-line node is present) would settle the question cheaply. No R8 wiring-diagram source for DLC pin 7 was found.
