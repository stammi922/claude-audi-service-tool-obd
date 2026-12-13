# TP2.0 Protocol-B and Oil Level Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Read the 2008 Audi R8 4.2's engine oil level and oil temperature through the OBDLink EX with `audi-service`, via VW TP2.0 + KWP2000 measuring blocks.

**Architecture:** Task 1 is a car-side go/no-go test using the existing `raw` command (no code). If the gateway answers in protocol B, switch `tp20.configure()` to protocol B, add a frame trace, find the modules and sweep their measuring groups, identify the oil fields from their behaviour, then add a read-only `oil` command. If it stays silent, stop and switch to the sniffer branch (Task 7).

**Tech Stack:** Python ≥3.10, pyserial, pytest; OBDLink EX (STN2232 v5.12.4, ELM327 v1.4b emulation) on `/dev/cu.usbserial-000000000000`.

**Spec:** `reports/VAG diagnostics on OBDLink EX.md` (research report; section "A gated plan, from a 15-minute retest to a sniffer only if needed").

## Global Constraints

- Work only in worktree `~/GitProjects/claude-audi-service-tool-obd-tp20-protocol-b`, branch `tp20-protocol-b`. Run Python from its `.venv`. Another session works in the main folder; do not edit it.
- Only one process may open the serial port. Before any car step: `pgrep -fl audi-service` must be empty, and the other session must not be on the adapter.
- Read-only: the only KWP requests allowed are those in `kwp._allowed()` (`10 89`, `1A 9B`, `18 02 FF 00`, `21 xx`, `3E`). No security access, coding, adaptation, basic settings, output tests, or clearing.
- One TP2.0 channel at a time; always close with `A8`. After an aborted attempt wait 5 s before the next setup.
- Car stationary, parking brake on. Engine-running tests only with the car outdoors or ventilated.
- Every car session's output goes to `logs/<date>-<task>.txt` in the worktree (the VIN appears in them; the repo stays local).
- Values from unknown formula IDs are always shown raw (`raw ff aa bb`), never dropped or guessed.
- History database: the only DB is the other session's `~/GitProjects/claude-audi-service-tool-obd/data/audi_service.sqlite` (schema v1, see `docs/database.md` after merging `main`). Pass it with `AUDI_SERVICE_DB=<that path>`; never copy it, never create a second DB.
- DB writes are insert-only, through `store.Store` / `store.Recorder` from `main` (no copied or edited `store.py` on this branch). Never run `db backfill`, migrations, `DELETE`, `UPDATE` of rows we didn't create, or `VACUUM`. `Store` refuses a newer schema; on that error stop and merge `main` again.
- Before the first write of each day: `sqlite3 <db> ".backup data/backups/audi_service-<date>-<time>.sqlite"` into this worktree (`data/` is gitignored), then `PRAGMA integrity_check` must print `ok` before and after the session.
- Key conventions (match the other session's): modules `tp20:<logical id hex>` with the VAG address and name; readings `kwp:block:<group 3 digits>:<field 1-4>` with `source='kwp-block'`, numeric value + unit when the formula is known, always the raw `ff aa bb` in `raw`; TP2.0 handshake results as `tp20:setup_reply` (value_text = reply hex) per logical id; car conditions (ignition/engine state, warm/cold) as the session's `--note`.

## Review Focus

- Adapter left in protocol B / monitor mode by a crashed run → the next `audi-service` call must still open (Adapter.open's `ATZ` resets); test in Task 2.
- Module absent or channel refused (`D6`–`D8`) → clear error per module, sweep continues; covered by existing `test_absent_module_raises`, extended in Task 2.
- Group not supported (`7F 21 31`) → that group prints the NRC and the sweep moves on; test in Task 4.
- Measuring field with an unknown formula ID → printed raw with all three bytes; test in Task 5.
- Oil level shown before the engine is warm / with engine off → `oil` prints the value with a "warm idle only" caveat instead of a verdict; test in Task 6.

---

### Task 0: Sync with `main` and wire up recording

- [ ] **Step 1:** After the other session confirms its DB work is committed on `main`: `git merge main` in this worktree; resolve conflicts in favour of `main` for `store.py`, `backfill.py`, `adapter.py` traffic hooks and `cli.py` recording; keep this branch's plan/log files. Expected: `.venv/bin/python -m pytest -q` passes (their 35 tests + ours).
- [ ] **Step 2:** Backup + integrity check per Global Constraints.
- [ ] **Step 3:** Smoke test without the car: `AUDI_SERVICE_DB=<db> .venv/bin/audi-service note "tp20-protocol-b worktree connected" --kind observation`, then `db sessions` / `sqlite3 -readonly <db> "SELECT count(*) FROM note"` shows exactly one more note and unchanged counts elsewhere.
- [ ] **Step 4:** Commit the merge.

If Task 1 runs before this task (car is ready first), its raw log in `logs/` is imported afterwards as one session with `source='import'`, `tp20:setup_reply` readings per logical id, and the car state as a note.

### Task 1: Car-side protocol-B retest (go/no-go, no code)

**Car state:** A = ignition ON, engine OFF. B = engine idling. Run A first.

**Files:**
- Create: `logs/2026-12-13-task1-retest.txt` (captured output)

- [ ] **Step 1: Preflight**

Run: `mkdir -p logs; ls /dev/cu.usbserial*; pgrep -fl audi-service; .venv/bin/audi-service info`
Expected: one usbserial port, no process listed, `Voltage` ≥ 12.0 V (A) or ≥ 13.5 V (B).

- [ ] **Step 2: Channel setup to engine (dest 01), protocol B, frame lengths shown**

```bash
.venv/bin/audi-service raw STFAC ATPBC001 ATSPB ATH1 ATD1 ATCAF0 ATV1 ATR1 ATST32 \
  ATSH200 ATCRA201 01C00010000301 \
  ATSH740 ATCRA300 A00F8AFF4AFF 1000021089 B1 A8 -t 3 | tee -a logs/2026-12-13-task1-retest.txt
```

Expected for GO: reply to `01C0…` is a line starting `201 7 00 D0` (ATD1 puts the DLC after the id). Note bytes 4–5 of the D0 reply: tester TX id = `byte4 | byte5<<8` (expected `40 07` → 0x740) and ECU id bytes 2–3 (expected `00 03` → 0x300). If they differ, re-run the second line with those ids. `A0…` should get `300 6 A1 …`; `1000021089` should get `300 1 B1` and a frame containing `50 89`.

- [ ] **Step 3: If Step 2 got D0 but `A0` got NO DATA, retry with STPX for the param frame**

Replace `ATSH740 A00F8AFF4AFF` with `"STPX h:740, d:A00F8AFF4AFF"`; everything else unchanged.

- [ ] **Step 4: Repeat Step 2 for dest 1F (gateway) and 17 (cluster)**

Same command with `01C0…`/`ATCRA201` replaced by `1FC0…`/`ATCRA21F` and `17C0…`/`ATCRA217`.

- [ ] **Step 5: Repeat Steps 2–4 in car state B (engine idling)**

- [ ] **Step 6: Decide**

GO (any dest returned `D0`) → Task 2. NO-GO (no `D0` anywhere, both states, `ATD1` shows DLC 7 went out) → Task 7. Record the decision, which dest answered, and the tx/rx ids at the top of the log file.

- [ ] **Step 7: Commit the log**

```bash
git add logs/2026-12-13-task1-retest.txt && git commit -m "test(car): TP2.0 protocol-B retest log"
```

---

### Task 2: Protocol-B mode in `tp20.configure()` + frame trace

**Files:**
- Modify: `audi_service/tp20.py` (`CONFIG`, `configure`)
- Modify: `audi_service/adapter.py` (`Adapter.__init__`, `Adapter.cmd`)
- Modify: `audi_service/cli.py` (`main`: global `--trace`)
- Test: `tests/test_tp20.py`

**Interfaces:**
- Produces: `tp20.CONFIG_B: tuple[str, ...]`, `tp20.CONFIG_6` (= old `CONFIG`), `tp20.configure(a: Adapter, mode: str = "B") -> None`; `Adapter(port, baud, timeout=3.0, trace: str | None = None)` appends `"<iso-time> > <cmd>"` and `"<iso-time> < <line>"` to the trace file for every command; CLI `--trace FILE`.
- `CONFIG_B` = `("STFAC", "ATPBC001", "ATSPB", "ATH1", "ATS0", "ATCAF0", "ATCFC0", "ATV1", "ATAT0", "ATR1", "ATST32")`. If Task 1 needed STPX for `A0`, also change `Channel._send` to send `STPX h:<id>, d:<hex>` instead of `ATSH`+hex, and say so in the commit message.

- [ ] **Step 1: Write failing tests**

```python
def test_configure_default_is_protocol_b():
    a = FakeTP20Car(); a.log = []
    orig = a.cmd
    a.cmd = lambda c, timeout=None: (a.log.append(c), orig(c, timeout))[1]
    tp20.configure(a)
    assert "ATSPB" in a.log and "ATPBC001" in a.log and "ATSP6" not in a.log

def test_trace_file_records_commands(tmp_path):
    t = tmp_path / "t.trace"
    a = Adapter(port="/dev/null", trace=str(t))
    a.ser = FakeSerial(reply=b"ELM327 v1.4b\r\r>")  # write() records, read() returns reply once, then b""
    a.cmd("ATI")
    txt = t.read_text()
    assert "> ATI" in txt and "< ELM327 v1.4b" in txt
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_tp20.py -q` — Expected: the 2 new tests FAIL.
- [ ] **Step 3: Implement** `CONFIG_B`, `configure(a, mode="B")`, `Adapter(trace=…)`, `--trace`.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q` — Expected: all pass.
- [ ] **Step 5: Car check (if car available):** `.venv/bin/audi-service --trace logs/2026-12-13-task2.trace vag-info 01` prints an identity string (part number like `420 910 560`).
- [ ] **Step 6: Commit** `feat(tp20): protocol-B raw CAN mode and --trace`

---

### Task 3: Module discovery

**Files:**
- Create: `logs/2026-12-13-task3-vag-scan.txt`
- Modify: `audi_service/cli.py` (`cmd_vag_scan`: print the D0 reply's ids)

**Interfaces:**
- Consumes: `tp20.configure(a, "B")`, `tp20.Channel`.

- [ ] **Step 1: Car:** `.venv/bin/audi-service --trace logs/2026-12-13-task3.trace vag-scan | tee logs/2026-12-13-task3-vag-scan.txt` (ignition on). Expected: engine(s), cluster, gateway with identities; compare against the 2008 R8 autoscan in the report (engines `420 910 560 L`, cluster `420 920 930 C`, gateway `1K0 907 530 P`).
- [ ] **Step 2:** Record in the log header the logical id of engine 1, engine 2 and the cluster.
- [ ] **Step 3: Commit** `test(car): TP2.0 module scan`

---

### Task 4: Measuring-group sweep to JSON

**Files:**
- Modify: `audi_service/kwp.py` (`read_group_raw`)
- Modify: `audi_service/cli.py` (new `vag-sweep`)
- Test: `tests/test_tp20.py`

**Interfaces:**
- Produces: `kwp.read_group_raw(ch: Channel, group: int) -> list[tuple[int, int, int]]` (formula, a, b triplets); `read_group` reuses it. CLI `vag-sweep ID [--groups LO HI] [--out FILE]` writes `{"id": "01", "time": iso, "groups": {"9": [[f,a,b], …] | "NRC requestOutOfRange"}}`, default groups 1–255, keepalive between groups.

- [ ] **Step 1: Failing tests** `test_read_group_raw_returns_triplets` (fake reply `61 01 07 64 0A 05 0A 7D` → `[(7,0x64,0x0A),(5,0x0A,0x7D)]`) and `test_sweep_records_nrc_and_continues` (fake answers `7F 21 31` for group 2 → JSON has `"2": "NRC requestOutOfRange"` and group 1 data).
- [ ] **Step 2:** Run tests — FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `pytest -q` — all pass.
- [ ] **Step 5: Car, engine cold idle:** `vag-sweep <engine1> --out logs/sweep-engine1-cold.json`, same for engine 2 and the cluster. Then again after ≥15 min driving/idle (warm): `…-warm.json`.
- [ ] **Step 6: Commit** `feat(kwp): measuring-group sweep` + the JSON logs.

---

### Task 5: Formula table for oil-relevant IDs

**Files:**
- Modify: `audi_service/kwp.py` (`FORMULAS`)
- Test: `tests/test_tp20.py`

**Interfaces:**
- Produces: `FORMULAS` entries 0x05 (existing), 0x0D `mm (b-127)*0.001*a`, 0x13 `l 0.01*a*b`, 0x36 `count a*256+b`, 0x41 `mm 0.01*a*(b-127)`. Source: mnaberez gist in the report; mark each with `# unverified on R8` until Task 6 confirms it.

- [ ] **Step 1: Failing tests** `test_formula_13_mm` (`0D 0A 9B` → `(0x9B-127)*0.001*10 = 0.28 mm`), `test_formula_54_count` (`36 09 EC` → `2540`), `test_unknown_formula_raw` (`FE 01 02` → `"raw FE 01 02"`).
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(kwp): oil-relevant measuring formulas`

---

### Task 6: Identify oil fields and add `oil` command

**Files:**
- Create: `audi_service/oil.py`
- Modify: `audi_service/cli.py` (new `oil`)
- Test: `tests/test_oil.py`

**Interfaces:**
- Consumes: `kwp.read_group_raw`, `FORMULAS`.
- Produces: `oil.OIL_FIELDS: dict[str, tuple[int, int, int]]` mapping `"level"`, `"temp"` → `(logical_id, group, field_index)`, filled from Task 4 evidence; `oil.read_oil(a: Adapter) -> dict[str, str]`; CLI `oil` prints level and temperature plus "Valid only at warm idle on level ground (~2 min idle)".

- [ ] **Step 1: Analysis (desk):** diff cold vs warm sweeps. Oil temp = formula 05 field rising with coolant. Oil level = mm/ml field that is stable at idle; start with engine group 009 and cluster group 007 (RS4 leads). Write the chosen mapping and the evidence into `docs/oil-fields.md`.
- [ ] **Step 2: Ground truth (car):** compare `level` against the car's own oil-level display (MMI/DIS "Oil level") at warm idle; note both in `docs/oil-fields.md`. If they disagree beyond one display segment, do not ship `oil`; go back to Step 1.
- [ ] **Step 3: Failing tests** `test_read_oil_formats_level_and_temp` (fake car returning the recorded warm triplets → expected strings) and `test_read_oil_warns_when_cold` (temp < 60 °C → output contains "not warm").
- [ ] **Step 4–5:** implement → `pytest -q` passes.
- [ ] **Step 6: Car:** `.venv/bin/audi-service oil` matches the dashboard.
- [ ] **Step 7: Commit** `feat: read-only oil level and temperature command`

---

### Task 7 (only on NO-GO in Task 1): Sniff a working tester

- [ ] **Step 1:** Get a OBD Y-splitter + CANable (or second STN adapter) and a working tester (VCDS HEX-V2, OBDeleven, or Car Scanner + ELM).
- [ ] **Step 2:** Listen-only capture at 500 kbit/s (`candump -L can0 > logs/tester.log` or STN `STMA`) while the tester opens engine measuring blocks 009.
- [ ] **Step 3:** Diff its 0x200/0x2xx/0x7xx frames (ids, DLC, bytes, timing) against our trace. Same bytes accepted from tester but not from EX → adapter limit: add a python-can backend for the CANable. Different bytes → adopt them in `CONFIG_B`/`Channel.open` and resume at Task 2.
