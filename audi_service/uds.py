"""Read-only UDS (ISO 14229) over ISO-TP on 11-bit CAN, for VAG MQB-style cars.

Raw-frame mode (ATCAF0) is used so we do our own ISO-TP framing and reassembly;
the adapter only sends flow-control frames. Only services 0x22 (read DID),
0x19 (read DTC) and 0x3E (tester present) are exposed - nothing here writes.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .adapter import Adapter, AdapterError, NoData

# Standard UDS identification DIDs (ISO 14229 Annex C), also used by VAG.
IDENT_DIDS = {
    0xF187: "Part number",
    0xF189: "Software version",
    0xF191: "Hardware number",
    0xF1A3: "Hardware version",
    0xF18C: "ECU serial number",
    0xF190: "VIN",
    0xF19E: "ASAM/ODX file id",
}

# Only addresses I am confident about; everything else is reported as unknown.
KNOWN_MODULES = {0x7E0: "Engine", 0x7E1: "Transmission", 0x710: "Gateway"}

NEGATIVE = {
    0x10: "generalReject", 0x11: "serviceNotSupported", 0x12: "subFunctionNotSupported",
    0x13: "incorrectLength", 0x22: "conditionsNotCorrect", 0x31: "requestOutOfRange",
    0x33: "securityAccessDenied", 0x78: "responsePending",
}


@dataclass
class Response:
    rx_id: int
    data: bytes  # UDS payload, no ISO-TP PCI

    @property
    def negative(self) -> bool:
        return len(self.data) >= 3 and self.data[0] == 0x7F

    def nrc(self) -> str:
        return NEGATIVE.get(self.data[2], f"0x{self.data[2]:02X}")


@dataclass
class Module:
    tx_id: int
    rx_id: int
    name: str = "unknown"
    ident: dict[str, str] = field(default_factory=dict)


def setup(a: Adapter) -> None:
    """Switch the adapter into raw 11-bit/500k CAN mode with our own ISO-TP."""
    for c in ("ATSP6", "ATH1", "ATCAF0", "ATCFC1", "ATFCSM1", "ATFCSD300000", "ATAT1", "ATST19"):
        a.cmd(c)


def teardown(a: Adapter) -> None:
    for c in ("ATCAF1", "ATFCSM0"):
        try:
            a.cmd(c)
        except AdapterError:
            pass


def _frames(lines: list[str]) -> list[tuple[int, bytes]]:
    out = []
    for l in lines:
        l = l.replace(" ", "").upper()
        if len(l) < 5 or len(l) % 2 == 0:  # 11-bit id = 3 hex chars + whole bytes
            continue
        try:
            out.append((int(l[:3], 16), bytes.fromhex(l[3:])))
        except ValueError:
            continue
    return out


def reassemble(frames: list[tuple[int, bytes]]) -> list[Response]:
    """ISO-TP receive: single, first and consecutive frames per responder id."""
    pending: dict[int, tuple[int, bytearray]] = {}
    done: list[Response] = []
    for rid, f in frames:
        if not f:
            continue
        t = f[0] >> 4
        if t == 0:
            n = f[0] & 0xF
            done.append(Response(rid, bytes(f[1 : 1 + n])))
        elif t == 1 and len(f) >= 2:
            total = ((f[0] & 0xF) << 8) | f[1]
            pending[rid] = (total, bytearray(f[2:]))
        elif t == 2 and rid in pending:
            total, buf = pending[rid]
            buf += f[1:]
            if len(buf) >= total:
                done.append(Response(rid, bytes(buf[:total])))
                del pending[rid]
    return done


def request(a: Adapter, tx_id: int, payload: bytes, timeout: float = 2.0) -> list[Response]:
    if len(payload) > 7:
        raise ValueError("multi-frame requests not supported (read-only tool)")
    a.cmd(f"ATSH{tx_id:03X}")
    a.cmd(f"ATFCSH{tx_id:03X}")
    frame = (bytes([len(payload)]) + payload).ljust(8, b"\x00")
    lines = a.cmd(frame.hex().upper(), timeout=timeout)
    joined = " ".join(lines).upper()
    if "CAN ERROR" in joined or "BUFFER FULL" in joined:
        raise AdapterError(joined)
    return reassemble(_frames(lines))


def probe(a: Adapter, tx_id: int) -> Module | None:
    """Ask for the ECU's part number; any reply (even negative) means a module is there."""
    try:
        rs = request(a, tx_id, bytes([0x22, 0xF1, 0x87]))
    except AdapterError:
        return None
    if not rs:
        return None
    return Module(tx_id, rs[0].rx_id, KNOWN_MODULES.get(tx_id, "unknown"))


def read_ident(a: Adapter, m: Module) -> None:
    for did, label in IDENT_DIDS.items():
        try:
            rs = request(a, m.tx_id, bytes([0x22, did >> 8, did & 0xFF]))
        except AdapterError:
            continue
        for r in rs:
            if r.rx_id == m.rx_id and r.data[:3] == bytes([0x62, did >> 8, did & 0xFF]):
                val = r.data[3:]
                txt = val.decode("ascii", "ignore").strip("\x00 ")
                m.ident[label] = txt if txt.isprintable() and txt else val.hex().upper()
                break


def scan(a: Adapter, lo: int = 0x700, hi: int = 0x7FF, on_hit=None, on_progress=None) -> list[Module]:
    mods: list[Module] = []
    seen_rx: set[int] = set()
    for tx in range(lo, hi + 1):
        if on_progress:
            on_progress(tx)
        m = probe(a, tx)
        if m and m.rx_id not in seen_rx:
            seen_rx.add(m.rx_id)
            read_ident(a, m)
            mods.append(m)
            if on_hit:
                on_hit(m)
    return mods


def read_did(a: Adapter, tx_id: int, did: int) -> bytes:
    rs = request(a, tx_id, bytes([0x22, did >> 8, did & 0xFF]))
    if not rs:
        raise NoData("no response from module")
    r = rs[0]
    if r.negative:
        raise AdapterError(f"negative response: {r.nrc()}")
    return r.data[3:]


def read_dtcs(a: Adapter, tx_id: int, mask: int = 0xFF) -> list[tuple[str, int]]:
    """UDS 19 02 <mask>. Returns (dtc, status). The DTC is 3 bytes: SAE code + failure type."""
    rs = request(a, tx_id, bytes([0x19, 0x02, mask]), timeout=4.0)
    if not rs:
        raise NoData("no response from module")
    r = rs[0]
    if r.negative:
        raise AdapterError(f"negative response: {r.nrc()}")
    body = r.data[3:]  # 59 02 <availabilityMask> then 4-byte records
    out = []
    for i in range(0, len(body) - 3, 4):
        b1, b2, ftb, st = body[i : i + 4]
        code = f"{'PCBU'[b1 >> 6]}{(b1 >> 4) & 3}{b1 & 0xF:X}{b2:02X}"
        out.append((f"{code}-{ftb:02X}", st))
    return out
