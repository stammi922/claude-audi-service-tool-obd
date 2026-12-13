"""Read-only KWP2000 services for VAG modules over TP 2.0.

Only these requests can be sent; anything else raises before touching the bus:
  10 89        start VAG diagnostic session
  1A 9B        read ECU identification (part number, component, coding)
  18 02 FF 00  read stored trouble codes by status
  21 <group>   read measuring block (local identifier)
  3E           tester present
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


def read_ident(ch: Channel) -> dict[str, str]:
    r = call(ch, bytes([0x1A, 0x9B]))[2:]
    txt = r.decode("ascii", "replace")
    printable = "".join(c if c.isprintable() else " " for c in txt)
    return {"raw": r.hex().upper(), "text": " ".join(printable.split())}


@dataclass
class DTC:
    code: int     # VAG 5-digit fault number
    status: int   # raw status byte (fault symptom / flags)

    def __str__(self) -> str:
        return f"{self.code:05d}  status 0x{self.status:02X}"


def read_dtcs(ch: Channel) -> list[DTC]:
    r = call(ch, bytes([0x18, 0x02, 0xFF, 0x00]))
    count, body = r[1], r[2:]
    out = [DTC((body[i] << 8) | body[i + 1], body[i + 2]) for i in range(0, len(body) - 2, 3)]
    return out[:count] if count else out


# Measuring-block formulas I am confident about; everything else is shown raw.
FORMULAS = {
    0x01: ("rpm", lambda a, b: 0.2 * a * b),
    0x05: ("°C", lambda a, b: a * (b - 100) * 0.1),
    0x06: ("V", lambda a, b: 0.001 * a * b),
    0x07: ("km/h", lambda a, b: 0.01 * a * b),
}


def read_group(ch: Channel, group: int) -> list[str]:
    r = call(ch, bytes([0x21, group]))[2:]
    vals = []
    for i in range(0, len(r) - 2, 3):
        f, a, b = r[i], r[i + 1], r[i + 2]
        if f in FORMULAS:
            unit, fn = FORMULAS[f]
            vals.append(f"{fn(a, b):.1f} {unit}  (raw {f:02X} {a:02X} {b:02X})")
        else:
            vals.append(f"raw {f:02X} {a:02X} {b:02X}")
    return vals
