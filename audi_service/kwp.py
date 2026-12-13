"""Read-only KWP2000 services for VAG modules over TP 2.0.

Only these requests can be sent; anything else raises before touching the bus:
  10 89        start VAG diagnostic session
  1A 9B        read ECU identification (part number, component, coding)
  18 02 FF 00  read stored trouble codes by status
  21 <group>   read measuring block (local identifier)
  3E           tester present

The one write the tool can do (re-sending a module's own coding) lives in coding.py and
does not go through call().
"""
from __future__ import annotations

from dataclasses import dataclass

from .tp20 import Channel, TP20Error

NRC = {0x10: "generalReject", 0x11: "serviceNotSupported", 0x12: "subFunctionNotSupported",
       0x22: "conditionsNotCorrect", 0x31: "requestOutOfRange", 0x33: "securityAccessDenied"}


class KWPError(TP20Error):
    pass


def _allowed(req: bytes) -> bool:
    if not req:
        return False
    s = req[0]
    return (s == 0x10 and req[1:] == b"\x89") or s in (0x1A, 0x18, 0x21, 0x3E)


def call(ch: Channel, req: bytes) -> bytes:
    if not _allowed(req):
        raise KWPError(f"refused: {req.hex()} is not a read-only service")
    resp = ch.request(req)
    if resp[:1] == b"\x7F":
        code = resp[2] if len(resp) > 2 else 0
        raise KWPError(f"negative response to {req[0]:02X}: {NRC.get(code, hex(code))}")
    if not resp or resp[0] != req[0] + 0x40:
        raise KWPError(f"unexpected reply {resp.hex()}")
    return resp


def start_session(ch: Channel) -> None:
    call(ch, bytes([0x10, 0x89]))


def _ascii(b: bytes) -> str:
    return " ".join("".join(chr(c) if 32 <= c < 127 else " " for c in b).split())


def parse_ident(r: bytes) -> dict:
    """Parse a 1A 9B reply body (after '5A 9B'). Layout per kw1281test/ovtsuite:
    [0:12] part number, [12:16] SW version, [16] coding type (03 = short coding),
    [17:20] coding (24-bit big-endian), [20:26] workshop-code field, [26:] component text.
    Fields are only filled when the coding-type byte matches that layout."""
    out = {"raw": r.hex().upper(), "text": _ascii(r)}
    if len(r) >= 26 and r[16] == 0x03:
        out.update(part_number=_ascii(r[0:12]), sw_version=_ascii(r[12:16]), coding_type=r[16],
                   coding=int.from_bytes(r[17:20], "big"), wsc_field=r[20:26].hex().upper(),
                   component=_ascii(r[26:]))
    return out


def read_ident(ch: Channel) -> dict:
    return parse_ident(call(ch, bytes([0x1A, 0x9B]))[2:])


def _plain(b: bytes) -> str:
    return " ".join("".join(chr(c) if 32 <= c < 127 else " " for c in b).replace("__", " ").split())


def ident_fallback(raw_hex: str) -> tuple[str | None, str | None, str | None]:
    """Part, SW and component for identities whose coding-type byte is not 03 (long coding
    modules such as the gateway and engine ECUs share the same 12/4/../26 offsets)."""
    r = bytes.fromhex(raw_hex)
    if len(r) < 16:
        return None, None, _plain(r) or None
    return _plain(r[0:12]) or None, _plain(r[12:16]) or None, (_plain(r[26:]) if len(r) > 26 else None) or None



@dataclass
class DTC:
    code: int     # VAG 5-digit fault number
    status: int   # raw status byte (fault symptom / flags)

    def __str__(self) -> str:
        return f"{self.code:05d}  status 0x{self.status:02X}"


def read_dtcs(ch: Channel) -> list[DTC]:
    try:
        r = call(ch, bytes([0x18, 0x02, 0xFF, 0x00]))
    except KWPError as e:
        # Bosch MED9.1 on the R8 rejects status group 02 (subFunctionNotSupported) and answers
        # 18 00 FF 00 instead (car test 2026-12-13).
        if "subFunctionNotSupported" not in str(e):
            raise
        r = call(ch, bytes([0x18, 0x00, 0xFF, 0x00]))
    count, body = r[1], r[2:]
    out = [DTC((body[i] << 8) | body[i + 1], body[i + 2]) for i in range(0, len(body) - 2, 3)]
    return out[:count] if count else out


# Measuring-block formulas I am confident about; everything else is shown raw.
FORMULAS = {
    0x01: ("rpm", lambda a, b: 0.2 * a * b),
    0x05: ("°C", lambda a, b: a * (b - 100) * 0.1),
    0x06: ("V", lambda a, b: 0.001 * a * b),
    0x07: ("km/h", lambda a, b: 0.01 * a * b),
    # From the community KWP1281/KWP2000 formula table (mnaberez gist); seen on the R8 engine,
    # group 009, 2026-12-13. Unit meaning there (oil level?) still unverified.
    0x36: ("count", lambda a, b: a * 256 + b),
    0x41: ("mm", lambda a, b: 0.01 * a * (b - 127)),
}


def read_group(ch: Channel, group: int) -> list[str]:
    r = call(ch, bytes([0x21, group]))[2:]
    return decode_group(r)


def decode_group(r: bytes) -> list[str]:
    """Fields of a 61 xx reply body. A text group starts 5F <length> <ASCII...>; its bytes are
    kept raw (an ASCII '6' or 'A' is not formula 0x36 / 0x41)."""
    text_end = 2 + r[1] if len(r) > 1 and r[0] == 0x5F else 0
    vals = []
    for i in range(0, len(r) - 2, 3):
        f, a, b = r[i], r[i + 1], r[i + 2]
        if f in FORMULAS and i >= text_end:
            unit, fn = FORMULAS[f]
            vals.append(f"{fn(a, b):.1f} {unit}  (raw {f:02X} {a:02X} {b:02X})")
        else:
            vals.append(f"raw {f:02X} {a:02X} {b:02X}")
    return vals
