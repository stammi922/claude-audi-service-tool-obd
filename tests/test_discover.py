from audi_service import discover
from audi_service.adapter import NoData


def mods(*rows):
    return [dict(zip(("id", "part_number", "component"), r)) for r in rows]


def test_pick_roles_r8_like():
    found = mods(("01", "420910560L", "4.2L V8/4V FS"), ("07", None, None), ("15", "420910560L", "4.2L V8/4V FS"),
                 ("1F", None, None), ("29", "420910273", "Reifendruck 3 H05"), ("52", "423035192C", "RNS-E"))
    assert discover.pick_roles(found) == {"gateway": "1F", "tpms": "29", "engines": ["01", "15"],
                                          "cluster": "07"}


def test_pick_roles_finds_tpms_by_name_elsewhere():
    r = discover.pick_roles(mods(("01", "X", "engine"), ("65", "Y", "RDK Reifendruck")))
    assert r["tpms"] == "65"


def test_pick_roles_unknown_car_leaves_unset():
    assert discover.pick_roles(mods(("52", "A", "Radio"))) == {"gateway": None, "tpms": None, "engines": [],
                                                              "cluster": None}


class FakeAdapter:
    port, baud = "/dev/fake", 115200

    def __init__(self, volts, vin=None):
        self.info = {"device": "OBDLink EX", "serial": "000000000000"}
        self.volts, self.vin = volts, vin

    def voltage(self):
        return self.volts


def test_run_stops_without_power():
    events = []
    env = discover.run(FakeAdapter(0.4), events.append)
    assert env == {"AUDI_SERVICE_PORT": "/dev/fake", "AUDI_SERVICE_ADAPTER_SERIAL": "000000000000"}
    assert [(e["step"], e["state"]) for e in events if e["state"] != "run"] == [("adapter", "ok"), ("power", "fail")]


def test_run_vin_nodata_warns(monkeypatch):
    events = []
    monkeypatch.setattr(discover, "_connect_obd", lambda a: None)
    monkeypatch.setattr(discover.obd, "read_vin", lambda a: (_ for _ in ()).throw(NoData("no VIN")))
    monkeypatch.setattr(discover, "_sweep", lambda a, emit, lo, hi, on_ident: [])
    env = discover.run(FakeAdapter(12.6), events.append)
    states = {e["step"]: e["state"] for e in events if e["state"] != "run"}
    assert states["vin"] == "warn" and states["modules"] == "warn"
    assert "AUDI_SERVICE_VIN" not in env


def test_pick_roles_does_not_guess_tpms_when_29_names_itself():
    assert discover.pick_roles(mods(("29", "X", "Airbag VW8"))) ["tpms"] is None
    assert discover.pick_roles(mods(("29", None, None)))["tpms"] == "29"


def test_sweep_records_tx_id_after_close(monkeypatch):
    from tests.test_tp20 import FakeTP20Car
    car = FakeTP20Car(present=(0x29,))
    seen = []
    monkeypatch.setattr(discover.tp20, "configure", lambda a, batch=False: False)
    discover._sweep(car, lambda e: None, 0x28, 0x29, lambda dest, tx, ident: seen.append((dest, tx)))
    assert seen == [(0x29, 0x740)]
