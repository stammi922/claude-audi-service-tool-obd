"""Standard OBD-II (SAE J1979) services on top of an Adapter.

Responses arrive with headers (ATH1) and spaces off. For 11-bit CAN a frame is
e.g. 7E8 06 41 0C 1A F8 00 00: 3 header hex chars, then PCI length byte, then data.
Multi-frame replies (VIN) are reassembled by the adapter when ATCAF1 is set and
arrive as lines like '7E8 10 14 49 02 01 ...'; with ATH1 + ATS0 the adapter prefixes
line numbers on multi-line replies ('0:', '1:'), which we strip.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .adapter import Adapter, NoData

_LINE_NO = re.compile(r"^[0-9A-F]:")


def _payload(frames: list[bytes], want: int) -> bytes:
    """Pick the first response that carries the positive-response byte `want`
    and return everything after it. Headers (3 or 4 bytes) are skipped by search."""
    for f in frames:
        i = f.find(bytes([want]))
        if i != -1:
            return f[i + 1 :]
    raise NoData(f"no positive response {want:02X}")


def _clean(lines: list[str]) -> list[str]:
    return [_LINE_NO.sub("", l) for l in lines]


@dataclass
class PID:
    code: int
    name: str
    unit: str
    nbytes: int
    fn: callable


PIDS = {
    0x04: PID(0x04, "Engine load", "%", 1, lambda d: d[0] * 100 / 255),
    0x05: PID(0x05, "Coolant temp", "°C", 1, lambda d: d[0] - 40),
    0x0B: PID(0x0B, "Intake manifold pressure", "kPa", 1, lambda d: d[0]),
    0x0C: PID(0x0C, "Engine RPM", "rpm", 2, lambda d: (d[0] * 256 + d[1]) / 4),
    0x0D: PID(0x0D, "Vehicle speed", "km/h", 1, lambda d: d[0]),
    0x0F: PID(0x0F, "Intake air temp", "°C", 1, lambda d: d[0] - 40),
    0x10: PID(0x10, "MAF rate", "g/s", 2, lambda d: (d[0] * 256 + d[1]) / 100),
    0x11: PID(0x11, "Throttle position", "%", 1, lambda d: d[0] * 100 / 255),
    0x2F: PID(0x2F, "Fuel level", "%", 1, lambda d: d[0] * 100 / 255),
    0x42: PID(0x42, "Control module voltage", "V", 2, lambda d: (d[0] * 256 + d[1]) / 1000),
    0x5C: PID(0x5C, "Oil temp", "°C", 1, lambda d: d[0] - 40),
}
BY_NAME = {p.name.lower().replace(" ", "_"): p for p in PIDS.values()}


def read_pid(a: Adapter, pid: PID) -> float:
    frames = a.request(f"01{pid.code:02X}")
    data = _payload(frames, 0x40 + 0x01)
    # data starts with the PID byte
    if not data or data[0] != pid.code:
        raise NoData(f"unexpected PID reply {data.hex()}")
    return pid.fn(data[1 : 1 + pid.nbytes])


def supported_pids(a: Adapter) -> list[int]:
    found: list[int] = []
    base = 0x00
    while True:
        try:
            frames = a.request(f"01{base:02X}")
        except NoData:
            break
        data = _payload(frames, 0x41)
        mask = int.from_bytes(data[1:5], "big")
        for bit in range(32):
            if mask & (1 << (31 - bit)):
                found.append(base + bit + 1)
        if not mask & 1:
            break
        base += 0x20
        if base > 0xE0:
            break
    return found


def read_vin(a: Adapter) -> str:
    """Mode 09 PID 02. With ATH1/ATCAF1 the adapter returns raw ISO-TP frames
    (e.g. '7E8 10 14 49 02 01 57 55 41', '7E8 21 ...'); reassemble them here."""
    lines = _clean(a.cmd("0902", timeout=8.0))
    data = bytearray()
    for l in lines:
        h = re.sub(r"[^0-9A-F]", "", l.upper())
        if len(h) < 5 or len(h) % 2 == 0:
            continue
        f = bytes.fromhex(h[3:])  # drop 3-hex-char CAN id
        t = f[0] >> 4
        if t == 1:
            data += f[2:]
        elif t == 2:
            data += f[1:]
        elif t == 0:
            data += f[1 : 1 + (f[0] & 0xF)]
    if not data:
        raise NoData("no VIN")
    i = data.find(b"\x49\x02")
    body = data[i + 3 :] if i != -1 else data  # skip 49 02 <count>
    txt = "".join(chr(c) for c in body if 0x30 <= c <= 0x5A)
    m = re.search(r"[A-HJ-NPR-Z0-9]{17}", txt)
    return m.group(0) if m else txt


def decode_dtc(b1: int, b2: int) -> str:
    letter = "PCBU"[b1 >> 6]
    return f"{letter}{(b1 >> 4) & 3}{b1 & 0xF:X}{b2 >> 4:X}{b2 & 0xF:X}"


def _dtc_service(a: Adapter, svc: int) -> list[str]:
    try:
        frames = a.request(f"{svc:02X}")
    except NoData:
        return []
    codes: list[str] = []
    for f in frames:
        i = f.find(bytes([0x40 + svc]))
        if i == -1:
            continue
        body = f[i + 1 :]
        # CAN: first byte is count for service 03/07/0A
        if len(body) % 2 == 1:
            body = body[1:]
        for j in range(0, len(body) - 1, 2):
            if body[j] or body[j + 1]:
                codes.append(decode_dtc(body[j], body[j + 1]))
    return sorted(set(codes))


def read_dtcs(a: Adapter) -> dict[str, list[str]]:
    return {
        "stored": _dtc_service(a, 0x03),
        "pending": _dtc_service(a, 0x07),
        "permanent": _dtc_service(a, 0x0A),
    }


def clear_dtcs(a: Adapter) -> bool:
    frames = a.request("04")
    return any(b"\x44" in f for f in frames)
