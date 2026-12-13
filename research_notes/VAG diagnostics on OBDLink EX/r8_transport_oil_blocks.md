# Audi R8 (Type 42, MY2007-2009, 4.2 FSI BYH, MED9.1): diagnostic transport, oil level / oil temperature, VAG measuring-block formulas

## (a) Which diagnostic transport does the 2007-2009 R8 use at the DLC, and for which modules?

### Takeaway
Ross-Tech classes the R8 (42) as a CAN-diagnostics car from 2007, not a K-line car. Manufacturer diagnostics go through a PQ35-family CAN gateway, J533 part 1K0 907 530 (address 19). For cars of this generation that means VW TP2.0 + KWP2000 on the DLC CAN pins (6/14, 500 kbit/s); TP2.0 is inferred, because no source names the protocol for the R8. A real VCDS autoscan of a 2008 R8 V8 shows 22 modules answering through that gateway, including both engine ECUs (01, 11) and the instrument cluster (17). The K-line silence your lab saw is what a CAN car should do. The TP2.0 silence is not explained by any source and is most likely a test-setup or conditions issue (see Inferences).

### Cited Findings
- Ross-Tech's CAN list includes "2007+ Audi R8 (42 chassis)" among cars that use CAN for diagnostics, and notes that 2010+ cars may carry "FG" in the VIN. — [Ross-Tech: CAN-bus cars](https://www.ross-tech.com/vcds/canbus.php)
- The same page says most 2008+ VAG cars need a CAN interface. It also says some holdover models (for example the 2008 New Beetle) kept K-line for manufacturer diagnostics and used CAN only for EPA-mandated generic OBD-II. The R8 is not listed as a holdover. — [Ross-Tech: CAN-bus cars](https://www.ross-tech.com/vcds/canbus.php)
- Ross-Tech wiki, R8 (42) page: chassis 42/FG, platform AU714. Supported interfaces are HEX-V2, HEX-NET and HEX+CAN (discontinued); all are CAN-capable. The DLC is in the driver footwell near the pedals, behind a cover. Engines: 4.2 V8 BYH and 5.0 V10 BUJ. Address 01 engine label 079-910-560-BYH.CLB; 11 = Engine Electronics 2; 19 = CAN-Gateway, label 1K0-907-530.lbl. — [Ross-Tech wiki: Audi R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))
- Known quirk (MY2010+ only): the BCM replaces the Central Electronics, and all doors must be unlocked or the BCM blocks scan-tool communication. MY2007-2009 cars have the older Central Electronics (09), so this quirk should not apply to them. Parking aid is address 76 up to MY2009 and address 10 from MY2010. — [Ross-Tech wiki: Audi R8 (42)](https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42))
- A real VCDS 15.7.3 autoscan of a 2008 R8 4.2 (VIN WUAZZZ4208N005004, 36,320 km) shows header "Chassis Type: 42 (1K0)". Addresses scanned: 01 02 03 08 09 11 31 14 15 16 17 19 25 37 42 46 47 52 56 6C 76 77. Key modules:
  - 01 Engine: label 079-910-560-BYH1.clb, part 420 910 560 L / HW 420 907 560, component "4.2L V8 ... /4V FS", coding 011000031B0F0120.
  - 11 Engine II: label 079-910-560-BYH2.clb, same part and coding as 01.
  - 17 Instruments: 420 920 930 C, "KOMBIINSTR. VDO", label 420-920-xxx-17.clb.
  - 19 CAN Gateway: 1K0 907 530 P / HW 1K0 907 951, "J533 Gateway", label 1K0-907-530-V3.clb.
  - 25 Immobilizer: in the cluster (420 920 930 C).
  - 09 Cent. Elect.: 8P0 907 279 L.
  - 02 Auto Trans (R tronic): 420 910 156, "SL600 4.2L FSI HDZ".
  - The printout has no "Protocol:" line. — [Ross-Tech forum thread 5012](https://forums.ross-tech.com/index.php?threads/5012/)
- A different R8 thread (r8talk, supercharged V8) also shows part 420 910 560 and component "4.2L V8/4V FSI". — [r8talk thread 119201, via search snippet](https://www.r8talk.com/threads/back-in-a-r8-question-on-stasis-scd-v8.119201/)
- TP2.0 mechanics (generic VAG, not R8-specific):
  - The channel-setup request goes out on CAN ID 0x200 and the module answers on 0x200 + its logical address (engine 0x01 answers on 0x201). Channel parameters must follow immediately on the negotiated IDs. — [jazdw-software Google group, "VW Transport Protocol 2.0"](https://groups.google.com/g/jazdw-software/c/ktJy00gzv-U)
  - On ELM327-type adapters, the setup reply may repeat until the ECU times out waiting for channel parameters. Users report getting setup replies but then "NO DATA". — [jazdw-software group thread](https://groups.google.com/g/jazdw-software/c/EMob6kjhKt4)
  - A keep-alive (connection test) is needed about once per second. — [NI VWTP Connect docs](https://www.ni.com/docs/en-US/bundle/automotive-diagnostic-command-set-toolkit-labview-api-ref/page/vwtp-connect-vi.html)
  - VW gateways do not support several open channels at once. — [OVMS dev list](https://lists.openvehicles.com/archives/list/ovmsdev@lists.openvehicles.com/thread/FDVRIIZNUR765CESHVMECH73E4DF4EOC)
  - TP2.0 is published as SAE J2819. — [SAE J2819](https://saemobilus.sae.org/standards/j2819_200802-tp20-vehicle-diagnostic-protocol)

### Inferences
- "Chassis Type: 42 (1K0)" plus the 1K0 907 530 gateway put the R8 in the Golf V / A3 8P (PQ35) gateway family. That family carries VAG manufacturer diagnostics as KWP2000 over TP2.0 on the DLC CAN pins at 500 kbit/s. K-line is not used for manufacturer diagnostics, so the lack of 5-baud key bytes is expected. (Inferred from the gateway part family; no source states the R8's protocol in so many words.)
- Many interior modules carry Golf/A3 8P0/1K0 parts (Central Electronics 8P0 907 279, steering wheel 8P0 953 549, park assist 8P0 919 283, doors 8P0 959 80x). The "B7 A4 / Gallardo electronics" premise holds only for the RNS-E (8E0-035-192) and some 8J0 (TT) parts. The diagnostic backbone is PQ35-style, not B7 K-line.
- The two legislated-OBD responders at 0x7E8 and 0x7EA are almost certainly the two MED9.1 ECUs (01 and 11; one ECU per cylinder bank on the R8 V8, as on the RS4). This is inferred from the two ECUs sharing part and coding in the autoscan. It means the DLC CAN pins and the bus to the engines physically work, so a dead TP2.0 is unlikely to be a wiring or pin problem.
- Likely reasons TP2.0 to 0x200 got no reply (inferred, not sourced for the R8):
  - The ignition was not ON (terminal 15). PQ35 gateways sleep, and wake for KWP diagnostics only with ignition on.
  - The setup frame was malformed. The standard frame is 7 bytes, `[dest_logical_addr, 0xC0, 0x00, 0x10, 0x00, 0x03, 0x01]`; the variant with 0x03/0x01 meaning "tester RX ID 0x300" is commonly cited.
  - The adapter used ISO 15765 auto-formatting (PCI byte or padding added). TP2.0 frames must be raw.
  - The adapter's receive filter or mask hid 0x201..0x2xx.
  - Some sources use 0x200 for the gateway-routed setup and expect the reply at 0x200 + destination; check that the filter accepts 0x201 (engine) and 0x211 (engine II).
  - Treat each of these as a hypothesis, not a finding.

### Gaps
- No public R8 autoscan found that prints a protocol label. Newer VCDS printouts sometimes show "Protocol: KWP2000" / "UDS" per module; the 2016 scan found shows none.
- Could not fetch r8talk.com threads directly (they redirect to a Tollbit paywall), so R8-specific forum statements here come from search snippets.
- No source found that says whether the R8's 1K0 907 530 gateway needs ignition on and engine off, or whether an aftermarket alarm or immobilizer interferes.
- No Audi SSP for the R8 (42) electrical architecture was retrieved.

## (b) Which module and which measuring block / value holds oil level and oil temperature, with formula and units?

### Takeaway
On the R8 V8 there are two oil sensors. G266 (combined oil level and temperature sensor, part 420 907 660) sits in the dry-sump oil tank and is reported to feed the **instrument cluster (17)**. G664 (oil temperature at the oil filter housing) feeds the **engine ECUs (01/11)**. On the closely related B7 RS4 4.2 FSI (MED9.1), oil level is readable both in **engine group 009, field 1 (mm, with the warning threshold beside it)** and in **cluster group 007, field 1 "Oil level II" (ml)**. No source gives verified R8 group numbers, so the RS4 groups are a lead to try on 01, 11 and 17, not a confirmed R8 map.

### Cited Findings
- R8 forum report, V8: "there are in fact 2 oil temperature sensors". One is at the front of the oil filter housing (G664) and feeds the engine ECUs. The other is at the front of the oil tank (G266) and feeds the instrument cluster. Advanced measuring values in the engine ECU and in the cluster each show their own oil temperature, and the two can differ because the pump oil and the tank oil are at different temperatures. — [r8talk "R8 V8 oil temp question", via search snippet](https://www.r8talk.com/threads/r8-v8-oil-temp-question.180817/) (forum claim; the thread itself could not be fetched)
- An R8 owner says it takes 10+ miles of driving to reach about 90 °C oil temperature. — same thread, via search snippet
- G266 part number **420907660**, O-ring N90974501. The sensor is built into the oil tank; replacing it requires removing the bumper and headlight. It can be changed without draining because the oil sits below the sensor opening. — [RS246 thread t=123049](https://forum.rs246.com/viewtopic.php?t=123049) (this thread is in the RS6 C6 section; the "420" prefix is the R8 parts prefix, so the part is R8/RS-shared. Flag: the car in the thread is not confirmed to be an R8.)
- **B7 RS4 4.2 FSI (related engine, not R8):** Engine (01) measuring block **Group 009 "General (Oil Level && Fuel Consumption)"**: field "Oil Level (G266)" = 38.0 mm; another field "Oil Level (G266) Warning Threshold" = 50.0 mm. — [RS246 "VCDS oil level threshold request" t=133810](https://forum.rs246.com/viewtopic.php?t=133810)
- **B7 RS4:** engine block 009 field 1 read 77.5 mm after topping up. Instruments (17) block **007**, field 1 **"Oil level II"**, read **2540 ml**, and the value appears to cap at a maximum. — [RS246 "Help needed re oil level" t=122426](https://forum.rs246.com/viewtopic.php?t=122426)
- G266 measures level thermally: it heats the element and times how long it takes to cool. A longer cooling phase means lower oil. The same unit also reports oil temperature. Oil temperature generally appears in the Instruments (17) measuring blocks. — [audizine G266 thread / VW forum, via search snippets](https://www.volkswagenforum.co.uk/threads/oil-temp-level-temp-sensor-fault-00562-with-video-and-vcds-diagnostics.33992/)
- DTC 00562 = G266 open or short circuit, or implausible signal, "between Oil Level/Oil Temperature Sensor (G266) and the dash panel insert". This confirms that on these platforms G266 is wired to the cluster (Kombi). — [VW forum 00562 thread](https://www.volkswagenforum.co.uk/threads/oil-temp-level-temp-sensor-fault-00562-with-video-and-vcds-diagnostics.33992/)
- In a related case, the cluster showed a fixed default oil temperature because a coding bit (long-life service, cluster coding byte 7) was wrong, so engine and cluster were not exchanging oil data. — [search snippet, Skoda/VW forum](https://www.briskoda.net/forums/topic/439308-oil-temp-display-under-50-%C2%B0c-in-mfd/) (not an R8)
- VCDS Advanced Measuring Values on UDS-era Audi engines expose "Oil Temperature" (for example parameter #547 on a B8 S4) and IDE00196 "Engine oil temperature" (Touareg). These are UDS-era examples, not MED9.1/R8. — [AudiWorld B8 S4 thread](https://www.audiworld.com/forums/s4-b8-platform-discussion-134/oil-level-via-vag-com-2818864/); [ClubTouareg](https://www.clubtouareg.com/threads/normal-operating-oil-temperature-for-3-0tdi-204ps-2015-year.301953/)
- **Oil-level check procedure, R8:**
  - Audi owner's manual (R8 Coupé): park on level ground, leave the engine idling, wait about two minutes, then read the level in the infotainment display under "Servicing & checks > Oil level". The display is "intended solely for information purposes". A low-oil warning appears in the cluster. Consumption up to about 0.5 L/1000 km is normal. — [Audi R8 owner's manual mirror](https://www.instruccionesaudi.com/R8/en_GB/ba/page_00448.htm) (model years not stated; the MMI wording suggests the later 42 or 4S)
  - Audi R8 2015 maintenance manual, as summarised by search: oil at about 100-110 °C, idle about 2 min, then wait about 2 min after switch-off on level ground. — [manualslib Audi R8 2015 maintenance p.59](https://www.manualslib.com/manual/2516703/Audi-R8-2015.html?page=59) (not fetched directly; 2015 model, may differ from 2007-2009)
  - Forum variants: wait 1 minute after switch-off on warm oil ([RS246 t=123049](https://forum.rs246.com/viewtopic.php?t=123049)); 5-10 minutes ([r8talk 174502](https://www.r8talk.com/threads/measuring-oil-level-properly.174502/)); idle 3+ minutes first ([r8talk 177184](https://www.r8talk.com/threads/no-oil-after-oil-change-at-dealership.177184/)). All three come from search snippets.
- An Audi TSB (2018, R8) says the customer can check the level only via the MMI, and that the system needs about 9 quarts in it before it can produce a reading. — [NHTSA MC-10138342](https://static.nhtsa.gov/odi/tsbs/2018/MC-10138342-9999.pdf)
- Service dipstick T40178 was superseded by T40178-B, which adds R8 measurement. A 2019 R8 V10 TSB describes "engine oil level too low" after short drives that clears at idle, with the level confirmed with dipstick T40178A. — [AudiWorld D5 dipstick thread](https://www.audiworld.com/forums/a8-s8-d5-platform-discussion-221/dipstick-d5-a8s-2971545-printthread/); [NHTSA MC-10157234](https://static.nhtsa.gov/odi/tsbs/2019/MC-10157234-9999.pdf)

### Inferences
- Read sequence for a 2007-2009 R8 4.2. This is a hypothesis to try once a TP2.0/KWP2000 session works: Read Data By Local Identifier = service 0x21 with the group number as the local ID, e.g. `21 09`.
  - Address 01 (and 11): group 009 for oil level in mm and the warning threshold. This follows the B7 RS4, which uses the same MED9.1-generation 4.2 FSI.
  - Address 17: group 007 for "Oil level II" in ml, plus the low-numbered cluster groups (typically 001-004) for oil temperature.
  - Each field comes back as a (formula byte, a, b) triplet and is decoded with the table in section (c). Expected decodes: oil temperature with formula 5, giving °C; oil level in mm with formula 13 or 65, giving mm; oil level in ml with formula 54 or similar 16-bit counts. These formula IDs are guesses, not observed.
- The engine's own oil temperature (G664) will most likely sit in an engine group alongside coolant temperature. No source gives the group number for MED9.1 BYH.
- The R8 is not in the RS4 B7 engine family label-wise. Its label is 079-910-560-BYH, while the RS4 BNS uses 079-906-560-family labels (assumed). The group layout could still differ.

### Gaps
- No verified R8 (42) measuring-block map for 01/11/17 found. The BYH .clb label file content is not public.
- No R8 source confirms whether the cluster or the engine computes the "oil level" shown in the DIS/MMI on 2007-2009 cars. The evidence (G266 wired to the cluster, DTC 00562 description, the r8talk statement) points to the cluster.
- No source gives the oil-temperature group number on the R8 cluster or engine.
- No Audi SSP for the R8 / 4.2 FSI dry sump found online in this pass.

## (c) VAG KWP2000 / KW1281 measuring-block formula table

### Takeaway
Each 3-byte measuring-block field is [formula ID, a, b], and the value is computed from a and b. A public table maps 70 formula IDs to their computation. It came from Nefarious Motorsports and was republished as a GitHub gist. In it, ID 1 = rpm 0.2·a·b, ID 5 = °C 0.1·a·b − 10·a (equal to a·(b−100)·0.1), and ID 19 = litres a·b·0.01.

### Cited Findings
Source: ["KWP1281 Measuring Block Value Formulas" gist by mnaberez (2018), citing nefariousmotorsports.com/forum/index.php?topic=22.0](https://gist.github.com/mnaberez/453fb349a9a46283ac4f789181b792ac). Byte 1 = formula ID, a = byte 2, b = byte 3. The same scheme is used in KW1281 group reads and in KWP2000 service 0x21 group reads on TP2.0.

| ID | Computation | Unit |
|---|---|---|
| 1 | 0.2·a·b | rpm |
| 2 | 0.002·a·b | % |
| 3 | 0.002·a·b | deg |
| 4 | abs(b−127)·0.01·a; ATDC if b>127 else BTDC | deg |
| 5 | 0.1·a·b − 10·a  (= a·(b−100)/10) | °C |
| 6 | 0.001·a·b | V |
| 7 | 0.01·a·b | km/h |
| 8 | 0.1·a·b | – |
| 9 | (b−127)·0.02·a | deg |
| 10 | b==0 → "COLD" else "WARM" | – |
| 11 | 0.0001·a·(b−128)+1 | – |
| 12 | 0.001·a·b | Ohm |
| 13 | (b−127)·0.001·a | mm |
| 14 | 0.005·a·b | bar |
| 15 | 0.01·a·b | ms |
| 16 | bit flags: b = bits, a = mask of the bits used | – |
| 17 | chr(a) chr(b) | text |
| 18 | 0.04·a·b | mbar |
| 19 | 0.01·a·b | L |
| 20 | a·(b−128)/128 | % |
| 21 | 0.001·a·b | V |
| 22 | 0.001·a·b | ms |
| 23 | b/256·a | % |
| 24 | 0.001·a·b | A |
| 25 | (b·256 + a)/182 (gist also writes b·1.421 + a/182; inconsistent) | g/s |
| 26 | b − a | °C |
| 27 | abs(b−128)·0.01·a; ATDC if b<128 else BTDC | deg |
| 28 | b − a | – |
| 29 | b<a → "1.Kennfeld" else "2.Kennfeld" | map |
| 30 | b/12·a | deg k/w |
| 31 | b/2560·a | °C |
| 32 | b>128 ? b−256 : b | – |
| 33 | 100·b/a (a==0 → 100·b) | % |
| 34 | (b−128)·0.01·a | deg / kW |
| 35 | 0.01·a·b | l/h |
| 36 | b·10 + a·2560 | km |
| 37 | (unused / unnamed) | – |
| 38 | (b−128)·0.001·a | deg k/w |
| 39 | b/256·a | mg/h |
| 40 | b·0.1 + 25.5·a − 400 | A |
| 41 | b + a·255 | Ah |
| 42 | b·0.1 + 25.5·a − 400 | kW |
| 43 | b·0.1 + 25.5·a | V |
| 44 | chr(a):chr(b) | h (time) |
| 45 | 0.1·a·b | /100 |
| 46 | (a·b − 3200)·0.0027 | deg k/w |
| 47 | (b−128)·a | ms |
| 48 | b + a·255 | – |
| 49 | (b/4)·a | mg/h |
| 50 | (b−128)/(0.01·a); a==0 → (b−128)/0.01 | mbar |
| 51 | ((b−128)/255)·a | mg/h |
| 52 | b·0.02·a − a | Nm |
| 53 | (b−128)·1.4222 + 0.006·a | g/s |
| 54 | a·256 + b | count |
| 55 | a·b/200 | s |
| 56 | a·256 + b | WSC |
| 57 | a·256 + b + 65536 | WSC |
| 58 | 1.0225·b; if b>128 then 1.0225·(256−b) | \s |
| 59 | (a·256 + b)/32768 | – |
| 60 | (a·256 + b)·0.01 | s |
| 61 | (b−128)/a; a==0 → (b−128) | – |
| 62 | 0.256·a·b | S |
| 63 | chr(a)+chr(b)+"?" | text |
| 64 | a + b | Ohm |
| 65 | 0.01·a·(b−127) | mm |
| 66 | (a·b)/511.12 | V |
| 67 | 640·a + b·2.5 | deg |
| 68 | (256·a + b)/7.365 | deg/s |
| 69 | (256·a + b)·0.3254 | bar |
| 70 | (256·a + b)·0.192 | m/s² |

- The gist header reads "Blocktitle 0xE7 (dez. 231)": 0xE7 is the KW1281 block title for a group-reading response. It also gives the mapping R6L = B, R7L = A. Some units are garbled in the source, and it carries no licence. — [gist](https://gist.github.com/mnaberez/453fb349a9a46283ac4f789181b792ac)
- Ross-Tech describes measuring blocks as the VAG-1551/1552 function 08 equivalent: groups of 4 fields. It does not publish the formula table. — [Ross-Tech VCDS measuring blocks tour](https://www.ross-tech.com/vag-com/tour/m-blocks.html)

### Inferences
- Formula 5 algebra: 0.1·a·b − 10·a = a·(b − 100)·0.1. The formula quoted in the brief, a·(b−100)·0.1, is therefore identical to the gist's.
- IDs above about 70 exist in later ECUs: text and lookup-table formulas such as 0x3F, 0x5F and 0xA0+, which carry inline text or a table index. The gist does not cover them. Expect unknown IDs from 2007+ KWP2000 modules and log the raw a, b values.

### Gaps
- The original Nefarious Motorsports thread was not fetched. The gist is a secondary copy with known garbling (ID 25 is inconsistent; some units are mojibake).
- Did not retrieve an independent second source to cross-check the full table, such as the jazdw vag-blocks source code or blafusel.de. Cross-check before relying on uncommon IDs.
