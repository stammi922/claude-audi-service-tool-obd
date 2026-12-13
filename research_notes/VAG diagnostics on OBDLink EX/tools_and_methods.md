# Existing tools and methods for VAG proprietary diagnostics on ELM327/STN hardware (target: OBDLink EX + 2008 Audi R8 4.2)

Scope note: about 17 search/fetch calls. Several sources (forum.obdlink.com, obdeleven.com, r8talk) gave nothing or refused automated fetches (obdeleven.com returned HTTP 403). Everything not backed by a fetched page is listed under Gaps or marked as an inference.

## Open-source tools: protocols, adapter requirements, license, maturity

### Takeaway
Some open-source projects do speak VW TP2.0 or KWP2000 through ELM327-class adapters (elm-vag-block-js, kwp-android-logger), so the hardware can do it. The best-maintained K-line tool, kw1281test, needs a "dumb" FTDI KKL cable, not an ELM or STN adapter. The clearest protocol reference is Jared Wiltshire's TP2.0 write-up (jazdw.net/tp20), which OVMS and others built their implementations on.

### Cited Findings
- **jazdw TP2.0 write-up (protocol reference).** These details come from the page itself:
  - The channel setup request (opcode 0xC0) is sent from CAN ID 0x200 to the module's logical address (0x01 = engine). The reply arrives on 0x200 + the module address, so the engine answers on 0x201.
  - 0xD0 is a positive reply. 0xD6 to 0xD8 are negative.
  - The tester asks the module to transmit on 0x300 to 0x310 and marks its own RX ID as invalid. The page says VW modules then tell the tester to transmit on 0x740.
  - Channel parameters use A0/A1 (block size plus timing bytes T1 to T4, with T1 > 4×T3). Channel test A3 is "used to keep channel alive". A4 is break and A8 is disconnect.
  - Data frames carry a sequence nibble. Opcodes 0x0/0x1 expect an ACK (0xB = ready, 0x9 = not ready), and 0x1/0x3 mark the last packet. The first two payload bytes give the KWP2000 message length.
  - The author says this was reverse-engineered from third-party documents and logs, not VW documentation.
  — [jazdw.net/tp20](https://jazdw.net/tp20)
- **jazdw "VAG Blocks" (Windows, older beta).** The author says the ELM327 "is designed for reading OBD-II PIDs and its raw CAN mode is limited which makes implementing VW TP 2.0 difficult". This comes from a search snippet; I did not read the full post. — [VAG Blocks Google Group](https://groups.google.com/g/jazdw-software/c/lPIfszEU5ak)
- **jazdw mailing list.** It recommends blafusel.de's German pages on KWP1281 and VAG KWP2000 as "probably the best resources on the net". — [jazdw-software: VW Transport Protocol 2.0](https://groups.google.com/g/jazdw-software/c/ktJy00gzv-U)
- **calledit/elm-vag-block-js (Node.js, MIT).**
  - It reads VAG measuring blocks over TP2.0 through a Bluetooth LE ELM327 adapter ("your carista ELM327 low energy Bluetooth adapter").
  - Commands: `scan_identification`, `scan_blocks`, `read_blocks`, `scan_DTC`, `reset_DTC`.
  - Early personal project: 18 commits, 4 stars.
  - The README does not list the AT commands. The source code is the place to learn the ELM TP2.0 sequence.
  — [GitHub calledit/elm-vag-block-js](https://github.com/calledit/elm-vag-block-js)
- **bri3d/kwp-android-logger (BSD-3-Clause).**
  - A KWP2000 logger for VW/Audi/Porsche that uses an ELM327 over Bluetooth ("hardware interface is completely abstracted").
  - It is hardcoded to initialise the transmission controller ("0x02 init, 0x1A comm") and read Measurement Block 6 (ATF temperature) on a Touareg or Cayenne.
  - The author reports that the Cayenne ME7 ECU rejected Development session requests.
  - Early stage: 35 commits.
  — [GitHub bri3d/kwp-android-logger](https://github.com/bri3d/kwp-android-logger)
- **gmenounos/kw1281test (C#/.NET, MIT).**
  - It sends "some KW1281 (and a few KW2000) commands over a dumb serial->KKL or USB->KKL cable".
  - It has `GroupRead GROUP [fastinit]` (groups 0 to 255; group 0 = raw controller data; ISO 14230 fast init option).
  - "macOS/Linux need an FTDI serial port and D2xx drivers."
  - An SLCAN adapter (e.g. CANable) is needed only for one cluster EEPROM command.
  - The README does not mention ELM327 or OBDLink.
  - Fairly mature: 295 stars, 364 commits, has releases.
  — [GitHub gmenounos/kw1281test](https://github.com/gmenounos/kw1281test)
- **kw1281test issues and wiki.**
  - The tool simulates the 5-baud wakeup by toggling a serial break for 200 ms per bit. The FTDI driver gives the precise break timing this needs.
  - On Unix-like systems only FTDI adapters are supported.
  - Commenters contrast this with AndrOBD, which relies on the ELM327's built-in 5-baud init.
  — [kw1281test issue #35](https://github.com/gmenounos/kw1281test/issues/35); [kw1281test wiki mirror](https://github-wiki-see.page/m/gmenounos/kw1281test/wiki)
- **MartijnD92/PyVCDS (Python).**
  - It states "THE ELM327 IS NOT SUPPORTED", because earlier ELM versions "have numerous bugs around raw CAN transport, which includes the clones".
  - It targets adapters that work with VCDS-type software (not HEX-CAN, not ELM327).
  - Reading known measuring blocks was "Not yet" implemented.
  - It notes that under KWP2000 "blocks" are just parameters to readDataByLocalIdentifier (service 0x21).
  - All of this is from a search snippet; I did not read the full README.
  — [GitHub MartijnD92/PyVCDS](https://github.com/MartijnD92/PyVCDS)
- **OVMS VW TP2.0 poller engine (C++, open source).**
  - Michael Balzer, May 2021. Based on Wiltshire's write-up and tested on a Seat Mii.
  - Poll entries set TXID to the gateway base ID (0x200) and RXID to the 8-bit logical ECU ID. Example: `obd can1 req dev -v 200 1f 22f197`.
  - "VW gateways currently do not support multiple open channels."
  - The engine keeps an idle channel open until the keepalive times out. To close it explicitly, poll ECU ID 0.
  - For debugging it recommends logging the 0x200 to 0x3FF CAN range.
  — [OVMS dev list](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC/)
- **Keepalive timing from a commercial stack.** The NI VWTP API says you must run the ConnectionTest routine about once per second to keep the channel open. This is a search snippet. — [NI manual (manualsonline)](https://portablemedia.manualsonline.com/manuals/mfg/national_instruments/372139b01.html?p=25)
- **cedricp/ddt4all.** A Python OBD tool, focused on Renault, that lists full STN/STPX support. I found no evidence that it handles VW TP2.0 or measuring blocks. It is a possible reference for driving an STN from Python. — [GitHub cedricp/ddt4all](https://github.com/cedricp/ddt4all)
- **xerootg/esp32_tp20_datalogger.** A VW TP2.0 datalogger for the ESP32 with a native CAN controller, not ELM. Found by title only; not fetched. — [relatedrepos listing](https://relatedrepos.com/gh/xerootg/esp32_tp20_datalogger)
- **OBDLink hardware documentation.** It lists "ISO 11898 (raw CAN)" among supported non-legislated protocols. I did not find STN-specific TP2.0 documentation (STPX etc.); the STN2120 datasheet defers to the OBDLink Family Reference and Programming Manual. — [OBDLink manual (Parallax PDF)](https://forums.parallax.com/uploads/attachments/47054/82051.pdf); [STN2120 datasheet](https://www.scantool.net/scantool/downloads/206/stn2120-ds.pdf)
- **Standard.** TP2.0 is published as SAE J2819 (paywalled). — [SAE J2819](https://saemobilus.sae.org/standards/j2819_201905-tp20-vehicle-diagnostic-protocol)

### Inferences
- elm-vag-block-js (MIT, works over a plain ELM327) and kwp-android-logger (BSD) are the most directly reusable code for a Python port. Read their source for the exact AT sequence:
  - expected: header, receive filter, CAN auto-formatting off, a 7-byte C0 setup frame to 0x200, then switching the header and filter to the negotiated IDs
  - This sequence is my expectation; I did not verify it against their code.
- The STN2232 in the OBDLink EX should handle TP2.0 better than clone ELMs. STN raw-CAN features (STPX, flow-control and filter commands) exist, but I found no published TP2.0-on-STN recipe.
- Engine on a silent gateway: the classic channel-setup frame is the 7 bytes `01 C0 00 10 00 03 01` on ID 0x200, with the reply on 0x201. This is common community knowledge consistent with the jazdw description, but I did not quote it from a fetched source.
- Possible causes of "no reply":
  - wrong bus or pins
  - CAN auto-formatting adding a PCI byte (must be off)
  - wrong DLC
  - the receive filter not allowing 0x201
  - the ignition not on

### Gaps
- Not fetched or not found: vwtool, OpenVehicleDiag (rnd-ash), Macchina VW examples, Arduino KW1281 projects, AndrOBD's VAG plugin details. I have no verified facts on their adapter support.
- python-can-isotp does not apply directly: TP2.0 is not ISO-TP, and I found no PyPI package implementing VW TP2.0.
- I found no source documenting the exact STN/OBDLink command sequence for TP2.0.

## Commercial apps: do any read measuring blocks on 2004–2009 Audis via ELM327/STN?

### Takeaway
Car Scanner ELM OBD2 explicitly supports custom "VW TP2.0 Group Item" sensors (unit, group, item 1–4) on generic ELM327-type adapters. That is the strongest evidence that TP2.0 measuring blocks are readable with this class of hardware. OBDLink's own app offers only generic OBD-II for Audi. Carista's R8 page covers only the 2010–2015 Mk1, and it lists only "basic OBD2" live data.

### Cited Findings
- **Car Scanner ELM OBD2.**
  - The sensor editor has a decode scheme "VW TP2.0 Group Item". The user sets the unit (module address), the group number and the item (1–4).
  - Example: DSG DQ200 fluid temperature = unit 02, group 11, item 1.
  - The changelog lists "VW TP2.0 Readings" and profiles labelled "UDS + VWTP2.0 AT/DSG".
  - The page names no adapter requirement.
  — [carscanner.info VW TP2.0 Groups](https://carscanner.info/category/%d0%b1%d0%b5%d0%b7-%d1%80%d1%83%d0%b1%d1%80%d0%b8%d0%ba%d0%b8)
- **OBDLink app.**
  - "Generic DTCs and Generic Live Parameters are supported for Audi vehicles". OEM DTCs and OEM live parameters are not.
  - There is no Enhanced OEM add-on for Audi.
  - The article points Audi owners to Carista.
  — [OBDLink support article 43000705533](https://support.obdlink.com/support/solutions/articles/43000705533)
- **Carista on the R8.**
  - The R8 Mk1 page says "Your Audi R8 Mk1 from 2010 to 2015 is supported". 2008/2009 cars are not mentioned.
  - Features: 26 diagnosable systems (including Engine and CAN gateway); live data limited to "Vehicle mileage information" and "Basic OBD2 live data"; 5 service functions (battery registration, ECU info, emission tests and others), with no oil reset listed.
  — [Carista R8 Mk1](https://carista.com/apps/supported-cars/audi/r8/42new)
- **Carista adapters and protocols.**
  - OBDLink's FAQ lists Carista among apps that work with OBDLink adapters for select makes, Audi included. — [OBDLink FAQ](https://www.obdlink.com/faq/)
  - Carista is said to support VAG cars using "the CAN or UDS communication protocol". This is a search-summary claim from an audiworld thread; I did not verify the wording. — [audiworld Carista thread](https://www.audiworld.com/forums/audio-video-security-discussion-15/introducing-carista-obd2-android-app-vag-diagnostics-customization-2868012/)
- **OBDeleven.**
  - Its German "ELM327 apps" page exists, but it returned HTTP 403 to my fetch.
  - A search snippet suggests that OBDeleven 3 supports VAG coding and that ELM327 adapters can read and clear faults. Unverified.
  — [obdeleven.com/de/elm327-apps](https://obdeleven.com/de/elm327-apps)
- **Ross-Tech on the R8 (42), from 2008.**
  - Engines: BYH (4.2 V8) and BUJ (5.2 V10).
  - Modules include 01 Engine, 11 Engine Electronics 2, 17 Instrument Cluster, 19 CAN-Gateway and 09 Central Electronics (before MY 2009).
  - Listed interfaces: HEX-V2, HEX-NET, HEX+CAN. No KKL/K-line interface is listed.
  — [Ross-Tech wiki Audi R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))

### Inferences
- Ross-Tech lists only CAN-capable interfaces for the R8, and 2008-era Audis with a CAN gateway (address 19) usually run diagnostics over TP2.0/KWP2000 on CAN. So K-line init failing is expected, and TP2.0 via the gateway is the right path. This is an inference, not confirmed protocol documentation.
- The R8 has two engine controllers (01 and 11, master/slave on the V8/V10). Oil-level data may sit in 01 or in the instrument cluster (17).
- On the related B7 RS4 4.2 V8, a forum user read engine block 009 (oil level, mm) and cluster block 007 ("Oil level II", ml). This is from a search summary; I did not fetch it. Try both 01 and 17 on the R8. — [rs246 forum](https://forum.rs246.com/viewtopic.php?p=818042)
- Car Scanner (on Android or iOS, used with the OBDLink EX only through a PC bridge; the EX is USB-only) could be a quick test: does a "VW TP2.0 Group Item" sensor on unit 01 or 17 return data on the R8? That would separate hardware/wiring problems from our software.
  - Caveat: the EX is USB/Windows-oriented, so a Bluetooth/Wi-Fi ELM or an OBDLink MX+/CX may be needed for phone apps. I have not verified this.

### Gaps
- I found no source showing VCDS-Lite or KKL working on a 2008 R8, and no Torque Pro VAG extended-PID packs for KWP2000 groups.
- Carista's coverage of 2008/2009 R8s is unconfirmed: the page says 2010–2015.

## Reverse-engineering methodology: sniffing a working tester

### Takeaway
I found no published, step-by-step capture of a VCDS or OBDeleven TP2.0 session. Projects like OVMS (and implicitly jazdw) instead derived TP2.0 from logs of the 0x200–0x3FF ID range. Practical approach: put a second CAN interface (CANable/SLCAN, or an STN in monitor mode) on a Y-splitter, log IDs 0x200–0x7FF while a working tester connects, then replay the exact frames.

### Cited Findings
- **Methodology statements found.**
  - OVMS recommends capturing "can log start monitor crtd 200-3ff" to debug TP2.0. — [OVMS dev list](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC/)
  - jazdw says its TP2.0 description was reverse-engineered from third-party documents and logs. — [jazdw.net/tp20](https://jazdw.net/tp20)
- **CSS Electronics.** It documents general CAN sniffing and reverse-engineering with SavvyCAN (filter by ID, live streaming). It is generic, not VAG-specific. — [CSS Electronics CAN sniffer](https://www.csselectronics.com/pages/can-bus-sniffer-reverse-engineering); [CSS SavvyCAN](https://www.csselectronics.com/screen/page/can-bus-interface-savvycan)
- **MQB-sniffer.** An existing VW CAN sniffer project (MQB platform; not fetched). — [GitHub mrfixpl/MQB-sniffer](https://github.com/mrfixpl/MQB-sniffer)
- **Hackaday caveat.** A project log is titled "can sniffing not possible via obd2 port": on gatewayed cars the OBD port only carries diagnostic traffic. That is fine for sniffing a tester session, but it means no passive powertrain data. Title only; not fetched. — [Hackaday log 28235](https://hackaday.io/project/6288/log/28235-can-sniffing-not-possible-via-obd2-port)
- **PyVCDS.** It describes tracing both VWTP/KWP transactions and raw VWTP traffic, a model for a logging layer. — [GitHub MartijnD92/PyVCDS](https://github.com/MartijnD92/PyVCDS)
- **K-line timing.** kw1281test's issue thread explains why 5-baud wakeup timing needs FTDI break control. This is relevant if K-line logging or emulation is attempted. — [kw1281test issue #35](https://github.com/gmenounos/kw1281test/issues/35)

### Inferences
- Recommended capture setup:
  - OBD Y-splitter, with a working tester (borrowed VCDS HEX-CAN, OBDeleven or Carista) on one leg and a listen-only CAN adapter on the other, at 500 kbit/s on pins 6/14. Using the OBDLink EX for this is plausible (STMA/ATMA monitor), but a CANable with SavvyCAN or candump is more reliable at full bus load.
  - Record the C0 setup frame, the negotiated TX/RX IDs, the A0/A1 timing parameters, and the KWP2000 requests (e.g. `10 89` session, `21 xx` readDataByLocalIdentifier for group xx).
  - Then replay those frames from the Python tool.
- For K-line (only if some module turns out to be K-line), a logic analyser behind a K-line transceiver on pin 7 can capture the 5-baud address byte and the key bytes.

### Gaps
- I found no specific published example of someone sniffing VCDS or OBDeleven TP2.0 with SavvyCAN. The OBDLink forum gave no results.

## Audi R8 (2007–2009) owner reports with Carista, Car Scanner or OBDeleven

### Takeaway
I found no first-hand owner reports for 2007–2009 R8s with these apps. The only R8-specific signals are Carista's 2010–2015 coverage statement, Ross-Tech's CAN-only interface list, and an Audi bulletin restricting R8 oil-consumption measurement to certified technicians.

### Cited Findings
- **Carista.** It claims R8 Mk1 support for 2010–2015 only. — [Carista R8 Mk1](https://carista.com/apps/supported-cars/audi/r8/42new)
- **Audi bulletin.** It covers R8 oil-consumption measurement for model years 2008–2015 and limits it to R8-certified technicians. — [NHTSA TSB MC-10120687](https://static.nhtsa.gov/odi/tsbs/2015/MC-10120687-9999.pdf)
- **Parts catalogue.** An engine oil level sensor exists for the 2009 R8 (part 420907660), confirming an electronic oil-level sensor on the car. — [Audi Westlake parts](https://parts.audiwestlake.com/p/Audi_2009_R8/Engine-Oil-Level-Sensor/48926621/420907660.html)

### Gaps
- My searches did not surface r8talk.com or audi-sport.net threads on Carista, Car Scanner or OBDeleven for 2007–2009 R8s; this needs direct forum searches. The audi-sport.net thread found ([408522](https://www.audi-sport.net/xf/threads/408522/)) was not fetched.
- I found no documented R8 measuring-block numbers for oil level or temperature.
