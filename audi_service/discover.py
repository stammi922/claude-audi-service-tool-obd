"""First-run discovery: find the values that identify this adapter and car, and which module
does what, so nobody has to look them up. Read-only: identity, VIN and measuring groups.

What it relies on (learned on a 2008 R8 with an OBDLink EX, see findings in the history DB):
- the adapter reports its own serial with STSN;
- the VIN answers over generic OBD-II (mode 09 PID 02) even where VAG modules do not;
- VAG modules answer TP 2.0 on CAN 500k (adapter set up by tp20.configure, protocol B);
  a sweep of logical ids 00-EF finds them; 1F is the gateway, 07 the instrument cluster;
- the tyre pressure module calls itself 'Reifendruck' / 'RDK' (J502, usually logical id 29);
- twin-engine cars (R8 V8/V10) answer on 01 and a second id with the same part number;
- the 4.2 V8 engine probably reports oil level in mm in measuring group 009 field 1 (hypothesis,
  not yet checked against the dipstick).
"""
from __future__ import annotations

import re
from typing import Callable

from . import kwp, obd, tp20
from .adapter import Adapter, AdapterError, NoData

Emit = Callable[[dict], None]
TPMS_NAME = re.compile(r"reifen|rdk|tpms|tyre|tire", re.I)
OIL_GROUPS = (9,)  # engine groups whose field 1 has been the oil level (mm)
MIN_VOLTS = 11.0


def _ev(emit: Emit, step: str, state: str, text: str, value=None) -> None:
    e = {"step": step, "state": state, "text": text}
    if value is not None:
        e["value"] = value
    emit(e)


def pick_roles(mods: list[dict]) -> dict:
    """mods: [{'id': '01', 'part_number': ..., 'component': ...}] from the TP 2.0 sweep."""
    ids = {m["id"]: m for m in mods}
    tpms = next((m["id"] for m in mods if TPMS_NAME.search(m.get("component") or "")), None)
    if tpms is None and "29" in ids and not (ids["29"].get("component") or "").strip():
        tpms = "29"  # usual J502 id; only when 29 did not name itself as something else
    engines = []
    if "01" in ids:
        engines = ["01"]
        part = (ids["01"].get("part_number") or "").strip()
        engines += [m["id"] for m in mods if part and m["id"] != "01" and (m.get("part_number") or "").strip() == part]
    return {"gateway": "1F" if "1F" in ids else None, "tpms": tpms, "engines": engines,
            "cluster": "07" if "07" in ids else None}


def _connect_obd(a: Adapter) -> None:
    a.set_protocol("0")
    a.request("0100", timeout=10.0)  # protocol search


def _sweep(a: Adapter, emit: Emit, lo: int, hi: int, on_ident) -> list[dict]:
    batch = tp20.configure(a)
    found = []
    for dest in range(lo, hi + 1):
        _ev(emit, "modules", "run", f"Asking module {dest:02X}", {"at": dest, "lo": lo, "hi": hi, "found": len(found)})
        ch = tp20.Channel(a, dest, batch=batch)
        try:
            ch.open(retries=0)
        except tp20.TP20Error:
            continue
        ident: dict = {}
        try:
            kwp.start_session(ch)
            ident = kwp.read_ident(ch)
        except tp20.TP20Error as e:
            ident = {"text": f"(identity not readable: {e})"}
        finally:
            ch.close()
        part, comp = ident.get("part_number"), ident.get("component")
        if not part and ident.get("raw"):
            part, _, comp = kwp.ident_fallback(ident["raw"])
        mid = f"{dest:02X}"
        if on_ident:
            on_ident(dest, ch.tx_id, ident)  # ch.tx is cleared on close
        found.append({"id": mid, "part_number": part, "component": comp})
        _ev(emit, "modules", "run", f"Found {mid}: {comp or part or 'module'}",
            {"at": dest, "lo": lo, "hi": hi, "found": len(found), "module": found[-1]})
    return found


def _oil_group(a: Adapter, engine: str) -> int | None:
    ch = tp20.Channel(a, int(engine, 16), batch=False)
    try:
        ch.open(retries=1)
        kwp.start_session(ch)
        for g in OIL_GROUPS:
            vals = kwp.read_group(ch, g)
            if vals and len(vals[0].split()) > 1 and vals[0].split()[1] == "mm":
                return g
    except tp20.TP20Error:
        return None
    finally:
        ch.close()
    return None


def run(a: Adapter, emit: Emit, lo: int = 0x00, hi: int = 0xEF, on_ident=None) -> dict[str, str]:
    """Run every step, reporting progress through emit. Returns the .env values it found."""
    env: dict[str, str] = {}
    _ev(emit, "adapter", "run", "Looking for the adapter")
    env["AUDI_SERVICE_PORT"] = a.port
    serial = (a.info.get("serial") or "").strip()
    if serial:
        env["AUDI_SERVICE_ADAPTER_SERIAL"] = serial
    _ev(emit, "adapter", "ok", f"{a.info.get('device') or 'Adapter'} on {a.port}", {"port": a.port, "serial": serial or None})

    _ev(emit, "power", "run", "Checking the car's battery voltage")
    v = a.voltage()
    if v is None or v < MIN_VOLTS:
        _ev(emit, "power", "fail", f"Adapter sees {v} V. Plug it into the car's OBD port and switch the ignition on.",
            {"volts": v})
        return env
    _ev(emit, "power", "ok", f"{v:.1f} V, ignition on", {"volts": v})

    _ev(emit, "vin", "run", "Reading the VIN over OBD-II")
    try:
        _connect_obd(a)
        vin = obd.read_vin(a)
        env["AUDI_SERVICE_VIN"] = vin
        _ev(emit, "vin", "ok", f"VIN {vin}", {"vin": vin})
    except (NoData, AdapterError) as e:
        _ev(emit, "vin", "warn", f"The car did not report a VIN ({e}). Setup continues without it.")

    _ev(emit, "modules", "run", f"Asking modules {lo:02X} to {hi:02X} who they are. This takes a few minutes.",
        {"at": lo, "lo": lo, "hi": hi, "found": 0})
    try:
        mods = _sweep(a, emit, lo, hi, on_ident)
    except (AdapterError, tp20.TP20Error) as e:
        _ev(emit, "modules", "fail", f"Module search stopped: {e}")
        return env
    if not mods:
        _ev(emit, "modules", "warn", "No module answered over TP 2.0. The status page will only show OBD-II data.")
        return env
    _ev(emit, "modules", "ok", f"{len(mods)} modules answered", {"modules": mods})

    r = pick_roles(mods)
    env.update({"AUDI_SERVICE_GATEWAY_ID": r["gateway"] or "", "AUDI_SERVICE_TPMS_ID": r["tpms"] or "",
                "AUDI_SERVICE_ENGINE_IDS": ",".join(r["engines"]), "AUDI_SERVICE_CLUSTER_ID": r["cluster"] or ""})
    names = [f"{k} {v if isinstance(v, str) else ', '.join(v)}" for k, v in r.items() if v]
    _ev(emit, "roles", "ok" if r["engines"] or r["tpms"] else "warn",
        "Recognised: " + ("; ".join(names) if names else "nothing special, all modules get the plain view"), r)

    if r["engines"]:
        _ev(emit, "oil", "run", f"Looking for the oil level on engine {r['engines'][0]}")
        g = _oil_group(a, r["engines"][0])
        if g:
            env["AUDI_SERVICE_OIL_GROUP"] = str(g)
            _ev(emit, "oil", "ok", f"Oil level in measuring group {g:03d}", {"group": g})
        else:
            _ev(emit, "oil", "warn", "No oil level group found on this engine")
    return env
