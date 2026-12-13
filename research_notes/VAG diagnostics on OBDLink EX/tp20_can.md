# VW TP2.0 over CAN: protocol reference, ELM327/STN implementation, and causes of a silent gateway (2008 Audi R8, OBDLink EX)

Source key (cited below):
- JAZ = jazdw TP2.0 write-up, https://jazdw.net/tp20 (reverse engineered; the author says it is not from VW documents)
- VB = jazdw vag-blocks source, a working ELM327/STN TP2.0 client: https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp and https://github.com/jazdw/vag-blocks/blob/master/elm327.cpp
- ECUD = Rust ecu_diagnostics VWTP implementation, https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs
- ELMDS = ELM327 datasheet (ELM327DSJ), https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf
- FRPM = OBDLink Family Reference and Programming Manual (rev F), https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf (redirected from https://www.obdlink.com/frpm/)
- OVMS = OVMS TP2.0 announcement, https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC
- SAE J2819 (the formal TP2.0 spec, paywalled, not read): https://saemobilus.sae.org/standards/j2819_200802-tp20-vehicle-diagnostic-protocol

## Q1. Exact TP2.0 frame formats, CAN IDs, timing and sequencing

### Takeaway
The tester sends a 7-byte channel setup `[dest, C0, 00, 10, 00, 03, 01]` on 0x200. The module answers on 0x200+dest with `[00, D0, rxLo, rxV|rxPre, txLo, txV|txPre, 01]`, for example `00 D0 00 03 40 07 01`, which means "I transmit on 0x300 and you transmit on 0x740". After that, all traffic moves to the negotiated IDs: A0/A1 parameters, then 0x1n/0x2n/0x3n/0x0n data frames, 0xBn ACKs, A3 keepalive and A8 disconnect. The formal spec is SAE J2819. Everything public is reverse engineered, but the reverse-engineered descriptions agree with each other.

### Cited Findings
**Broadcast (on 0x2xx).** 7 bytes: `[dest, 0x23 (request) or 0x24 (response), KWP SID + 2 parameter bytes, 2 bytes]`. Bytes 5-6 are 0x0000 when a response is expected and 0x5555 or 0xAAAA when none is. The frame is sent 5 times to cover packet loss. Its purpose is undocumented. — [JAZ](https://jazdw.net/tp20)

**Channel setup.**
- The request is sent from CAN ID 0x200. The response comes from 0x200 plus the destination logical address, for example 0x201 for the engine (0x01). — [JAZ](https://jazdw.net/tp20); [autosportlabs forum restating it](https://direct.forum.autosportlabs.com/viewtopic.php?p=27865)
- Layout: `byte0 = dest`, `byte1 = opcode` (0xC0 request, 0xD0 positive response, 0xD6-0xD8 negative response), bytes 2-6 = RX ID, RX prefix and validity, TX ID, TX prefix and validity, application type. The validity nibble is 0x0 for valid and 0x1 for invalid. The application type is always 0x01 as far as the author has seen. — [JAZ](https://jazdw.net/tp20)
- Bit-level decode in working code: `rxID = byte2`, `rxV = byte3>>4`, `rxPre = byte3 & 0x0F`, `txID = byte4`, `txV = byte5>>4`, `txPre = byte5 & 0x0F`, `app = byte6`. The full 11-bit ID is `(pre<<8) + id`. — [VB tp20.cpp getAsCS()](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)
- Request as sent by vag-blocks: `toHex(dest) + " C0 00 10 00 03 01"`. RX = 0x000 marked invalid (byte3 = 0x10), TX = 0x300 valid (byte4/5 = 00 03), app = 01. In effect the tester asks the module to transmit to it on 0x300. vag-blocks then accepts the reply only if the opcode is 0xD0, the decoded rxID is 0x300 and both validity nibbles are 0. — [VB tp20.cpp openChannel()](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)
- Recommended practice is to request that the module transmit on 0x300-0x310 and to mark the RX ID invalid. VW modules reply with 0x740 as the ID the tester must transmit on. Example: `200: 01 C0 00 10 00 03 01` then `201: 00 D0 00 03 40 07 01`. — [JAZ](https://jazdw.net/tp20)
- ecu_diagnostics retries the 7-byte setup frame on 0x200 up to 5 times. It maps D6, D7 and D8 to distinct errors and any other non-D0 opcode to a negative response. If the negotiated TX ID differs from the requested one, it overrides with the negotiated ID. Its comment for the CAN config is "Always false for VWTP". — [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs)
- I found no public source for what each of D6, D7 and D8 means individually. That is in J2819. — gap

**Channel parameters.** The layout is 6 bytes, `[op, BS, T1, T2, T3, T4]`. A0 is the parameters request, A1 the parameters response, A3 the channel test or keepalive (answered with an A1-style parameters response), A4 a break (the receiver discards data since the last ACK), and A8 a disconnect (the receiver replies with A8). BS is the number of packets before an ACK is expected. T1 is the ACK timeout ("T1 should be greater than 4*T3"), T3 is the inter-packet gap, and T2 and T4 are always 0xFF. — [JAZ](https://jazdw.net/tp20)
- vag-blocks sends `A0 0F 8A FF 4A FF` on the negotiated TX ID (0x740) and accepts an A1 reply with BS ≤ 0xF. — [VB](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)
- JAZ's example log: `740: A0 0F 8A FF 32 FF`, then `300: A1 0F 8A FF 4A FF`. — [JAZ](https://jazdw.net/tp20)

**Timing byte encoding.** The top 2 bits are the unit (0 = 0.1 ms, 1 = 1 ms, 2 = 10 ms, 3 = 100 ms) and the low 6 bits a multiplier. — [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs); unit list also in [JAZ](https://jazdw.net/tp20)
- Worked decode (inference, from the rule above): 0x8A = 10 ms × 10 = 100 ms (T1), 0x32 = 0.1 ms × 50 = 5 ms, 0x4A = 1 ms × 10 = 10 ms (T3).

**Data frames.** `byte0 = (opcode nibble << 4) | seq`, with seq running 0x0-0xF and wrapping. — [JAZ](https://jazdw.net/tp20)
- Opcode nibbles: 0x0 = ACK expected, more packets follow. 0x1 = ACK expected, last packet. 0x2 = no ACK, more follow. 0x3 = no ACK, last packet. 0xB = ACK, ready for the next packet. 0x9 = ACK, not ready. — [JAZ](https://jazdw.net/tp20)
- The first two payload bytes of the first packet are the KWP message length, for example `740: 10 00 02 10 89`, which is startDiagnosticSession 0x89. — [JAZ](https://jazdw.net/tp20)
- The ACK is `0xB0 | next expected seq`. Example: the tester sends `11 ...`, so its seq was 1, and the ECU ACKs with `B2`. — [JAZ](https://jazdw.net/tp20); [VB sendACK()](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp); [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs)
- ecu_diagnostics names 0x10 "last packet", 0x20 "more in block" and 0x00 "ask for ACK", which differs slightly from JAZ's wording. Both treat 0x1n as last-and-ACK-requested. — [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs) vs [JAZ](https://jazdw.net/tp20)

**Full example sequence (KWP 10 89, then 21 01):**
```
200 01 C0 00 10 00 03 01
201 00 D0 00 03 40 07 01
740 A0 0F 8A FF 32 FF
300 A1 0F 8A FF 4A FF
740 10 00 02 10 89
300 B1
300 10 00 02 50 89
740 B1
740 11 00 02 21 01
300 B2
300 21 00 1A 61 01 ...
300 22 ...
300 23 ...
300 14 ...
740 B5
740 A8
```
— [JAZ](https://jazdw.net/tp20)

**Keepalive.**
- vag-blocks sends `A3` on a 500 ms timer and answers a module-initiated A3 with A3. — [VB](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)
- ecu_diagnostics sends A3 after more than 1000 ms with no traffic. — [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs)
- NI requires the connection test at least once per second. — [NI VWTP Connection Test](https://www.ni.com/docs/en-US/bundle/automotive-diagnostic-command-set-toolkit-labview-api-ref/page/vwtp-connection-test-vi.html)

**Disconnect.** A single byte, `A8`, on the TX ID. — [VB](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp); [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs)

**Gateway limit.** "VW gateways currently do not support multiple open channels." OVMS uses TX base 0x200 and the 8-bit logical ECU ID as the RX address. — [OVMS](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC)

### Inferences
- The lab's setup frame `[dest, C0, 00, 10, 00, 03, 01]` is byte-for-byte what vag-blocks sends, so the payload is not the problem. The problem is more likely the frame's envelope (DLC, protocol mode, possible PCI insertion) or the bus path. See Q3.
- In the response frame, byte0 is 0x00, the tester's own logical address. A filter that matches on payload must not expect `dest` in byte0.

### Gaps
- Exact meanings of D6, D7 and D8, the bit layout of the A0/A1 timing beyond units and multiplier, and the meaning of the 0x23/0x24 broadcast all need SAE J2819, which I did not read.
- I found no source saying whether a TP2.0 gateway rejects a setup frame with DLC 8 (7 bytes plus padding). Every implementation I saw sends DLC 7.

## Q2. Is wake-up, a particular ignition state, or a pre-step needed before channel setup?

### Takeaway
None of the working implementations I read sends anything before the 0x200 setup frame. vag-blocks configures the adapter and goes straight to `dest C0 ...`, with no broadcast, no KWP on another ID, and no wake-up. I found no source requiring engine off or ignition-only. The one documented state condition for an R8 concerns the BCM on MY2010+ cars.

### Cited Findings
- vag-blocks opens a channel with `ATSH 200`, `ATCRA 2xx`, then `xx C0 00 10 00 03 01`, with no preceding broadcast or keepalive. — [VB openChannel()](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)
- ecu_diagnostics likewise starts with the setup frame on 0x200, retried up to 5 times. — [ECUD](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs)
- Ross-Tech R8 (42) page: on MY2010+ cars, "Make sure to have all Doors unlocked, otherwise this Control Module will block Communication with the Scan Tool/VCDS" (BCM). — [Ross-Tech R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))
- VCDS release notes mention "Support Transport Mode on a number of new models Such as the R8". This concerns the vehicle's transport mode, not a diagnostic prerequisite. — [VCDS revisions](https://mail.register.ross-tech.com/vcds/revisions.php)
- Because the gateway does not support multiple open channels, a channel left open by an earlier attempt (no A8 sent) could block a new setup until it times out. — [OVMS](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC) (consequence inferred)

### Inferences
- Since legislated OBD on 0x7E0/0x7E2 works, the gateway is awake and routing the OBD port's CAN. A wake-up requirement is therefore unlikely to explain total silence on 0x2xx.
- Engine running versus ignition-on is not expected to matter for channel setup. VCDS-style tools routinely connect with the engine running. This is not sourced to a primary document.
- Silence across all 128 destinations is more consistent with frames that the gateway does not accept as TP2.0, or with replies being filtered out at the adapter, than with an ECU-specific refusal. A refusal would produce D6-D8.

### Gaps
- I found no explicit statement from VW or Ross-Tech on whether TP2.0 setup at the 1K0 907 530 gateway requires terminal 15 only, or is affected by transport mode.

## Q3. Working TP2.0 implementations on ELM327 and STN adapters: commands and failure modes

### Takeaway
The known working open-source ELM/STN TP2.0 client (vag-blocks) does not use protocol 6 (ISO 15765) with CAF0. It uses User CAN protocol B with `ATPB C0 01` (11-bit IDs, variable DLC, no ISO-TP formatting, 500 kbps), `ATSP B`, `ATH1`, `ATD1` and, on STN, `STFAP 000,000` (pass all). It switches `ATSH` and `ATCRA` per phase.

The lab used protocol 6 with CAF0, so the ELM or STN pads every frame to DLC 8 unless ATV1 is set. In addition, STPX forces segmentation on, which in legislated-CAN mode inserts ISO-TP PCI bytes. Either could make the setup frame invalid to the gateway (inference). A stale ATCRA filter also limits ATMA, which would explain an "empty" bus capture.

### Cited Findings
**vag-blocks initialisation (ELM and STN).**
- Command order: `AT E0`, `AT I`, `AT @1`; on STN devices `ST I`, `ST DI`, `ST MFR`, `ST SN`, then `ST FAP 000,000` ("set a pass all filter for ST devices"); then `AT PB C0 01` ("set user mode B to 500kbps, 11 bit ID"), `AT SP B`, `AT H1`, `AT D1`, `AT L0`. — [VB tp20.cpp initialiseElm()](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)
- Per phase: `AT SH 200`, `AT CRA 2xx`, send the setup frame; then `AT SH <txID>` and `AT CRA <rxID>` (0x740 and 0x300); then `A0 0F 8A FF 4A FF`. The receive timeout is set with `AT ST <ms/4>` and capped at 1020 ms. — [VB tp20.cpp / elm327.cpp](https://github.com/jazdw/vag-blocks/blob/master/elm327.cpp)
- The jazdw author writes: "The ELM327 is designed for reading OBD-II PIDs and its raw CAN mode is limited which makes implementing VW TP 2.0 difficult", and calls the communication "unstable"/beta, with up to 12 samples/s. — [VAG Blocks release post](https://groups.google.com/g/jazdw-software/c/lPIfszEU5ak)

**ELM327 options byte for PB / PP 2C.** b7 = TX ID length (1 = 11-bit), b6 = data length (0 = fixed 8 bytes, 1 = variable DLC), b5 = RX ID length, b4 = baud ×8/7, b2..b0 = data format (000 none, 001 ISO 15765-4, 010 J1939). So C0 = 11-bit, variable DLC, no formatting. The baud divisor gives 500 ÷ value kbps, so 01 = 500 kbps. — [ELMDS PP 2C/2D table](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf)

**CAF0 still pads.**
- ELM: with CAF0, "you must provide all of the required data bytes exactly as they are to be sent – the ELM327 will not add a PCI byte for you (but it will add some trailing 'padding' bytes to ensure that the required eight data bytes are sent)". — [ELMDS](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf)
- OBDLink: "Remember that with auto formatting off, OBDLink still adds padding bytes to requests. To override this behavior, use the ATV1 command (variable DLC on)." — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)

**ATV0/ATV1.** ATV1 forces variable-DLC sending on any CAN protocol. The default is V0, which on ISO 15765 means always 8 bytes. — [ELMDS](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf); [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)

**ATMA is affected by filters.** "if the CAN filter and/or mask were previously set (with CF, CM or CRA), then the MA command will be affected by those settings… if the receive address had been set previously with CRA 4B0, then the AT MA command would only be able to 'see' messages with an ID of 4B0." ATMA is also a silent monitor: it sends no CAN ACKs unless CSM0 is set. — [ELMDS](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf)

**Resetting the hardware filter.** `ATAR` or `ATCRA` with no argument resets the CAN hardware filter. In the reset state the filter is "auto-set, depending on the protocol, whenever ATSP, ATTP, or STP is issued." — [FRPM ATCF](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)

**STN filter syntax.**
- `STFPA pattern, mask` (STFAP is the legacy alias), with up to 5 bytes, matched MSB first. "For 11-bit CAN, the first two bytes are CAN ID". `STFPA 7E8,7FF` is equivalent to `07E8,07FF`. The top 5 bits of an 11-bit ID's two bytes should be 0 or don't-care. Filters are cleared with `STFAC` (all) or `STFPC` (pass). — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)
- So `STFAP 200,700` matches 0x200-0x2FF, which is correct syntax (inference from the above).

**STPX.** Syntax is `STPX h:<id>, d:<data>, t:<ms>, r:<count>`. The manual says: "This command will turn on segmentation but will revert segmentation back to its previous state … after sending the message." — [FRPM STPX](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)

**STCSEGT (CAN TX segmentation).** "Legislated CAN: Messages are split into frames and multi-frame PCI bytes inserted." "Raw CAN: Messages are split into frames and sent without PCI bytes." — [FRPM STCSEGT](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)

**STCMM / CSM.** STCMM 0 is the default for monitoring: silent, no ACKs. Mode 1 makes the adapter a normal node that ACKs. — [FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)

**Reported failure.** One ELM327 user with `ATSPB`, `ATPBC001`, `ATSH200` got a correct D0 reply to `01 C0 00 10 00 03 01`. After `ATSH740`, though, `A0 0F 8A FF 32 FF` returned NO DATA, even with ATCRA set to 740 or 300. The thread shows no resolution. — [jazdw-software group thread](https://groups.google.com/g/jazdw-software/c/EMob6kjhKt4)

**PyVCDS.** This Python VCDS-like project states "THE ELM327 IS NOT SUPPORTED" and cites raw CAN transport bugs, including on clones. It recommends a python-can capable adapter. — [PyVCDS](https://github.com/MartijnD92/PyVCDS)

**ediabaslib.** Its replacement ELM327 firmware (for PIC18 clones) adds "Support for the VAG protocols KWP2000, KWP1281, TP2.0 (cars until 4.2012)", which shows that stock ELM firmware is considered weak for TP2.0. — [ediabaslib replacement firmware doc](https://github.com/uholeschak/ediabaslib/blob/master/docs/Replacement_firmware_for_ELM327.md)

### Inferences (ranked candidate causes of the lab's silent gateway; none verified)
1. **DLC was probably 8, not 7.** The lab ran protocol 6 with CAF0. Unless ATV1 was issued, both ELM and OBDLink pad to 8 bytes, so the "DLC 7" test may never have put a DLC-7 frame on the bus. Retry with `ATSP B` + `ATPB C0 01` (or `ATV1`) and confirm the DLC with a second CAN sniffer or `ATD1`/`ATH1` loopback.
2. **STPX in protocol 6 may have prepended an ISO-TP PCI byte.** STPX forces segmentation on, and in legislated-CAN mode segmentation inserts PCI bytes. The gateway would then see `07 01 C0 ...` instead of `01 C0 ...`. Whether CAF0 suppresses this is undocumented. Using protocol B (raw CAN, data format none) avoids the question.
3. **A stale filter hid replies or monitor traffic.** ATCRA, ATCF and ATCM persist until `ATAR`/`ATCRA` or a protocol re-init. STN pass filters (STFPA) accumulate until `STFAC`. Combining ATCRA with STFAP may also narrow acceptance. The ELM datasheet confirms that ATMA respects CRA filters. Run `ATAR`, `STFAC`, `STFPA 000,000`, then `ATMA` or `STMA` before concluding the bus is quiet.
4. **ATMA silence is normal on a gatewayed VAG diagnostic CAN.** The OBD-port CAN behind a gateway carries no periodic traffic unless a tester talks. This is an unsourced inference, but consistent with legislated OBD working while ATMA shows nothing.
5. **Leftover open channel.** VW gateways allow only one open channel ([OVMS](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC)). After aborted attempts, wait several seconds or send `A8` on 0x740 before retrying. This would not explain silence on the first attempt, though.
6. **0x7E0 ISO-TP KWP/UDS silence is expected.** On TP2.0-era VAG cars, manufacturer diagnostics go through TP2.0 channels, and 0x7E0/0x7E8 carries only legislated OBD services. This is not confirmed by a primary source for the R8 MED9 ECU.

### Gaps
- I found no forum.obdlink.com thread documenting TP2.0 on an STN chip. The search returned nothing from that forum.
- I found no first-hand confirmation that STPX under protocol 6 with CAF0 inserts a PCI byte. Test this with a sniffer.
- I found no public timing data on ELM/STN command round-trip versus TP2.0 T1/T3 or keepalive deadlines. vag-blocks' 500 ms keepalive timer is the only practical datapoint.

## Q4. Which VAG platforms and years use TP2.0, and does the R8 gateway speak it?

### Takeaway
The 2008 R8's gateway is in the 1K0 907 530 family, the PQ35/Golf V-era "GW-K-CAN TP20" class. Cars from that era (about 2004 to 2012) use KWP2000 over TP2.0 via the gateway at the OBD port; later cars move to UDS on ISO-TP. The R8 should therefore speak TP2.0 at the OBD port on pins 6/14, which is the same CAN where legislated OBD already works.

### Cited Findings
- The Ross-Tech R8 (42) page lists module 19 as the CAN gateway with label file "1K0-907-530.lbl". The required interfaces are HEX-V2, HEX-NET or HEX+CAN, i.e. CAN interfaces. Model years are "from 2008". — [Ross-Tech R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))
- Ross-Tech's CAN list includes the R8; the same list says "all 2008 and newer VW/Audi Group cars require CAN, with few exceptions". — [Ross-Tech CAN list](https://mail.register.ross-tech.com/vcds/canbus.php)
- Address 19 scans on other VAG cars report the component "GW-K-CAN TP20". — [t6forum auto-scan thread](https://www.t6forum.com/threads/auto-scan-added-new-headunit.61605/latest)
- Variants 1K0 907 530 F through S are listed as superseded versions of the same part (hardware 1K0 907 951), and a 1K0 907 530 L scan shows the gateway at address 19. — [vagcode.info 1K0 907 530 L](https://vagcode.info/components/ebf13ce5325ee20008ec3f463e9d1cf3.html)
- Ross-Tech lists the 2004-2011 A8 (4E) modules as "(CAN)", with the engine as "CAN and K", requiring a CAN interface. The KII-USB "Will not work!" — [Ross-Tech A8 applications](https://www.ross-tech.com/vag-com/cars/applications/v8a8.html)
- The MLB address-19 gateway (A4 8K, A5 8T, Q5 8R) is a different, later family. — [Ross-Tech Audi CAN Gateway using CAN protocol](https://wiki.ross-tech.com/wiki/index.php/Audi_CAN_Gateway_using_CAN_protocol)
- ediabaslib limits TP2.0 to "cars until 4.2012". — [ediabaslib](https://github.com/uholeschak/ediabaslib/blob/master/docs/Replacement_firmware_for_ELM327.md)
- OVMS tested TP2.0 on a Seat Mii, so the gateway class persisted into small cars from about 2011. — [OVMS](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC)
- SAE J2819 describes TP2.0 as a proprietary protocol used in some VW of America and Audi of America ECUs. — [SAE J2819](https://saemobilus.sae.org/standards/j2819_200802-tp20-vehicle-diagnostic-protocol)

### Inferences
- The 2008 R8 should answer TP2.0 setup on 0x200 for at least dest 0x01 (engine) and the gateway's own address. Its gateway part family matches cars where TP2.0 is documented to work.
- The A4 8E (B6/B7) is widely reported to be K-line diagnostics, but I found no source for that in this session.

### Gaps
- I found no R8-specific VCDS auto-scan showing "Protocol: KWP2000/TP20" for address 19 or 01. Searching an R8 forum (rs246, r8talk) for a pasted auto-scan would confirm it.
- I could not confirm the protocol for the A4 8E or the A6 4F from Ross-Tech application charts in this session.

## Q5. Do some gateways or OBD ports pass only legislated OBD on CAN and route VAG diagnostics elsewhere?

### Takeaway
I found no evidence that a 1K0-family gateway restricts the OBD CAN to legislated OBD or moves VAG diagnostics to K-line on CAN-era cars. On the R8, Ross-Tech requires a CAN interface and lists no K-line modules. K-line diagnostics belong to older or mixed cars, for example the A8 4E engine, which is "CAN and K".

### Cited Findings
- The R8 (42) page lists only CAN-capable interfaces and does not mention K-line or KWP. — [Ross-Tech R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))
- On the A8 4E, the engine supports both CAN and K, and all other modules are CAN. — [Ross-Tech A8](https://www.ross-tech.com/vag-com/cars/applications/v8a8.html)
- Later cars with SFD/SFD2 gateways require signed access for some functions on address 19. That applies to modern cars, not to 2008. — [Ross-Tech SFD](https://wiki.ross-tech.com/wiki/index.php/SFD)
- One user on an Audi A3 8P got KWP working over K-line protocol 5 (`ATSP5`, header `81 10 F1`), which shows that some modules on CAN-era cars still answer on K-line pin 7. — [jazdw-software thread](https://groups.google.com/g/jazdw-software/c/EMob6kjhKt4)

### Inferences
- If TP2.0 setup still gets no reply after fixing DLC, protocol mode and filters, test K-line on pin 7: `ATSP5`, `ATSH 81 xx F1`, fast init. Some engine ECUs on CAN-era VAG cars answer there (by analogy with the A8 4E "CAN and K" engine and the A3 8P report). The OBDLink EX's K-line support should be checked. This is unverified for the R8.
- A "tester present" message that unlocks the diagnostic CAN is not documented anywhere I found for TP2.0-era gateways. The setup frame on 0x200 is itself the tester's first message.

### Gaps
- I found no source documenting a gateway that passes only legislated OBD on CAN at the DLC for 2004-2012 VAG cars.
- I did not confirm the OBDLink EX's K-line capability, or the R8's pin 7 population, from a source.
