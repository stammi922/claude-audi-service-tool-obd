import pytest

from audi_service import kwp, tp20
from audi_service.adapter import Adapter


def h(cid, data: bytes) -> str:
    return f"{cid:03X}" + data.hex().upper()


class FakeTP20Car(Adapter):
    """One TP 2.0 module at logical id 0x1F: tester tx 0x740, ECU -> tester on 0x300.
    Answers 10 89, 1A 9B (multi-frame), 18 02 FF 00 (two DTCs), 21 01 (one block);
    the first 18.. reply is preceded by 7F 18 78 (response pending)."""

    def __init__(self, present=(0x1F,), batch=False, ident=b"4F0907273B  RDK         H05 0010",
                 write_reply=None, close_after_write=False, extra_records=()):
        self.present = present
        self.extra_records = extra_records  # more 1A 9B records, sent after the first with bit 15 set
        self.batch = batch
        self.sh = 0
        self.sent = []
        self.ecu_seq = 0
        self.pending_once = True
        self.queue: list[str] = []
        self.ident = ident
        self.write_reply = write_reply          # e.g. b"\x7F\x3B\x33" to refuse
        self.close_after_write = close_after_write
        self.writes: list[bytes] = []
        self.responses_off = False
        self.rx = bytearray()
        self.cmds: list[str] = []

    def voltage(self):
        return 13.9

    def _reply(self, payload: bytes, more: bool = False) -> list[str]:
        body = (len(payload) | (0x8000 if more else 0)).to_bytes(2, "big") + payload
        chunks = [body[i:i + 7] for i in range(0, len(body), 7)]
        out = []
        for i, c in enumerate(chunks):
            op = 0x10 if i == len(chunks) - 1 else 0x20
            out.append(h(0x300, bytes([op | self.ecu_seq]) + c))
            self.ecu_seq = (self.ecu_seq + 1) & 0xF
        return out

    def monitor(self, command, stop=None, timeout=1.0):
        """STN batched '<frame>|STM' or plain 'STM' listen."""
        if command == "STM":
            q, self.queue = self.queue, []
            return q
        assert command.endswith("|STM")
        return [l for l in self.cmd(command[:-4]) if l != "NO DATA"]

    def cmd(self, c, timeout=None):
        self.cmds.append(c)
        if c in ("ATR0", "ATR1"):
            self.responses_off = c == "ATR0"
            return ["OK"]
        if c == "STBC1":
            return ["OK"] if self.batch else ["?"]
        if c.startswith("ATSH"):
            self.sh = int(c[4:], 16)
            return ["OK"]
        if c.startswith("AT") or c.startswith("ST"):
            return ["OK"]
        data = bytes.fromhex(c)
        self.sent.append((self.sh, data))
        if self.sh == 0x200:
            if data[0] in self.present and len(data) == 7:
                return [h(0x200 + data[0], bytes([0x00, 0xD0, 0x00, 0x03, 0x40, 0x07, 0x01]))]
            return ["NO DATA"]
        if self.sh != 0x740:
            return ["NO DATA"]
        if data[0] == 0xA0:
            assert data == bytes([0xA0, 0x0F, 0x8A, 0xFF, 0x32, 0xFF])
            return [h(0x300, bytes([0xA1, 0x0F, 0x8A, 0xFF, 0x4A, 0xFF]))]
        if data[0] == 0xA3:
            q, self.queue = self.queue, []
            return [h(0x300, bytes([0xA1, 0x0F, 0x8A, 0xFF, 0x4A, 0xFF]))] + q
        if data[0] == 0xA8 or data[0] >> 4 == 0xB:
            return ["NO DATA"]
        op, seq = data[0] >> 4, data[0] & 0xF
        self.rx += data[1:]
        if op in (0x0, 0x2):  # more frames follow
            return [] if self.responses_off else ["NO DATA"]
        body, self.rx = bytes(self.rx), bytearray()
        ack = h(0x300, bytes([0xB0 | ((seq + 1) & 0xF)]))
        req = body[2:2 + int.from_bytes(body[:2], "big")]
        assert len(req) == int.from_bytes(body[:2], "big"), "message length mismatch"
        if req == b"\x10\x89":
            return [ack] + self._reply(b"\x50\x89")
        if req == b"\x1A\x9B":
            out = [ack] + self._reply(b"\x5A\x9B" + self.ident, more=bool(self.extra_records))
            for i, rec in enumerate(self.extra_records):
                out += self._reply(b"\x5A\x9B" + rec, more=i < len(self.extra_records) - 1)
            return out
        if req[:2] == b"\x3B\x9A":
            self.writes.append(req)
            if self.write_reply:
                return [ack] + self._reply(self.write_reply)
            rec = req[2:]  # WSC(6) SW(4) 03 coding(3)
            i = bytearray(self.ident)
            i[20:26], i[12:16], i[16], i[17:20] = rec[0:6], rec[6:10], rec[10], rec[11:14]
            self.ident = bytes(i)
            out = [ack] + self._reply(b"\x7B\x9A")
            if self.close_after_write:
                out.append(h(0x300, b"\xA8"))
            return out
        if req == b"\x14\xFF\x00":
            self.cleared = True
            return [ack] + self._reply(b"\x54\xFF\x00")
        if req == b"\x18\x02\xFF\x00" and getattr(self, "cleared", False):
            return [ack] + self._reply(b"\x58\x00")
        if req == b"\x18\x02\xFF\x00":
            if self.pending_once:
                self.pending_once = False
                self.queue = self._reply(b"\x58\x02\x05\x33\x23\x05\x34\x23")
                return [ack] + self._reply(b"\x7F\x18\x78")
        if req == b"\x21\x01":
            return [ack] + self._reply(b"\x61\x01\x07\x64\x0A\x05\x0A\x7D")
        return [ack] + self._reply(b"\x7F" + req[:1] + b"\x11")


@pytest.fixture(params=[False, True], ids=["plain-elm", "stn-batched"])
def car(request):
    return FakeTP20Car(batch=request.param)


def test_batching_detected(car):
    assert tp20.configure(car, batch=car.batch) is car.batch


def test_default_config_has_no_stcmm_or_batching():
    """On the R8 in protocol B, STCMM1 caused CAN ERROR and 'frame|STM' got no D0 (2026-12-13)."""
    sent = []

    class A:
        def cmd(self, c, timeout=None):
            sent.append(c)
            return ["OK"]

    assert tp20.configure(A()) is False
    assert "STCMM1" not in sent and "STBC1" not in sent
    # ATAT0 + ATST32 = fixed 200 ms wait per frame: the ECU's ACK timeout (~100 ms) expired,
    # it repeated 50 89 and closed the channel (car test 2026-12-13). Adaptive timing is needed.
    assert "ATAT0" not in sent and "ATAT1" in sent


def test_setup_uses_short_receive_timeout():
    """With ATST32 the gateway repeats D0 ~11 times and A0 arrives too late; ATST05 got D0 once
    and A1 back (car test 2026-12-13)."""
    car = FakeTP20Car(present=(0x01,))
    log = []
    orig = car.cmd
    car.cmd = lambda c, timeout=None: (log.append(c), orig(c, timeout))[1]
    tp20.Channel(car, 0x01).open()
    setup = next(i for i, c in enumerate(log) if c.startswith("01C0"))
    assert log[:setup][::-1].index("ATST05") < log[:setup][::-1].index("ATSH200") + 2
    assert "ATST32" in log[setup:]


def test_channel_setup_is_dlc7_and_finds_tx_id(car):
    with tp20.Channel(car, 0x1F) as ch:
        assert ch.tx == 0x740 and ch.rx == 0x300
    setup = [d for sh, d in car.sent if sh == 0x200][0]
    assert setup == bytes([0x1F, 0xC0, 0x00, 0x10, 0x00, 0x03, 0x01])
    assert car.sent[-1] == (0x740, b"\xA8")  # channel closed


def test_absent_module_raises(car):
    with pytest.raises(tp20.TP20Error):
        tp20.Channel(car, 0x65).open(retries=0)


def test_keepalive_only_when_idle(car):
    with tp20.Channel(car, 0x1F) as ch:
        kwp.start_session(ch)
        kwp.read_ident(ch)
        sent_a3 = [d for sh, d in car.sent if d == b"\xA3"]
        assert not sent_a3, "no A3 while traffic is flowing"
        ch.last_io -= 5  # simulate an idle gap
        kwp.read_ident(ch)
        assert any(d == b"\xA3" for sh, d in car.sent)


def test_ident_multiframe_and_ack(car):
    with tp20.Channel(car, 0x1F) as ch:
        kwp.start_session(ch)
        ident = kwp.read_ident(ch)
    assert "4F0907273B" in ident["text"] and "RDK" in ident["text"]
    acks = [d for sh, d in car.sent if sh == 0x740 and d[0] >> 4 == 0xB]
    assert acks, "tester must ACK frames that request it"


def test_dtcs_after_response_pending(car):
    with tp20.Channel(car, 0x1F) as ch:
        dtcs = kwp.read_dtcs(ch)
    assert [d.code for d in dtcs] == [0x0533, 0x0534]
    assert str(dtcs[0]) == "01331  status 0x23"


def test_measuring_block_decodes_known_formulas(car):
    with tp20.Channel(car, 0x1F) as ch:
        vals = kwp.read_group(ch, 1)
    assert vals[0].startswith("10.0 km/h")
    assert vals[1].startswith("25.0 °C")  # 10 * (125 - 100) * 0.1


def test_write_services_refused_before_bus(car):
    with tp20.Channel(car, 0x1F) as ch:
        n = len(car.sent)
        for req in (b"\x2E\x01\x02", b"\x3B\x01\x00", b"\x14\xFF\x00", b"\x10\x85", b"\x31\x01"):
            with pytest.raises(kwp.KWPError):
                kwp.call(ch, req)
        assert len(car.sent) == n


def test_configure_uses_raw_can_protocol_b():
    """ATSP6 (ISO 15765) left the R8 gateway silent; user protocol B (11-bit, variable DLC,
    500 kbit/s) got D0 on 2026-12-13."""
    sent = []

    class A:
        def cmd(self, c, timeout=None):
            sent.append(c)
            return ["OK"]

    tp20.configure(A())
    assert "ATSP6" not in sent
    assert sent.index("ATPBC001") < sent.index("ATSPB")
    assert "STFAC" in sent and "ATV1" in sent and "ATCAF0" in sent


def test_open_first_closes_a_stale_channel():
    """The gateway allows one channel; a leftover one made setups go unanswered (D7 / NO DATA)
    until A8 was sent on 0x740 (car test 2026-12-13)."""
    car = FakeTP20Car(present=(0x01,))
    tp20.Channel(car, 0x01).open()
    first_setup = next(i for i, (cid, d) in enumerate(car.sent) if cid == 0x200)
    assert (0x740, b"\xA8") in car.sent[:first_setup]


def test_params_sent_with_filter_on_ecu_id():
    """In protocol B a cleared ATCRA left the A1 reply on 0x300 unseen; ATCRA300 before A0 got it
    (car test 2026-12-13)."""
    car = FakeTP20Car(present=(0x01,))
    log = []
    orig = car.cmd
    car.cmd = lambda c, timeout=None: (log.append(c), orig(c, timeout))[1]
    tp20.Channel(car, 0x01).open()
    a0 = next(i for i, c in enumerate(log) if c.startswith("A0"))
    filters = [c for c in log[:a0] if c.startswith("ATCRA")]
    assert filters[-1] == "ATCRA300"


def test_formula_41_mm_and_36_count():
    """R8 engine group 009 (2026-12-13): 41 72 B1 -> 57.0 mm, 36 3B 7C -> 15228."""
    unit, fn = kwp.FORMULAS[0x41]
    assert unit == "mm" and fn(0x72, 0xB1) == pytest.approx(57.0)
    unit, fn = kwp.FORMULAS[0x36]
    assert fn(0x3B, 0x7C) == 15228


def test_unknown_formula_stays_raw():
    assert 0xFE not in kwp.FORMULAS


def test_dtcs_fall_back_to_18_00_for_bosch_engine():
    """R8 MED9.1 (2026-12-13): 18 02 FF 00 -> 7F 18 12, 18 00 FF 00 -> 58 00 (no codes)."""
    class Ch:
        def request(self, req):
            if req == bytes([0x18, 0x02, 0xFF, 0x00]):
                return bytes([0x7F, 0x18, 0x12])
            if req == bytes([0x18, 0x00, 0xFF, 0x00]):
                return bytes([0x58, 0x01, 0x46, 0x9E, 0x23])
            raise AssertionError(req.hex())

    dtcs = kwp.read_dtcs(Ch())
    assert [(d.code, d.status) for d in dtcs] == [(0x469E, 0x23)]


def test_length_bit15_means_another_record_follows():
    car = FakeTP20Car(extra_records=(b"LIN BACKUP HORN", b"DWA-Sensor"))
    with tp20.Channel(car, 0x1F, batch=False) as ch:
        kwp.start_session(ch)
        ident = kwp.read_ident(ch)
        assert [r[2:] for r in ch.records] == [car.ident, b"LIN BACKUP HORN", b"DWA-Sensor"]
    assert "4F0907273B" in ident["text"]


def test_text_group_bytes_are_not_decoded_as_formulas():
    body = bytes([0x5F, 0x06]) + b"6A.0 S" + bytes([0x25, 0x00, 0xAD])
    vals = kwp.decode_group(body)
    assert all(v.startswith("raw") for v in vals[:3])  # '6' 'A' would be 0x36 / 0x41
