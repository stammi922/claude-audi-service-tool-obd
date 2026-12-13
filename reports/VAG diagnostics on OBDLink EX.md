# Adapter configuration, not hardware, hides the R8's oil data

The OBDLink EX can almost certainly read the 2008 R8's oil level and oil temperature. The blocker is protocol knowledge and adapter configuration, not hardware. The R8 (VIN WUAZZZ4248N000000) is a CAN-diagnosed car whose modules sit behind a 1K0 907 530 gateway. Manufacturer data such as oil level is available only through VW TP2.0 channels carrying KWP2000 measuring-block reads, never through legislated OBD. The STN2232 has everything TP2.0 needs at the physical and link layers: 11-bit raw CAN at 500 kbit/s, variable DLC and programmable filters. Open-source and commercial tools read TP2.0 measuring blocks through ELM327-class adapters, including a public report of a correct gateway reply on a plain ELM327. Our lab used a different configuration from the one known to work. We ran ISO 15765 (protocol 6) with auto-formatting off, partly sent through STPX. The published recipe instead uses user-defined raw CAN protocol B (`ATPB C0 01`). The leading explanation for the silent gateway is therefore frame formatting or filtering, not silicon. The one genuine adapter limitation, the inability to speak KW1281 on K-line, is real but irrelevant, because nothing on this car answers on K-line. Confidence is high that the CAN path is right. It is medium that the protocol-B retest fixes the silence, and low to medium that the RS4-derived group numbers for oil level transfer to the R8. The right next step costs about 15 minutes of car time.

## Our lab results show legislated OBD working and every proprietary path silent

On 2026-12-13, with the engine running at 14.1 V, legislated OBD on CAN 11-bit/500k worked. Two engine responders answered, **0x7E0→0x7E8 and 0x7E2→0x7EA**, together exposing **39 PIDs but not PID 0x5C (oil temperature)**. The two responders are almost certainly the two MED9.1 ECUs at VCDS addresses 01 and 11. A 2008 R8 4.2 autoscan shows both engine addresses with identical part number and coding, and a 1K0 907 530 P gateway at address 19 ([Ross-Tech forum autoscan](https://forums.ross-tech.com/index.php?threads/5012/)). Everything proprietary was silent:

- **TP2.0.** Channel setup `[dest C0 00 10 00 03 01]` on 0x200, for every dest from 0x00 to 0x7F, got no reply. The test ran in protocol 6 with ATCAF0/ATCFC0, ATCRA filters, and STN `STFAP` and `STPX`. A DLC-8 padded variant also failed.
- **ISO-TP on 0x7E0.** UDS `22 F187` and KWP `10 89`, `1A 9B` and `21 01` got no reply, and a 0x700-0x7FF sweep found nothing.
- **K-line.** 5-baud init on addresses 01, 17 and 19, plus ATSP3 and ATSP5, returned BUS INIT ERROR with no key bytes.
- **Monitoring.** `ATMA` showed no traffic.
- **Manuals.** The workshop PDFs in `docs/r8-422-manuals/` are scanned images without a text layer.

Several of these silences are expected rather than alarming. Ross-Tech classes the **2007+ R8 (42) as a CAN-diagnostics car**. It lists the module at address 19 as the CAN gateway with label file `1K0-907-530.lbl`, and it supports only CAN-capable interfaces for this car ([Ross-Tech wiki: Audi R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42)); [Ross-Tech CAN list](https://www.ross-tech.com/vcds/canbus.php)). Gateways in this family report themselves as "GW-K-CAN TP20" ([t6forum autoscan](https://www.t6forum.com/threads/auto-scan-added-new-headunit.61605/latest)), so K-line silence fits a car with no K-line modules. Silence from KWP or UDS on 0x7E0 fits a car where 0x7E0 carries only legislated services and manufacturer diagnostics go through TP2.0. That point is inferred: no primary source states it for the R8's MED9.1. `ATMA` silence also fits a gatewayed diagnostic bus that carries no traffic until a tester speaks ([Hackaday log, title only](https://hackaday.io/project/6288/log/28235-can-sniffing-not-possible-via-obd2-port)).

The only anomaly is that TP2.0 got no reply. It is also the only result that matters for oil data. One inference sharpens it. CAN frames on 0x7E0 were acknowledged and answered, so the gateway is awake and receiving on pins 6/14. A setup frame that went unanswered without a "CAN ERROR" was therefore most likely seen and ignored, not lost. That points at what the gateway received, meaning the envelope or bytes, rather than at the wire.

## TP2.0, KWP2000 and the formula table are well documented, but only by reverse engineering

**TP2.0** is VW's connection-oriented transport over CAN, standardised as SAE J2819, which is paywalled and was not read ([SAE J2819](https://saemobilus.sae.org/standards/j2819_200802-tp20-vehicle-diagnostic-protocol)). Everything public comes from reverse engineering, chiefly Jared Wiltshire's write-up and the open implementations built on it. Those sources agree with each other ([jazdw TP2.0](https://jazdw.net/tp20); [vag-blocks tp20.cpp](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp); [ecu_diagnostics vwtp.rs](https://docs.rs/crate/ecu_diagnostics/0.107.2/source/src/hardware/vwtp.rs)). A session runs in four steps:

1. **Channel setup.** The tester sends a **7-byte channel-setup frame on 0x200**: `[dest, C0, 00, 10, 00, 03, 01]`. In this frame, RX 0x000 is marked invalid, the tester asks the module to transmit on 0x300, and the application type is 01. The module answers on **0x200 + dest**, so the engine answers on 0x201. A typical reply is `00 D0 00 03 40 07 01`, which means "I transmit on 0x300, you transmit on 0x740". Byte 0 of the reply is 0x00, not dest. Opcodes D6-D8 are refusals; what each means individually is documented only in J2819.
2. **Channel parameters.** The tester sends `A0 BS T1 T2 T3 T4` and the module answers with A1. Each timing byte encodes a unit in its top 2 bits (0.1 ms, 1 ms, 10 ms or 100 ms) and a multiplier in its low 6 bits. vag-blocks sends `A0 0F 8A FF 4A FF`, which works out to T1 = 100 ms and T3 = 10 ms.
3. **Data transfer.** Data frames carry an opcode nibble plus a 4-bit sequence number. 0x1n means last frame, ACK wanted; 0x2n means more frames, no ACK; 0x0n means block end, ACK wanted; 0x3n means last frame, no ACK. The receiver ACKs with `B(n+1)`. The first two payload bytes of a message are the KWP length.
4. **Keepalive and disconnect.** `A3` keeps the channel alive and must be sent at least once per second ([NI VWTP connection test](https://www.ni.com/docs/en-US/bundle/automotive-diagnostic-command-set-toolkit-labview-api-ref/page/vwtp-connection-test-vi.html)). `A8` disconnects.

**VW gateways do not support multiple open channels** ([OVMS](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC)). An aborted session can therefore block the next setup until it times out. A complete exchange from the write-up runs `200 01 C0 00 10 00 03 01` → `201 00 D0 00 03 40 07 01` → `740 A0 0F 8A FF 32 FF` → `300 A1 …` → `740 10 00 02 10 89` → `300 B1`, `300 10 00 02 50 89` → `740 B1` → `740 11 00 02 21 01` → multi-frame `61 01 …` → `740 A8` ([jazdw TP2.0](https://jazdw.net/tp20)).

**KWP2000 on top of TP2.0** uses three services for our purpose. `10 89` starts the VAG diagnostic session. `1A 9B` reads identification. `21 <group>` (readDataByLocalIdentifier) reads a measuring block and returns `61 <group>` followed by four 3-byte fields ([jazdw TP2.0](https://jazdw.net/tp20); [kw1281test KWP2000 services](https://github.com/gmenounos/kw1281test)). Each field is **[formula ID, a, b]**, and the formula ID selects the computation. The best public table covers IDs 1-70. It comes from Nefarious Motorsports and is republished as a gist with known garbling ([mnaberez gist](https://gist.github.com/mnaberez/453fb349a9a46283ac4f789181b792ac)). The entries relevant to oil are:

| ID | Computation | Unit | Relevance |
|---|---|---|---|
| 5 | a·(b−100)/10 | °C | oil and coolant temperatures |
| 13 | (b−127)·0.001·a | mm | likely oil level in mm (guess) |
| 65 | 0.01·a·(b−127) | mm | alternative mm encoding (guess) |
| 19 | 0.01·a·b | L | volumes |
| 54 | a·256+b | count | possible ml count for the cluster's "Oil level II" (guess) |

Later KWP2000 modules also use formula IDs above 70, which carry inline text or table lookups that the gist does not cover. An unknown ID should be logged raw, never dropped. The project's `kwp.py` currently decodes only IDs 1, 5, 6 and 7.

**KW1281 is irrelevant here, but it explains why "the adapter can't do VAG" folklore exists.** KW1281 is a K-line protocol. After a 5-baud address init the ECU sends `55 01 8A`, and from then on **every byte except the block-end 03 must be acknowledged with its complement within a few milliseconds** ([blafusel.de KW1281](https://www.blafusel.de/obd/obd2_kw1281.html)). The STN's 5-baud state machine follows ISO 9141/14230. After sending the inverted key byte 2 it expects an inverted address, which a KW1281 ECU never sends, and the OBDLink manual documents no per-byte complement mode or raw K-line UART mode ([OBDLink FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)). KW1281 on an ELM or STN is therefore a genuine firmware limitation, which is why mature tools like kw1281test require a "dumb" FTDI KKL cable ([kw1281test](https://github.com/gmenounos/kw1281test)). None of this applies to the R8. Its gateway is a CAN TP2.0 device, and no source shows any R8 module on pin 7. One small, separate note on the lab's K-line attempt: the STN's default init-address parity is "none", so `ATIIA 17` went out with the wrong odd parity for KW1281. Our K-line result is therefore not a clean negative, but it does not need to be.

## The silent gateway points to frame formatting, not silicon

The STN supports what TP2.0 needs. The OBDLink family lists raw ISO 11898 CAN ([OBDLink manual](https://forums.parallax.com/uploads/attachments/47054/82051.pdf)). `ATV1` forces variable DLC, and `STFPA` sets arbitrary pass filters ([OBDLink FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)). The ELM option byte for user protocol B supports 11-bit IDs, variable DLC, no formatting and 500 kbit/s, i.e. `ATPB C0 01` ([ELM327 datasheet](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf)). Existence proofs are public. vag-blocks reads measuring blocks through ELM and STN adapters ([vag-blocks](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)). Car Scanner has a "VW TP2.0 Group Item" sensor type for generic ELM adapters ([carscanner.info](https://carscanner.info/category/%d0%b1%d0%b5%d0%b7-%d1%80%d1%83%d0%b1%d1%80%d0%b8%d0%ba%d0%b8)). elm-vag-block-js does the same over a BLE ELM327 ([elm-vag-block-js](https://github.com/calledit/elm-vag-block-js)). Most tellingly, a user on a plain ELM327 got a correct `D0` reply to `01 C0 00 10 00 03 01` using `ATSPB`, `ATPBC001` and `ATSH200` ([jazdw-software thread](https://groups.google.com/g/jazdw-software/c/EMob6kjhKt4)).

The working recipe differs from what we ran. vag-blocks issues `ATE0`, then on STN `STFAP 000,000` (pass all), then `ATPB C0 01`, `ATSP B`, `ATH1`, `ATD1` and `ATL0`. It switches `ATSH`/`ATCRA` per phase and sends plain hex, not STPX ([vag-blocks tp20.cpp](https://github.com/jazdw/vag-blocks/blob/master/tp20.cpp)). Our `tp20.configure()` (`audi_service/tp20.py`) instead issues `ATSP6, ATCAF0, ATCFC0, ATV1, ATAT0, ATR1, ATST32, STCMM1`. That leaves the adapter in ISO 15765 mode with formatting merely switched off. Ranked by how well each fits the evidence, the candidate causes are as follows. None is verified.

**1. The frame envelope in protocol 6.** With CAF0, "OBDLink still adds padding bytes to requests" unless ATV1 is set ([OBDLink FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)). Our code does set ATV1, so the padding theory is weaker than the notes assumed. However, no one checked on the wire that a DLC-7 frame actually went out.

**2. A PCI byte from STPX.** STPX "will turn on segmentation", and in legislated-CAN mode segmentation inserts PCI bytes ([OBDLink FRPM](https://www.scantool.net/scantool/downloads/682/obdlink_frpm_f.pdf)). The lab's STPX attempts in protocol 6 may therefore have sent `07 01 C0 …`. In raw mode segmentation sends no PCI, so protocol B removes the question.

**3. Filter artefacts.** ATCRA, ATCF/ATCM and accumulated STN pass filters persist until `ATAR`/`STFAC` or a protocol re-init. `ATMA` also obeys those filters ([ELM327 datasheet](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf)). Mixing `ATCRA2XX` with `STFAP` may have narrowed acceptance below what we intended.

**4. State.** A lingering half-open channel could block the next setup. The engine-running versus ignition-on difference is unsourced either way, and the MY2010+ "doors unlocked" BCM quirk does not apply to a 2008 car ([Ross-Tech wiki: Audi R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))).

A second-order risk sits behind the first. In the documented ELM failure, the `D0` arrived but `A0 0F 8A FF 32 FF` then returned NO DATA ([jazdw-software thread](https://groups.google.com/g/jazdw-software/c/EMob6kjhKt4)). The likely culprit is command latency or filter switching between the two frames, though that is an inference. Our `Channel.open()` issues `ATCRA` and `ATSH` round trips between receiving D0 and sending A0. Two changes shrink that gap: one wide acceptance mask set before setup (for example `ATCF 200` + `ATCM 600`, which passes 0x200-0x3FF), and STPX with an inline header (`h:740`) in protocol B, where it inserts no PCI. Both are our own construction, not a published recipe. The jazdw author warns that ELM-based TP2.0 is "unstable", at about 12 samples/s ([VAG Blocks release post](https://groups.google.com/g/jazdw-software/c/lPIfszEU5ak)). That rate is ample for oil level, which changes over minutes.

If the gateway still ignores us after a sniffer confirms a byte-perfect, DLC-7 frame that a working tester's frame produces a reply to, the problem becomes the adapter. That is the only path to a "hardware" verdict, and it would be firmware-level, fixed by a CAN interface like a CANable.

## Oil level lives in the cluster and engine blocks, with unverified group numbers

The R8 V8 has two oil sensors:

- **G266**, part 420 907 660, is a combined level and temperature sensor in the dry-sump tank ([RS246 thread](https://forum.rs246.com/viewtopic.php?t=123049); [Audi parts listing](https://parts.audiwestlake.com/p/Audi_2009_R8/Engine-Oil-Level-Sensor/48926621/420907660.html)). DTC 00562 describes G266's wiring as running to the dash panel insert, so on these platforms **G266 feeds the cluster (address 17)** ([VW forum 00562](https://www.volkswagenforum.co.uk/threads/oil-temp-level-temp-sensor-fault-00562-with-video-and-vcds-diagnostics.33992/)).
- **G664**, at the oil-filter housing, feeds the engine ECUs. A forum report says engine and cluster each show their own oil temperature, and the two can differ ([r8talk, via search snippet](https://www.r8talk.com/threads/r8-v8-oil-temp-question.180817/)).

The only concrete group numbers come from the B7 RS4 4.2 FSI. That car is a sibling MED9.1 engine, but not the R8 and not under the same label file. On the RS4, **engine group 009** shows "Oil Level (G266)" in mm next to a 50 mm warning threshold ([RS246 t=133810](https://forum.rs246.com/viewtopic.php?t=133810)), and **cluster group 007, field 1 "Oil level II"** reads in ml (2540 ml after topping up) ([RS246 t=122426](https://forum.rs246.com/viewtopic.php?t=122426)). On the R8 these are leads to try at 01, 11 and 17, not facts. No source gives an R8 oil-temperature group; it most likely sits beside coolant in an early engine group and in a low cluster group. Measuring conditions matter as much as group numbers. Audi's procedure calls for a level car with the engine warm and idling for about 2 minutes ([R8 owner's manual mirror](https://www.instruccionesaudi.com/R8/en_GB/ba/page_00448.htm)). A TSB notes that the system needs a minimum fill before it reports at all ([NHTSA MC-10138342](https://static.nhtsa.gov/odi/tsbs/2018/MC-10138342-9999.pdf)). The scanned workshop PDFs are a free local lead. If they are OCR'd, the "Fuel Injection and Ignition" volume plausibly contains R8-specific display-group tables, but this is unchecked.

| Claim | Confidence | Basis |
|---|---|---|
| R8 manufacturer diagnostics use CAN via the 1K0 gateway, not K-line | High | Ross-Tech listing, autoscan, lab K-line silence |
| Transport is TP2.0 + KWP2000 | High (inferred) | gateway family "GW-K-CAN TP20"; no R8 printout names the protocol |
| The OBDLink EX hardware can do TP2.0 | High | STN feature set; ELM/STN tools doing it; D0 on plain ELM |
| The silence is caused by protocol-6 framing or filters | Medium | ranked hypotheses; not observed on the wire |
| Oil level is in engine 009 (mm) and/or cluster 007 (ml) | Low-medium | B7 RS4 forum reads only |
| Formula IDs for oil level are 13/65/54 | Low | guesses from the table |

## A gated plan, from a 15-minute retest to a sniffer only if needed

The code base is closer than the lab results suggest. `tp20.py` already implements setup, parameters, ACKs, response-pending and keepalive. `kwp.py` has a read-only allowlist of `10 89`, `1A 9B`, `18 02 FF 00`, `21 xx` and `3E`. `cli.py` exposes `vag-scan`, `vag-info` and `vag-blocks`. The gap is the adapter mode and the wire-level verification. The plan below is ordered by cost, and each phase has a go/no-go gate.

**Phase 0, desk work with no car (about 1-2 h).**

- Make `tp20.configure()` selectable between the current protocol-6 mode and a protocol-B mode: `ATZ`, `ATE0`, `ATH1`, `ATS0`, `ATAR`, `STFAC`, `ATPB C0 01`, `ATSP B`, `ATCAF0`, `ATV1`, `ATR1`, `ATST32`, plus a single wide filter (`STFPA 200,600` or `ATCF200`/`ATCM600`) set once.
- Drop `STCMM1` from the protocol-B mode, because it is a monitoring setting and not needed.
- Add a `--trace` flag that logs every serial line with a timestamp.
- Add fake-adapter unit tests that replay the jazdw sequence into `Channel` (the existing `tests/test_tp20.py` is the place).
- Extend `kwp.FORMULAS` with IDs 13, 19, 54 and 65, keeping the raw triplet always.
- OCR the R8 PDFs and grep for "oil level", "Ölstand", "display group" and "009".

**Gate:** the tests pass. This phase has no fail branch; it only de-risks the car session.

**Phase 1, the 15-minute protocol-B retest on the car.** Run first with the ignition on and the engine off, then with the engine running. Use one scripted `audi-service raw` invocation so the commands go back-to-back without typing delay:

```
ATZ  ATE0  ATH1  ATS1  ATD1  ATAR  STFAC  STFPA 200,600
ATPBC001  ATSPB  ATCAF0  ATV1  ATR1  ATST32
ATSH200   01C00010000301                    -> expect 201 ... 00 D0 00 03 40 07 01
ATSH740   A00F8AFF4AFF                      -> expect 300 ... A1 ...
          1000021089                        -> expect B1, then 10 00 02 50 89
          B1
          1100022109                        -> group 009: B2 then 61 09 + 12 bytes
          A8
```

`ATD1` makes the adapter print each frame's DLC, so it shows directly whether DLC 7 went out. It is used only for this manual test, because `parse_frames()` does not expect the DLC digit. Repeat with dest `17` (cluster) and `1F` (the gateway's TP2.0 logical id per the code's own comment, unverified). If `A0` gets NO DATA after a good D0, retry with `STPX h:740, d:A00F8AFF4AFF` to cut the round trip. After any aborted attempt, wait about 5 s or send `A8` before retrying.

**Gate:** if `D0` comes back, the root cause is confirmed as configuration, and Phase 3 follows. If nothing comes back in either ignition state, go to Phase 2.

**Phase 2, only on failure: see the wire.** Put a second CAN interface (CANable/SLCAN with SavvyCAN or candump) on an OBD Y-cable and log 0x200-0x7FF, the approach OVMS recommends ([OVMS](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC)). First capture our own EX frames, to check DLC, PCI bytes and IDs. Then capture a working tester (borrowed VCDS, OBDeleven or Car Scanner) connecting to 01 and 17. Diff the two captures, then replay the tester's exact frames from the EX.

**Gate:** if the EX replays them and gets replies, fold the difference into `configure()`. If the gateway answers the tester but not the byte-identical EX frames, the EX is the limit. In that case add a python-can backend behind the same `Channel` interface and use the CANable.

**Phase 3, find and decode the oil values.** With a working channel, read engine groups 001-020 and 009 on both 01 and 11, and cluster groups 001-010 and 007 on 17. Store every raw triplet to JSON. Identify oil temperature as a formula-5 field that tracks, but differs from, coolant PID 0x05 during warm-up. Identify oil level as an mm or ml field that stays stable at warm idle. Validate it once against the car's own display or a borrowed VCDS reading. Freeze the findings into a small R8 map, and add an `audi-service oil` command that opens one channel at a time and keeps each channel alive at no more than 1 s intervals.

**Gate:** the values are plausible and agree with ground truth.

**Safety rules throughout.** Keep the `kwp._allowed()` allowlist. Never add `27` (security access), `2E`/`3B` (writes), `28`/`31`/`30` (routines or IO control), coding, adaptation or basic settings. Open only one channel at a time, and always send `A8`. Read only while stationary.

## Steelmanning the plan from both sides

**The case that this is overengineered.** If the goal is simply to know the oil level, a borrowed OBDeleven or VCDS session answers it in ten minutes, and the car's own display may already show it. Even within the tool, Phase 2 hardware, a python-can backend, label-file ambitions or a complete formula table are wasted if Phase 1 returns `D0`. The public evidence (vag-blocks, Car Scanner, the plain-ELM `D0`) says the cheap path usually works. This critique is right about sequencing, and the gates already encode it. Phase 2 is conditional, and nothing beyond five formula IDs and one CLI command is proposed.

**The case that this is oversimplified.** A `D0` is not a reading. The documented ELM failure happens one step later, at `A0`. ELM command/response latency competes with TP2.0 timers and the one-channel gateway. The group numbers come from a different car and a different label file, and the formula table is a garbled secondary copy. Without a ground-truth comparison, a plausible-looking mm field could be the warning threshold instead of the level, which is exactly how the RS4's group 009 is laid out. This critique is also right, which is why Phase 0 adds tracing and replay tests and Phase 3 requires validation against an independent reading before any value is trusted.

The right-sized plan keeps both corrections: **do Phase 0's small code changes and OCR now, spend 15 minutes on the protocol-B retest, and buy or borrow a sniffer only if that fails**. A successful retest leaves about a day of work: a group sweep on 01, 11 and 17, one validation reading, and a read-only `oil` command.

## Conclusion

The question "hardware or knowledge?" has a sharper answer than either word. The hardware is capable, and the knowledge is public. What we lacked was the specific adapter mode, user CAN protocol B with variable DLC and unformatted raw frames, that makes an ISO-15765-oriented chip behave like a TP2.0 tester. The only route to a hardware verdict runs through a sniffer showing that byte-identical frames work from one tool and not from the EX. The deeper unknown is not transport at all but semantics. No public source maps the R8's own measuring blocks. The durable output of this project is therefore a validated R8 oil map for 01, 11 and 17, more than the TP2.0 driver itself, and it is worth capturing raw alongside every decoded value.
