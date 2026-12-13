"""Re-send a VAG module's OWN coding (KWP2000 writeDataByLocalIdentifier 0x9A over TP 2.0).

This is the only service in the tool that writes to the car, and it can only write back what
the module reports about itself:

  1A 9B reply body: part#(12) | SW(4) | 03 | coding(3) | WSC field(6) | component text
  3B 9A request:    3B 9A | WSC field(6) | SW(4) | 03 | coding(3)

Every byte of the request comes from a fresh 1A 9B read in the same session (layout per
kw1281test's KWP2000 coding write). Nothing is typed in: the caller only confirms the coding
they expect, and the write is refused unless the module reports exactly that value.
Purpose: "recode with the same coding", which makes the R8 (42) tire pressure module J502
accept a new wheel set.
"""
from __future__ import annotations

import time

from . import kwp, tp20
from .kwp import KWPError

MIN_VOLTAGE = 12.0


def build_same_coding_request(ident_body: bytes) -> bytes:
    p = kwp.parse_ident(ident_body)
    if "coding" not in p:
        raise KWPError("identity layout not recognised (no 03 coding marker); refusing to build a write")
    r = ident_body
    return bytes([0x3B, 0x9A]) + r[20:26] + r[12:16] + b"\x03" + r[17:20]


def read_plan(ch: tp20.Channel, expect: int) -> tuple[dict, bytes]:
    """Read the identity and build the write. Raises if the coding is not `expect`."""
    ident = kwp.read_ident(ch)
    if ident.get("coding") != expect:
        raise KWPError(f"module reports coding {ident.get('coding')}, expected {expect:07d}; nothing sent")
    return ident, build_same_coding_request(bytes.fromhex(ident["raw"]))


def send(ch: tp20.Channel, req: bytes) -> bytes:
    """Send the prepared 3B 9A request. Positive reply is 7B 9A."""
    if req[:2] != b"\x3B\x9A" or len(req) != 16:
        raise KWPError(f"not a same-coding record: {req.hex()}")
    resp = ch.request(req)
    if resp[:1] == b"\x7F":
        code = resp[2] if len(resp) > 2 else 0
        raise KWPError(f"module refused the coding write: {kwp.NRC.get(code, hex(code))}")
    if resp[:2] != b"\x7B\x9A":
        raise KWPError(f"unexpected reply {resp.hex()}")
    return resp


def recode_same(a, dest: int, expect: int, do_send: bool = False, confirm=input,
                out=print, rec=None, settle: float = 4.0) -> str:
    """Full procedure. Returns 'dry-run', 'ok', 'aborted', 'refused', 'unverified' or 'mismatch'."""
    mid = rec.module(f"tp20:{dest:02X}", protocol="tp20-kwp") if rec else None
    with tp20.Channel(a, dest, batch=getattr(a, "tp20_batch", False)) as ch:
        kwp.start_session(ch)
        before, req = read_plan(ch, expect)
        if rec:
            rec.ident(mid, raw=before["raw"], **{k: before.get(k) for k in (
                "part_number", "sw_version", "component", "coding", "coding_type", "wsc_field")})
        out(f"Module 0x{dest:02X}: {before['part_number']}  SW {before['sw_version']}  {before['component']}")
        out(f"Current coding: {before['coding']:07d}")
        out(f"Write request (built from the module's own identity): {req.hex(' ').upper()}")
        if not do_send:
            out("Dry run: nothing was sent.")
            return "dry-run"

        v = a.voltage() if hasattr(a, "voltage") else None
        if v is not None and v < MIN_VOLTAGE:
            out(f"Battery at {v} V; need at least {MIN_VOLTAGE} V (engine running or charger). Nothing sent.")
            return "aborted"
        word = f"RECODE {expect:07d}"
        if confirm(f"Type '{word}' to write coding {expect:07d} back to module 0x{dest:02X}: ").strip() != word:
            out("Not confirmed. Nothing sent.")
            return "aborted"

        result, resp, err = "unverified", b"", None
        try:
            resp = send(ch, req)
            out("Module accepted the write (7B 9A).")
        except KWPError as e:
            err = str(e)
            if "refused" in err:
                out(f"{err}. Coding unchanged.")
                if rec:
                    rec.action("coding_write", module_id=mid, description="re-send own coding (3B 9A)",
                               before=f"{expect:07d}", after=None, request_hex=req.hex().upper(),
                               response_hex=None, result="rejected", approved_by="owner (typed confirmation)")
                return "refused"
            out(f"No clear answer ({err}); checking by reading the coding back.")
        except tp20.TP20Error as e:
            err = str(e)
            out(f"Channel dropped after sending ({err}); checking by reading the coding back.")

    time.sleep(settle)  # module re-initialises after a coding write
    with tp20.Channel(a, dest, batch=getattr(a, "tp20_batch", False)) as ch:
        kwp.start_session(ch)
        after = kwp.read_ident(ch)
    same = all(after.get(k) == before.get(k) for k in ("coding", "part_number", "sw_version"))
    out(f"Read back: coding {after.get('coding', 0):07d}, {after.get('part_number')} SW {after.get('sw_version')}")
    if same and resp[:2] == b"\x7B\x9A":
        result = "ok"
    elif not same:
        result = "mismatch"
    out({"ok": "Done: coding re-sent and verified. Now drive >= 10 min above 40 km/h.",
         "unverified": "Coding reads back unchanged, but the module never confirmed the write.",
         "mismatch": "WARNING: identity differs from before. Do not drive-test; check the values above."}[result])
    if rec:
        rec.ident(mid, raw=after["raw"], **{k: after.get(k) for k in (
            "part_number", "sw_version", "component", "coding", "coding_type", "wsc_field")})
        rec.action("coding_write", module_id=mid, description="re-send own coding (3B 9A)",
                   before=f"{expect:07d}", after=f"{after.get('coding', 0):07d}",
                   request_hex=req.hex().upper(), response_hex=resp.hex().upper() or err,
                   result=result, approved_by="owner (typed confirmation)")
    return result


CLEAR_ALL = bytes([0x14, 0xFF, 0x00])  # clearDiagnosticInformation, all groups (kw1281test)


def clear_dtcs(a, dest: int, confirm=input, out=print, rec=None) -> str:
    """Clear a module's stored fault codes, after showing them. Returns 'ok', 'none',
    'aborted', 'refused' or 'still-stored'."""
    mid = rec.module(f"tp20:{dest:02X}", protocol="tp20-kwp") if rec else None
    with tp20.Channel(a, dest, batch=getattr(a, "tp20_batch", False)) as ch:
        kwp.start_session(ch)
        before = kwp.read_dtcs(ch)
        if rec:
            rec.dtcs("kwp", [{"code": f"{d.code:05d}", "status": d.status} for d in before], module_id=mid)
        if not before:
            out("No fault codes stored.")
            return "none"
        out("Stored: " + ", ".join(map(str, before)))
        word = f"CLEAR {dest:02X}"
        if confirm(f"Type '{word}' to clear these fault codes in module 0x{dest:02X}: ").strip() != word:
            out("Not confirmed. Nothing sent.")
            return "aborted"
        resp = ch.request(CLEAR_ALL)
        if resp[:1] != b"\x54":
            code = resp[2] if resp[:1] == b"\x7F" and len(resp) > 2 else 0
            out(f"Module refused: {kwp.NRC.get(code, resp.hex())}")
            result = "refused"
        else:
            after = kwp.read_dtcs(ch)
            if rec:
                rec.dtcs("kwp", [{"code": f"{d.code:05d}", "status": d.status} for d in after], module_id=mid)
            out("After clearing: " + (", ".join(map(str, after)) or "no fault codes stored"))
            result = "ok" if not after else "still-stored"
    if rec:
        rec.action("clear_dtc", module_id=mid, description="KWP2000 14 FF 00",
                   before=", ".join(map(str, before)), request_hex=CLEAR_ALL.hex().upper(),
                   response_hex=resp.hex().upper(), result=result, approved_by="owner (typed confirmation)")
    return result
