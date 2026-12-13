from audi_service import obd
from audi_service.adapter import Adapter, NoData

class Fake(Adapter):
    def __init__(self, replies):
        self.replies = replies
    def cmd(self, c, timeout=None):
        return self.replies[c]

def test_dtc_decode():
    assert obd.decode_dtc(0x01, 0x43) == "P0143"
    assert obd.decode_dtc(0xC1, 0x23) == "U0123"

def test_read_rpm():
    a = Fake({"010C": ["7E804410C1AF8"]})
    assert obd.read_pid(a, obd.PIDS[0x0C]) == 0x1AF8 / 4

def test_dtcs():
    a = Fake({"03": ["7E80443010143"], "07": ["NO DATA"], "0A": ["7E8024A00"]})
    r = obd.read_dtcs(a)
    assert r["stored"] == ["P0143"] or "P0143" in r["stored"]
    assert r["pending"] == [] and r["permanent"] == []

def test_vin():
    # raw ISO-TP frames captured from the R8 (42)
    a = Fake({"0902": ["7E810144902015755" + "41", "7E8215A5A5A34323438", "7E8224E30303030303000"[:-2]]})
    assert obd.read_vin(a) == "WUAZZZ4248N000000"

def test_supported():
    a = Fake({"0100": ["7E806410098180001"], "0120": ["NO DATA"]})
    assert 0x0C in obd.supported_pids(a)
