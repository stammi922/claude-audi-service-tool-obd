# 04 — Reading and writing: fault codes, measuring groups, clearing, coding

**Summary.** The tool reads three kinds of data: OBD-II (engine only), KWP2000 over TP 2.0 (every module behind the gateway), and UDS (not present on this car). It can change the car in exactly three ways: OBD-II mode 04 (clear engine codes), KWP `14 FF 00` (clear one module's codes) and KWP `3B 9A` (re-send a module's **own** coding). Every write needs a typed confirmation word. The coding write builds every byte from the module's own identity, refuses below 12.0 V and verifies by reading the identity back. On 2026-12-13 one coding write and one clear were done on the R8's tire-pressure module (J502, id 29). They fixed the TPMS warning. Every run, reading and write lands in the SQLite history DB.

Confidence tags: **[measured]** on this car, **[code]** what the code does, **[web]** public sources, **[hypothesis]** not verified. `Fn` = finding n in the DB `finding` table.

## Key facts

- KWP reads are limited to an allowlist in `kwp.call`: `10 89`, `1A …`, `18 …`, `21 …`, `3E`. Anything else raises `refused: … is not a read-only service` before touching the bus. [code; `test_write_services_refused_before_bus`]
- The only writes are `coding.recode_same` (`3B 9A`), `coding.clear_dtcs` (`14 FF 00`) and `obd.clear_dtcs` (`04`). The two KWP writes call `Channel.request` directly and bypass the allowlist on purpose. [code]
- Fault codes: `18 02 FF 00` → `58 <count> (<code hi> <code lo> <status>)*`. The VAG 5-digit code is the 16-bit number. The Bosch MED9.1 engines reject `18 02` (`7F 18 12`), so the tool falls back to `18 00 FF 00`. [measured; F18]
- Measuring groups: `21 <group>` → `61 <group>` + 3-byte fields `[formula, a, b]`. The tool decodes formulas `01 05 06 07 36 41` and shows all others raw. Formula `5F` is a text field: `5F <length> <ASCII…>`. [measured + code]
- Coding write on J502, measured: `3B 9A <workshop field 6> 30 30 33 30 03 06 72 1A` → `7B 9A`, no login, identity read back unchanged. The stored sensor IDs were cleared, the module learned the new wheel set within ~13 min of driving, and `14 FF 00` → `54 FF 00` then cleared the two codes. [measured; F22–F24]
- Safety gates: `RECODE <7-digit coding>` / `CLEAR <id>` typed confirmations; dry run unless `--send`; ≥ 12.0 V; `--expect` must equal what the module reports; read-back compare; one adapter user and one UI job at a time; owner approval recorded in `action.approved_by`. [code]
- The status page never builds its own frames. It maps buttons to CLI argument lists (`build_commands`) and runs `python -m audi_service.cli` as a subprocess, so the CLI's gates and recording apply. [code]

---

## 1. Fault codes

### 1.1 OBD-II (generic, engine only) — `audi-service dtc`

`obd.read_dtcs` sends mode `03` (stored), `07` (pending) and `0A` (permanent). In each positive reply (`43`/`47`/`4A`) it drops the leading count byte when the body length is odd, then decodes 2-byte DTCs: letter `PCBU[b1>>6]`, digit `(b1>>4)&3`, then three hex digits. `00 00` pairs are skipped. NoData counts as "none" [code]. Recorded as one `dtc_read` (source `obd`) on module `can:7E0`, with codes carrying `kind` = stored/pending/permanent.

Measured on this car: 0 codes (session 3, 2026-12-13) [measured].

### 1.2 KWP2000 over TP 2.0 (any module) — `audi-service vag-dtc <id>`

Request/response, J502 on 2026-12-13 (session 45), with the TP 2.0 framing [measured]:

```
tx 0x322: 11 00 04 18 02 FF 00            op 1 seq 1, length 0004, readDTCByStatus, group 02, all FF 00
rx 0x300: B2                               ECU ACK
rx 0x300: 20 00 08 58 02 05 F1 E4          op 2 (more, no ack): length 0008, 58 = positive, count 02, DTC 05F1 status E4
rx 0x300: 12 08 A6 60                      op 1 (last): DTC 08A6 status 60
tx 0x322: B3                               tester ACK
```

`kwp.read_dtcs` → `[DTC(1521, 0xE4), DTC(2214, 0x60)]`, printed as `01521  status 0xE4`. The count byte limits the list (`out[:count] if count`) [code].

- **VAG 5-digit codes** are the 16-bit value in decimal, zero-padded: `0x05F1` = 01521 "Sensor for Tire Pressure", `0x08A6` = 02214 "Tire Pressure Warning: Defective" [measured codes; texts from web: wiki.ross-tech.com/wiki/index.php/02214; F18].
- **Status byte**: stored raw. The tool does not decode it. What was observed [measured]:

  | Moment | 01521 | 02214 |
  |---|---|---|
  | Before the coding write (warning on) | `E4` | `60` |
  | Right after the same-coding write | `A4` | `20` |
  | Throughout the learning drive (8 reads, sessions 63–64) | `A4` | `20` |
  | After `14 FF 00` | — | — |

  The only change was bit 6 (`0x40`) going off after the module re-initialised, so bit 6 probably means "currently present" [hypothesis]. `E4 & 0x1F = 4` might be the elaboration "no signal / communication" [hypothesis, F18]. Learning does **not** clear stored codes; a separate clear is needed [measured; F23].
- **Engine fallback**: MED9.1 answers `18 02 FF 00` with `7F 18 12` (subFunctionNotSupported). `read_dtcs` catches exactly that NRC and retries `18 00 FF 00` → `58 00` (none) on both 01 and 15 [measured sessions 37–41; `test_dtcs_fall_back_to_18_00_for_bosch_engine`]. Any other NRC is raised.
- Cluster 07: `18 02 FF 00` works, no codes [measured session 39].
- NRC names the tool knows: `10 generalReject, 11 serviceNotSupported, 12 subFunctionNotSupported, 22 conditionsNotCorrect, 31 requestOutOfRange, 33 securityAccessDenied`. `7F xx 78` (response pending) is handled in the transport, which keeps waiting [code `tp20.Channel.request`].

### 1.3 UDS — `audi-service uds-dtc <can id>`

`19 02 <mask>` over ISO-TP, 4-byte records `(SAE code, failure type, status)`, read-only [code]. **Unusable on this R8**: no module answers UDS on 0x700–0x7FF [measured; F7]. Kept for MQB-era cars.

## 2. Measuring groups (measuring blocks) — `audi-service vag-blocks <id> <group…>`

### 2.1 Wire format

`21 <group>` → `61 <group>` then N triplets. Example, engine 01 group 009 (task1 log, ignition on, engine off) [measured]:

```
tx 0x740: 11 00 02 21 09
rx 0x300: B2
rx 0x300: 21 00 1A 61 09 41 83 B1          length 0x1A = 26 = 2 + 8 x 3
rx 0x300: 22 41 44 B1 36 00 00 36
rx 0x300: 23 00 00 25 00 00 25 00
rx 0x300: 14 00 25 00 00 25 00 88          (last frame, op 1)
```

Fields: `41 83 B1 | 41 44 B1 | 36 00 00 | 36 00 00 | 25 00 00 | 25 00 00 | 25 00 00 | 25 00 88`.

### 2.2 Formulas the tool decodes (`kwp.FORMULAS`)

| Id | Unit | Formula | Status |
|---|---|---|---|
| 0x01 | rpm | 0.2·a·b | [web: mnaberez gist] matches engine idle 760 rpm (`01 C8 13`) [measured] |
| 0x05 | °C | a·(b−100)·0.1 | coolant 84–93 °C at idle (`05 0A B8`) [measured] |
| 0x06 | V | 0.001·a·b | cluster group 004: 13.8 V (`06 64 8A`) [measured] |
| 0x07 | km/h | 0.01·a·b | 0.0 km/h stationary [measured] |
| 0x36 | count | a·256+b | engine group 009 fields 3/4 [measured, meaning unknown] |
| 0x41 | mm | 0.01·a·(b−127) | engine 009 field 1: 65.5 mm engine off; 57.0 → 58.5 → 62.0 mm warming at idle; field 2 34–38 mm. Probably oil level G266 + threshold [hypothesis; F14] |

Every other formula id is printed `raw FF AA BB` and never guessed (Global Constraint in `docs/superpowers/plans/2026-12-13-tp20-protocol-b-oil.md`) [code; `test_unknown_formula_stays_raw`]. Seen raw on this car: `0x25` (very common, mostly `25 00 00`, which looks like an unused field; on J502 it carries status values), `0x53`, `0x14`, `0x11`, `0x12`, `0x13`, `0x15`, `0x17`, `0x19`, `0x1A`, `0x1B`, `0x21`, `0x24` (odometer km on cluster group 002 per the gist: b·10 + a·2560), `0x2C`, `0x4F`, `0x68`, `0x10`, `0x0E` [measured]. The full 70-entry KW1281 table is in `research_notes/VAG diagnostics on OBDLink EX/r8_transport_oil_blocks.md` §(c) [web, secondary copy with known garbling].

An unsupported group answers `7F 21 31` → printed `Group 007: negative response to 21: requestOutOfRange`, recorded as `kwp:block:007` with `error: …`, and the loop continues with the next group [measured engine 007, cluster 007/009, J502 018/019].

### 2.3 Text groups (formula 0x5F)

J502 groups 3/6/9/12/15/16/17 are text. The tool cuts the body blindly into triplets, so the text appears as pseudo-fields. Group 3 (stored sensor slot 1; ID replaced) [measured]:

```
5F 28 20 | 20 20 20 | 20 20 20 | 31 2E 30 | 30 30 2E | 30 30 30 | 2E 30 30 | 31 20 53 | 74 61 74 | 75 73 20 | 30 30 68 | 20 20 20 | 20 20 20 | 20 20 20 | 25 00 AD | 25 00 00 | 25 00 88
^^ ^^ = formula 5F, length 0x28 = 40 bytes of ASCII starting at the THIRD byte
```

Decoded: `"   1.000.000.001 Status 00h         "` followed by three real triplets (`25 …`). Meaning [measured; F17, F20]: groups 3/6/9/12 = the four stored wheel-sensor IDs, 15 = an empty fifth slot (`0.000.000.000`), 16 = the sensor heard right now (`0.000.000.000 Status 00h UB. niO 0.00bar` stationary; `1.000.000.001 Status 21h UB. iO 2.70bar` within ~30 s of driving), 17 = `0448 0001 0001 00 00 00 4904`-style counters. Groups 1/2/4/5/7/8/10/11/13/14 are `0x25`/`0x53` status fields (not decoded); 20 is formula `0x15`.

Pitfalls (all reproduced offline with real DB values) [code]:
- `kwp.read_group` decodes any pseudo-triplet whose first ASCII byte happens to be a known formula id: `'6'` = 0x36 → "count", `'A'` = 0x41 → "mm", and so on. The CLI then stores a **bogus `value_num`** for that field of a text group. Treat numeric values from 5F groups as noise.
- `ui/server.group_text` skips 3 bytes (`data[3:]`), but the text starts at byte 2. It **drops the first character**: group 16 shows `.000.000.000 Status 00h UB. niO 0.00bar` and group 17 shows `448 …`. It also decodes the trailing `25 xx xx` triplets, so group 3 ends in `% % %`. The test (`test_group_text_decodes_text_triplets`) uses a value with a leading space, so it doesn't catch this. Correct decode: `data[2 : 2 + data[1]]`.
- The F17/F20 texts came from a separate drive-logging script (`drive_log.py`, sessions 60 and 64; not in the repo) that decoded correctly.

### 2.4 How readings are stored

`cmd_vag_blocks` writes one `reading` per field: `source='kwp-block'`, `key='kwp:block:GGG:F'` (group 3 digits, field from 1), `value_text` = the printed string, `value_num` + `unit` when the string starts with a number. A failed group is stored as `kwp:block:GGG` with `value_text='error: …'` [code]. The UI's `_groups` joins the newest fields of each group (fields from the same read land within milliseconds), and `_oil` pairs engine group 009 field 1 (mm) with field 2 and the nearest coolant reading (`kwp:block:004:3` or `011:2`) [code].

Read conditions matter: on J502 parked sensors transmit rarely, so "not received" while stationary is expected [measured; F20]. The oil reading is only meaningful at warm idle [web: R8 manual "idle ~2 min"; hypothesis].

## 3. Writes

### 3.1 Clear OBD-II codes — `audi-service clear [-y]`

Prompt `Clear all stored DTCs and freeze-frame data? Type 'yes':` (or `-y`). It sends mode `04` and succeeds if any frame contains `0x44`. It records `action(kind='clear_dtc', description='OBD-II mode 04', request_hex='04', approved_by='owner (CLI prompt)')` [code]. **Never run on this car** (no such row in `action`) [measured]. Mode 04 also resets readiness monitors and freeze frames [web, general OBD-II]. There is no voltage gate, and the UI does not offer it [code].

### 3.2 Clear one module's KWP codes — `audi-service vag-clear <id>`

`coding.clear_dtcs` [code]:
1. Open the channel, `10 89`, read DTCs (with the 18 00 fallback), record a `dtc_read`.
2. None stored → print "No fault codes stored.", return `none` (exit 0, **no** action row).
3. Print `Stored: 01521  status 0xA4, 02214  status 0x20`. Ask `Type 'CLEAR 29' to clear these fault codes in module 0x29:`. Anything else → "Not confirmed. Nothing sent.", return `aborted` (exit 1, no action row).
4. Send `14 FF 00` (clearDiagnosticInformation, all groups; per kw1281test). If the reply is not `54…` → `refused`. Otherwise re-read DTCs and record them; the result is `ok` if none remain, else `still-stored`.
5. Write `action(kind='clear_dtc', description='KWP2000 14 FF 00', before='<codes>', request_hex='14FF00', response_hex, result, approved_by='owner (typed confirmation)')`.

Measured on J502, session 65 (after the learning drive) [measured; F24]:

```
tx: 11 00 04 18 02 FF 00     rx: B2 | 20 00 08 58 02 05 F1 A4 | 12 08 A6 20     tx: B3
tx: 12 00 03 14 FF 00        rx: B3 | 13 00 03 54 FF 00                          tx: B4
tx: 13 00 04 18 02 FF 00     rx: B4 | 14 00 02 58 00   (none)                    tx: B5
```

Learned sensor IDs (groups 3/6/9/12) stayed stored afterwards. The dashboard warning was gone at 13:42 [measured; note].

### 3.3 Re-send a module's own coding — `audi-service vag-recode-same <id> --expect <coding> [--send]`

Purpose: "recode with the same coding" (VCDS: address 65 → Coding → Do It! unchanged). On the R8 this makes J502 drop its stored wheel set and learn a new one on the next drive [web: Ross-Tech R8 TPMS wiki, r8talk threads; F2; measured F22–F23].

**Request layout** (KWP2000 writeDataByLocalIdentifier, local id 0x9A; layout from kw1281test `Tester.Kwp2000Diag.cs` and ovtsuite `diag/kwp2000.py`) [web + code `build_same_coding_request`]:

```
1A 9B body: part[0:12] | SW[12:16] | 03 | coding[17:20] | WSC[20:26] | text[26:]
3B 9A req : 3B 9A | WSC[20:26] (6) | SW[12:16] (4) | 03 | coding[17:20] (3)        = 16 bytes
```

Every byte comes from a fresh `1A 9B` read in the same channel. No byte is typed in. If byte 16 is not `03` the tool refuses to build a request ("identity layout not recognised"), so long-coding modules (gateway, engines) can never be written [code; `test_unknown_identity_layout_is_refused`]. The SW bytes are copied raw, so a high-bit SW byte (`B0`) is preserved.

**Worked example, J502, 2026-12-13 12:59 (session 62)** [measured; workshop field replaced with zeros]:

```
request   3B 9A 00 00 00 00 00 00 30 30 33 30 03 06 72 1A
TP 2.0 (body = 00 10 + request, 18 bytes, 7 per frame; seq continues after 10 89 = 0, 1A 9B = 1):
  ATRV -> 14.0V                                     voltage gate
  ATR0                                              plain ELM: no listen after the unacked frames
  tx 0x322: 22 00 10 3B 9A 00 00 00                 op 2 = more follows, no ACK
  tx 0x322: 23 00 00 00 30 30 33 30                 op 2
  ATR1
  tx 0x322: 14 03 06 72 1A                          op 1 = last, ACK wanted
  rx 0x300: B5                                      ECU ACK
  (A3/A1 keep-alive exchange)
  rx 0x300: 19 00 02 7B 9A                          positive reply 7B 9A
  tx 0x322: BA                                      tester ACK
  tx 0x322: A8                                      close
  ... 4 s settle (module re-initialises) ...
  new channel: 10 89, 1A 9B -> coding 0422426, part 420910273, SW 0030 (unchanged) -> result "ok"
```

No login or security access was needed [measured; F11 had predicted this from web reports]. Immediately afterwards groups 3/6/9/12 read `0.000.000.000` (stored IDs cleared = learning mode), while group 16 still received the new sensors [measured; F22]. Over the next drive the slots filled at +4, +4.5, +10 and +13 min [measured; F23].

**Procedure and results** (`coding.recode_same`) [code]:

| Step | What happens | Return / exit |
|---|---|---|
| 1 | Open channel, `10 89`, `1A 9B`; record the identity | |
| 2 | Coding ≠ `--expect` → "module reports coding X, expected Y; nothing sent" | KWPError → exit 1 |
| 3 | Print part/SW/text, current coding and the full request hex | |
| 4 | No `--send` → "Dry run: nothing was sent." | `dry-run`, exit 0 |
| 5 | `ATRV` < **12.0 V** → "need at least 12.0 V (engine running or charger). Nothing sent." | `aborted`, exit 1 |
| 6 | Prompt `Type 'RECODE 0422426' to write coding 0422426 back to module 0x29:`; mismatch → "Not confirmed" | `aborted`, exit 1 |
| 7 | Send. `7F` reply → "module refused the coding write: <NRC>. Coding unchanged.", action `result='rejected'` | `refused`, exit 1 |
| 7b | Unclear reply or channel dropped → "checking by reading the coding back" | continues |
| 8 | Sleep 4 s, new channel, `10 89`, `1A 9B` | |
| 9 | coding, part and SW equal and the reply was `7B 9A` → `ok`; equal but no `7B 9A` → `unverified`; anything differs → `mismatch` ("Do not drive-test") | exit 0 only for `ok` |
| 10 | Record the after-identity and `action(kind='coding_write', before, after, request_hex, response_hex or error, result, approved_by='owner (typed confirmation)')` | |

Dry-run and aborted runs leave identity rows but **no** action row; a refused write leaves an action row with `result='rejected'` [code]. Tests cover each branch (`tests/test_coding.py`: dry run sends nothing, wrong expected coding, unconfirmed, low voltage, multi-frame write in batched and plain mode, refusal not retried, channel closed after the write then verified by read-back).

What the tool will **not** do: write a different coding, long coding, adaptation, logins or security access, basic settings, output tests [code; plan constraints]. A refusal such as `securityAccessDenied` means stop and use VCDS, not guess a login [docs/tpms-recode-plan.md "Risks"].

### 3.4 Safety gates in one place

| Gate | Where | Applies to |
|---|---|---|
| Read-only allowlist (`10 89`, `1A`, `18`, `21`, `3E`) | `kwp._allowed` | every KWP read path |
| Typed word `RECODE <7 digits>` | `coding.recode_same` (stdin), page checks it again | coding write |
| Typed word `CLEAR <ID>` | `coding.clear_dtcs`, page | KWP clear |
| Typed `yes` or `-y` | `cli.cmd_clear` | OBD mode 04 (CLI only) |
| Dry run unless `--send`; the page enables "Write" only after a successful dry run | `cli`, `app.js` | coding write |
| `--expect` must equal the module's reported coding; the page sends the DB's last-read coding, never a typed one (`CODING = ^\d{7}$`) | `coding.read_plan`, `server.build_commands` | coding write |
| Request built only from the module's own `1A 9B`; short coding (`03`) only; 16-byte `3B 9A` shape checked before send | `coding.build_same_coding_request`, `coding.send` | coding write |
| ≥ 12.0 V (`ATRV`) right before the confirm prompt | `coding.MIN_VOLTAGE` | coding write (the clear has **no** voltage gate) |
| ≥ 6 V for any car command; ≥ 11 V for `init` | `cli._require_power`, `discover.MIN_VOLTS` | all car commands |
| Read-back of coding/part/SW after 4 s | `coding.recode_same` | coding write |
| One adapter user: the page refuses to run while `lsof` shows another process holding `/dev/cu.usbserial*`; one job at a time (HTTP 409) | `server.port_state`, `Jobs.start`, `app.js canRun` | everything from the page |
| Owner approval: writes only when the owner asks; recorded as `approved_by` plus a session `--note` | process + `action` table | all writes |

Why one adapter user matters: on 2026-12-13 another Claude session held the serial port during probing and the replies broke [measured; note 11:40]. Two sessions share one DB (insert-only) but never the adapter at the same time [project memory].

## 4. The web UI → CLI mapping (`audi_service/ui/server.py`)

`POST /api/run` takes `{"action", "id", "groups", "expect", "confirm", "label"}`. It accepts only `Content-Type: application/json`, which refuses cross-site form posts. Then `build_commands` returns argument lists and an optional stdin word; anything else is `ValueError` → HTTP 400 [code]:

| UI action | CLI commands run in order | stdin word |
|---|---|---|
| `check` | `info`; `vag-info <gateway>` if a gateway role is set | — |
| `scan` | `vag-scan` | — |
| `setup` | `init --json` | — |
| `refresh` on the TPMS id | `vag-dtc 29`; `vag-blocks 29 3 6 9 12 15 16` | — |
| `refresh` on an engine id with an oil group | `vag-info 01`; `vag-dtc 01`; `vag-blocks 01 4 9 11` | — |
| `refresh` on anything else | `vag-info <id>`; `vag-dtc <id>` | — |
| `ident` / `dtc` | `vag-info <id>` / `vag-dtc <id>` | — |
| `blocks` | `vag-blocks <id> <g…>` (1–8 groups, 1–255; others dropped; none → 400) | — |
| `recode-dry` | `vag-recode-same <id> --expect <7 digits>` | — |
| `recode` | `vag-recode-same <id> --expect <7 digits> --send` | `RECODE <coding>` |
| `clear` | `vag-clear <id>` | `CLEAR <ID>` |

The id must match `^[0-9A-Fa-f]{2}$`, which also blocks injection like `29; rm` [code; `test_build_commands_refuses_anything_else`]. For `recode` and `clear` the server first checks that `confirm` equals the word (400 "type … exactly to confirm"). Then it pipes the same word into the CLI's prompt, so the CLI check runs too.

`Jobs` [code]: one job at a time (409 "another action is still running"). Each command runs as `python -u -m audi_service.cli --db <db> --note "via status page: <label>" <args>`, with stdout and stderr merged into the job log (last 400 lines, polled via `GET /api/job`). The job stops at the first non-zero exit. The serial port is held only while a subprocess runs. Reads for the page (`/api/status`, `/api/modules`, `/api/module/<id>`, `/api/sessions`, `/api/findings`) open the DB **read-only** (`mode=ro`), and the VIN and adapter serial are masked in responses.

## 5. Recording in the history DB (`audi_service/store.py`)

Every CAR command (`info scan dtc clear live modules read-did uds-dtc vag-scan vag-info vag-dtc vag-blocks vag-recode-same vag-clear raw init`) opens a `session` unless `--no-record`. The `Recorder` then writes [code]:

| What | Table / key |
|---|---|
| Command line, tool version, start/end, `ok`/`error`/`interrupted` + error text | `session` |
| Adapter (serial **private**, device, chip) | `adapter`, `session.adapter_id` |
| Every adapter command and reply line (committed per line) | `io_log` (**private**, never exported) |
| Voltage at start and end | `session.voltage_start/_end` + reading `adapter:voltage` |
| Module by locator `tp20:29`, `can:7E0`, `uds:710` (with `can_tx`) | `module` |
| Identity snapshot incl. coding, coding type, `wsc_field` (**private**), raw hex | `module_ident` (latest per module: `v_module_ident_latest`) |
| Every fault-code read, **including empty ones** | `dtc_read` (count, source obd/kwp/uds) + `dtc` rows |
| Measuring fields | `reading` `kwp:block:GGG:F` |
| STN batching on/off for the run | reading `adapter:stn_batching` |
| Writes | `action` |
| `--note "…"` observations, `note` / `finding` commands | `note`, `finding` |

The DB uses WAL with a 10 s busy timeout, so two processes can write it at once (`test_two_writers_share_one_file`). The schema version is in `PRAGMA user_version` (1). `db export` produces an anonymised JSON: VIN pattern only, no serial, no workshop fields, no raw identity, no io_log, only `shareable` notes and findings; action rows without request/response hex [code; docs/database.md].

### 5.1 The two real write records (2026-12-13)

```sql
SELECT a.ts, m.locator, a.kind, a.description, a.before, a.after, a.result, a.approved_by
FROM action a LEFT JOIN module m ON m.id = a.module_id;
```

| ts (UTC) | module | kind | description | before | after | request | response | result |
|---|---|---|---|---|---|---|---|---|
| 12:59:46 | tp20:29 | coding_write | re-send own coding (3B 9A) | 0422426 | 0422426 | `3B9A` + 6-byte workshop field + `303033300306721A` | `7B9A` | ok |
| 13:23:06 | tp20:29 | clear_dtc | KWP2000 14 FF 00 | `01521 status 0xA4, 02214 status 0x20` | — | `14FF00` | `54FF00` | ok |

Both `approved_by = 'owner (typed confirmation)'`. Session notes: "Pre-write dry run; engine idling, car stationary" (61), "Owner asked to fix TPMS: re-send J502 own coding" (62), "Owner asked to clear J502 fault codes after successful learning drive" (65). Voltage at the write was 14.0 V [measured].

### 5.2 Useful queries

```bash
DB=data/audi_service.sqlite
sqlite3 -readonly $DB "SELECT ts, locator, count, code, status FROM v_dtc_history WHERE locator='tp20:29' ORDER BY ts"
sqlite3 -readonly $DB "SELECT ts, key, value_text FROM v_readings WHERE locator='tp20:01' AND key LIKE 'kwp:block:009:%' ORDER BY ts"
sqlite3 -readonly $DB "SELECT id, started_at, command, result, error FROM session ORDER BY id DESC LIMIT 20"
sqlite3 -readonly $DB "SELECT ts, direction, text FROM io_log WHERE session_id = 62"   # raw frames of the write (private)
```

`io_log` is the place to debug a protocol problem after the fact: the length-word bit (chapter 03 §4.3) and the exact write frames above were both found there.

## 6. What failed, and why (reading and writing)

| Symptom | Cause | Status |
|---|---|---|
| `vag-dtc 01` → `negative response to 18: subFunctionNotSupported` | MED9.1 does not support status group 02 | fixed with the `18 00 FF 00` fallback [measured] |
| Identity of 03/05/07/14/20/21/2A/5A missing | bit 15 set in the TP 2.0 length word, and/or frames lost in plain-ELM listen gaps | open; see 03 §4.3 [measured + hypothesis] |
| `vag-blocks 29 1 2 3 4 5 6 7 8` stopped at group 8 with `ECU closed the channel` | long multi-group session; re-reading group 8 alone worked | worked around with one group per call (sessions 47–59) [measured] |
| UI shows `.000.000.000` / `448 …` / trailing `% % %` for J502 text groups | `group_text` offset and length handling | open bug [code, reproduced offline] |
| Bogus numbers on text groups | text bytes matching formula ids 0x36/0x41/… | open; ignore `value_num` for 5F groups [code] |
| First coding-write design assumed batching (`STCMM1`/`STBC1`) | broke CAN on this car | batching is opt-in; the plain-ELM path (ATR0 for unacked frames) did the real write [measured] |
| Owner had driven > 10 min above 40 km/h and the warning stayed | J502 holds two wheel sets; a third set is not learned without the recode | fixed by same-coding write + drive [measured F21–F23; web F2] |
