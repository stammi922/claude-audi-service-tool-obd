from audi_service import uds
from audi_service.adapter import Adapter

class FakeCar(Adapter):
    """ECU at 0x710 -> 0x77A answering F187 (multi-frame) and 19 02; 0x7E0 answers negative."""
    def __init__(self):
        self.sh = 0
        self.log = []
    def cmd(self, c, timeout=None):
        self.log.append(c)
        if c.startswith("ATSH"):
            self.sh = int(c[4:], 16); return ["OK"]
        if c.startswith("AT"):
            return ["OK"]
        if self.sh == 0x710:
            if c.startswith("0322F187"):
                pn = b"5Q0907530AB"  # 11 chars -> payload 3+3+11 = 17 bytes, multi-frame
                d = bytes([0x62, 0xF1, 0x87]) + pn
                f1 = bytes([0x10, len(d)]) + d[:6]
                rest = d[6:]
                lines = [("77A" + f1.hex())]
                lines.append("77A" + (bytes([0x21]) + rest[:7]).hex())
                lines.append("77A" + (bytes([0x22]) + rest[7:]).ljust(8, b"\0").hex())
                return lines
            if c.startswith("0319020"):  # 19 02 FF
                return ["77A" + bytes([0x0B, 0x59, 0x02, 0xFF, 0x01, 0x43, 0x00, 0x2F, 0x01]).hex() ]
            return ["77A" + bytes([0x03, 0x7F, c and 0x22, 0x31, 0, 0, 0, 0]).hex()]
        if self.sh == 0x7E0:
            return ["7E8037F2231000000".replace("7E8037F2231000000", "7E8037F2231000000")]
        return ["NO DATA"]

def test_reassemble_multiframe():
    a = FakeCar(); a.sh = 0x710
    m = uds.probe(a, 0x710)
    assert m and m.rx_id == 0x77A and m.name == "Gateway"
    rs = uds.request(a, 0x710, bytes([0x22, 0xF1, 0x87]))
    assert rs[0].data == bytes([0x62, 0xF1, 0x87]) + b"5Q0907530AB"

def test_scan_finds_modules_and_skips_silent():
    a = FakeCar()
    mods = uds.scan(a, 0x70F, 0x711)
    assert [m.tx_id for m in mods] == [0x710]
    assert mods[0].ident["Part number"] == "5Q0907530AB"

def test_negative_response_still_counts_as_present():
    a = FakeCar()
    m = uds.probe(a, 0x7E0)
    assert m and m.name == "Engine"
    assert uds.request(a, 0x7E0, bytes([0x22, 0xF1, 0x87]))[0].nrc() == "requestOutOfRange"

def test_only_read_services():
    a = FakeCar()
    uds.scan(a, 0x710, 0x710)
    sent = [c for c in a.log if not c.startswith("AT")]
    assert all(c[2:4] in ("22", "19") for c in sent)
