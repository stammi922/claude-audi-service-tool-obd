import json

from audi_service import cli, kwp, store
from audi_service.backfill import SERIAL, VIN, backfill


def test_recorder_session_readings_and_dtcs():
    s = store.Store(":memory:")
    rec = store.Recorder(s, command="audi-service test")
    rec.set_vehicle(VIN, make="Audi")
    mid = rec.module("tp20:1F", protocol="tp20-kwp", name="Gateway")
    rec.voltage(12.4)
    rec.reading("kwp-block", "kwp:block:001:1", None, 2.4, "2.4 bar", "bar", module_id=mid)
    rec.dtcs("kwp", [], module_id=mid)                       # an empty read is still recorded
    rec.dtcs("kwp", [{"code": "01331", "status": 0x23}], module_id=mid)
    rec.io("tx", "ATZ")
    rec.finish()
    assert s.q("SELECT count(*) AS n FROM dtc_read")[0]["n"] == 2
    assert [r["code"] for r in s.q("SELECT code FROM v_dtc_history WHERE code IS NOT NULL")] == ["01331"]
    sess = s.q("SELECT * FROM session")[0]
    assert sess["voltage_start"] == 12.4 and sess["result"] == "ok" and sess["vehicle_id"] is not None
    assert s.q("SELECT value_num FROM v_readings WHERE key = 'kwp:block:001:1'")[0][0] == 2.4


def test_disabled_recorder_is_noop():
    rec = store.Recorder(None)
    rec.reading("obd", "x", value_num=1)
    rec.dtcs("obd", [{"code": "P0001"}])
    rec.finish()
    assert rec.session_id is None


def test_export_is_anonymised():
    s = store.Store(":memory:")
    backfill(s)
    rec = store.Recorder(s)
    mid = rec.module("tp20:65", protocol="tp20-kwp")
    rec.ident(mid, raw="AA", part_number="420910273B", coding=462426, wsc_field="78903 2B2B26E")
    data = json.dumps(s.export_shareable(include_readings=True))
    assert VIN not in data
    assert SERIAL not in data                  # adapter serial
    assert "78903 2B2B26E" not in data          # workshop-code field
    assert "Another Claude session" not in data  # private note
    assert "Huf" in data                        # shareable finding
    v = s.export_shareable()["vehicles"][0]
    assert v["vin_pattern"] == VIN[:8] + VIN[9:11] + "******"
    assert "readings" not in v


def test_backfill_is_idempotent():
    s = store.Store(":memory:")
    first = backfill(s)
    assert "Backfilled" in first
    assert "already" in backfill(s)
    assert s.q("SELECT count(*) AS n FROM session WHERE source='backfill'")[0]["n"] == 4


def test_parse_ident_layout():
    body = (b"420910273B  " + b"0010" + b"\x03" + (462426).to_bytes(3, "big")
            + bytes.fromhex("789032B2B26E") + b"RDK         H05")
    p = kwp.parse_ident(body)
    assert p["part_number"] == "420910273B" and p["sw_version"] == "0010"
    assert p["coding"] == 462426 and p["wsc_field"] == "789032B2B26E"
    assert p["component"] == "RDK H05"
    assert "coding" not in kwp.parse_ident(b"no standard layout here")


def test_cli_note_finding_db(tmp_path, capsys):
    db = str(tmp_path / "h.sqlite")
    assert cli.main(["--db", db, "note", "warning still on", "--kind", "warning", "--share"]) == 0
    assert cli.main(["--db", db, "finding", "add", "--title", "T", "--status", "open", "--share"]) == 0
    assert cli.main(["--db", db, "finding", "list"]) == 0
    assert cli.main(["--db", db, "db", "export", "--out", str(tmp_path / "x.json")]) == 0
    capsys.readouterr()
    s = store.Store(db)
    assert s.q("SELECT count(*) AS n FROM session")[0]["n"] == 0   # knowledge commands open no session
    assert s.q("SELECT text FROM note")[0]["text"] == "warning still on"


def test_cli_car_command_without_adapter_records_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("audi_service.adapter.find_port", lambda: None)
    db = str(tmp_path / "h.sqlite")
    assert cli.main(["--db", db, "--note", "test run", "info"]) == 1
    s = store.Store(db)
    sess = s.q("SELECT * FROM session")[0]
    assert sess["result"] == "error" and "No USB serial adapter" in sess["error"]
    assert s.q("SELECT text FROM note")[0]["text"] == "test run"


def test_two_writers_share_one_file(tmp_path):
    db = tmp_path / "h.sqlite"
    a, b = store.Store(db), store.Store(db)
    assert a.q("PRAGMA journal_mode")[0][0] == "wal"
    ra, rb = store.Recorder(a, command="A"), store.Recorder(b, command="B")
    for i in range(20):                      # interleaved writes, incl. traffic log
        ra.io("tx", f"A{i}")
        rb.reading("kwp-block", "kwp:block:009:1", value_num=i)
        rb.io("tx", f"B{i}")
        ra.reading("obd", "obd:01.05", value_num=i)
    ra.finish(); rb.finish()
    assert a.q("SELECT count(*) FROM io_log")[0][0] == 40
    assert b.q("SELECT count(*) FROM reading")[0][0] == 40
    a.close(); b.close()


def test_export_redacts_identifiers_inside_shareable_text():
    s = store.Store(":memory:")
    backfill(s)
    rec = store.Recorder(s)
    mid = rec.module("tp20:29", protocol="tp20-kwp")
    rec.ident(mid, raw="AA", part_number="420910273", coding=422426, wsc_field="000102030405")
    s.finding("leaky", body=f"sent 3B 9A 00 01 02 03 04 05 ...; sensor 1.234.567.890; VIN {VIN}; adapter {SERIAL}",
              status="confirmed", shareable=True)
    data = json.dumps(s.export_shareable(include_readings=True))
    for secret in ("00 01 02 03 04 05", "1.234.567.890", VIN, SERIAL):
        assert secret not in data
    assert "[redacted]" in data
