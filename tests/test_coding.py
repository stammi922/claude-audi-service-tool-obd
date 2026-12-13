import pytest

from audi_service import coding, kwp, tp20
from test_tp20 import FakeTP20Car

# 1A 9B body read from the R8's tire pressure module (TP 2.0 id 0x29) on 2026-12-13.
R8_J502 = bytes.fromhex(
    "343230393130323733202020303033300306721A00000000000052656966656E647275636B203320202048303520")
EXPECTED_REQ = bytes.fromhex("3B9A000000000000303033300306721A")


def car(**kw):
    return FakeTP20Car(present=(0x29,), ident=R8_J502, **kw)


def test_request_is_built_only_from_the_modules_identity():
    assert kwp.parse_ident(R8_J502)["coding"] == 422426
    assert coding.build_same_coding_request(R8_J502) == EXPECTED_REQ


def test_unknown_identity_layout_is_refused():
    with pytest.raises(kwp.KWPError):
        coding.build_same_coding_request(b"1K0907530L 0180 E J533__Gateway H15  ")


def test_dry_run_sends_nothing():
    c = car()
    assert coding.recode_same(c, 0x29, 422426, out=lambda *_: None) == "dry-run"
    assert not c.writes


def test_wrong_expected_coding_sends_nothing():
    c = car()
    with pytest.raises(kwp.KWPError, match="expected 0462426"):
        coding.recode_same(c, 0x29, 462426, do_send=True, confirm=lambda _: "RECODE 0462426",
                           out=lambda *_: None)
    assert not c.writes


def test_unconfirmed_sends_nothing():
    c = car()
    r = coding.recode_same(c, 0x29, 422426, do_send=True, confirm=lambda _: "yes", out=lambda *_: None)
    assert r == "aborted" and not c.writes


def test_low_voltage_sends_nothing():
    c = car()
    c.voltage = lambda: 11.6
    r = coding.recode_same(c, 0x29, 422426, do_send=True, confirm=lambda _: "RECODE 0422426",
                           out=lambda *_: None)
    assert r == "aborted" and not c.writes


@pytest.mark.parametrize("batch", [False, True], ids=["plain-elm", "stn-batched"])
def test_confirmed_write_goes_out_multiframe_and_verifies(batch):
    c = car(batch=batch)
    c.tp20_batch = batch
    r = coding.recode_same(c, 0x29, 422426, do_send=True, confirm=lambda _: "RECODE 0422426",
                           out=lambda *_: None, settle=0)
    assert r == "ok"
    assert c.writes == [EXPECTED_REQ]
    assert c.ident == R8_J502  # same coding, nothing else changed
    frames = [d for sh, d in c.sent if sh == 0x740 and d[0] >> 4 in (0x1, 0x2)
              and d[1:3] == b"\x00\x10"]
    assert frames, "first frame carries the 16-byte length"
    if not batch:  # responses off while the leading frames go out, restored afterwards
        i = c.cmds.index("ATR0")
        assert "ATR1" in c.cmds[i:]


def test_module_refusal_is_reported_and_not_retried():
    c = car(write_reply=b"\x7F\x3B\x33")
    r = coding.recode_same(c, 0x29, 422426, do_send=True, confirm=lambda _: "RECODE 0422426",
                           out=lambda *_: None, settle=0)
    assert r == "refused" and len(c.writes) == 1


def test_channel_closed_after_write_is_verified_by_readback():
    c = car(close_after_write=True)
    r = coding.recode_same(c, 0x29, 422426, do_send=True, confirm=lambda _: "RECODE 0422426",
                           out=lambda *_: None, settle=0)
    assert r == "ok" and len(c.writes) == 1


def test_generic_kwp_call_still_refuses_writes():
    c = car()
    with tp20.Channel(c, 0x29) as ch:
        with pytest.raises(kwp.KWPError, match="read-only"):
            kwp.call(ch, EXPECTED_REQ)
    assert not c.writes


def test_cli_dry_run_records_ident_and_sends_nothing(tmp_path, monkeypatch, capsys):
    from audi_service import cli, store

    c = car()
    c.info, c.ser = {"serial": "TEST"}, object()
    c.close = lambda: setattr(c, "ser", None)
    monkeypatch.setattr(cli, "Adapter", lambda *a, **k: type("A", (), {"open": lambda self: c})())
    monkeypatch.setattr(tp20, "configure", lambda a, batch=False: False)
    db = str(tmp_path / "h.sqlite")
    assert cli.main(["--db", db, "vag-recode-same", "29", "--expect", "0422426"]) == 0
    out = capsys.readouterr().out
    assert "3B 9A 00 00 00 00 00 00 30 30 33 30 03 06 72 1A" in out and "Dry run" in out
    assert not c.writes
    s = store.Store(db)
    assert s.q("SELECT coding FROM v_module_ident_latest WHERE locator='tp20:29'")[0][0] == 422426
    assert not s.q("SELECT * FROM action")


def test_clear_dtcs_needs_confirmation():
    c = car()
    assert coding.clear_dtcs(c, 0x29, confirm=lambda _: "yes", out=lambda *_: None) == "aborted"
    assert not any(d[3:6] == b"\x14\xFF\x00" for sh, d in c.sent)


def test_clear_dtcs_sends_14_ff_00_and_rereads():
    c = car()
    assert coding.clear_dtcs(c, 0x29, confirm=lambda _: "CLEAR 29", out=lambda *_: None) == "ok"
    assert any(d[3:6] == b"\x14\xFF\x00" for sh, d in c.sent)
