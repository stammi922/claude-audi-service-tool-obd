"""VW TP 2.0 transport over an ELM327/STN adapter (OBDLink EX), 11-bit CAN 500k.

References (behaviour cross-checked against open implementations):
  * channel setup / params / framing: ecu_diagnostics vwtp.rs, I-CAN-hack/pq-flasher tp20.py,
    MartijnD92/PyVCDS vwtp.py
  * STN switches for raw TP 2.0: DaSonOfPoseidon/OBDCracker docs/elm327.md (same OBDLink EX fw)

Frame summary (tester side):
  setup     0x200       [dest, C0, 00, 10, rxLo, rxHi, 01]       DLC 7 (needs ATV1, else padded to 8)
  reply     0x200+dest  [xx, D0, 00, 03, txLo, txHi, 01]       -> tester sends on tx, listens on rx
  params    tx          A0 0F 8A FF 0A FF                       -> ECU answers A1 ...
  data      tx          op|seq + payload; op 0x1 last+ack wanted, 0x2 more/no ack,
                        0x0 block end+ack wanted, 0x3 last/no ack
  ack       both        B(seq+1)  (0x9_ = ack, not ready)
  keepalive tx          A3 -> A1 ...      disconnect  A8

The ELM is command/response only, so every frame we send doubles as a short listen
window (ATR1 + ATST). Frames the ECU sends inside that window are processed; replies to
'response pending' are collected by sending keep-alives.
"""
from __future__ import annotations

import time

from .adapter import Adapter, AdapterError

TESTER_RX = 0x300
SETUP_ID = 0x200
PARAMS = bytes([0xA0, 0x0F, 0x8A, 0xFF, 0x0A, 0xFF])

# Adapter configuration for raw TP 2.0. '?' replies (unsupported on plain ELM) are ignored.
CONFIG = ("ATSP6", "ATH1", "ATS0", "ATCAF0", "ATCFC0", "ATV1", "ATAT0", "ATR1", "ATST32", "STCMM1")


class TP20Error(AdapterError):
    pass


def configure(a: Adapter) -> None:
    for c in CONFIG:
        try:
            a.cmd(c)
        except AdapterError:
            pass


def parse_frames(lines: list[str]) -> list[tuple[int, bytes]]:
    """'300B1' -> (0x300, b'\\xb1'). 11-bit ids are 3 hex chars; ignore anything else."""
    out = []
    for l in lines:
        h = l.replace(" ", "").upper()
        if len(h) < 5 or len(h) % 2 == 0:
            continue
        try:
            out.append((int(h[:3], 16), bytes.fromhex(h[3:])))
        except ValueError:
            continue
    return out


class Channel:
    """One open TP 2.0 channel to a module identified by its TP 2.0 logical id."""

    def __init__(self, a: Adapter, dest: int):
        self.a = a
        self.dest = dest
        self.tx: int | None = None
        self.rx = TESTER_RX
        self.tx_seq = 0
        self.last_io = 0.0

    # -- low level ------------------------------------------------------
    def _send(self, can_id: int, data: bytes, timeout: float = 1.5) -> list[tuple[int, bytes]]:
        self.a.cmd(f"ATSH{can_id:03X}")
        lines = self.a.cmd(data.hex().upper(), timeout=timeout)
        self.last_io = time.time()
        if any("CAN ERROR" in l or "BUS ERROR" in l for l in lines):
            raise TP20Error(" ".join(lines))
        return parse_frames(lines)

    def open(self, retries: int = 2) -> "Channel":
        configure(self.a)
        self.a.cmd(f"ATCRA{SETUP_ID + self.dest:03X}")
        req = bytes([self.dest, 0xC0, 0x00, 0x10, TESTER_RX & 0xFF, TESTER_RX >> 8, 0x01])
        for _ in range(retries + 1):
            for cid, f in self._send(SETUP_ID, req):
                if cid == SETUP_ID + self.dest and len(f) >= 6:
                    if f[1] == 0xD0:
                        self.tx = (f[4] | (f[5] << 8)) & 0x7FF
                        self.rx = (f[2] | (f[3] << 8)) & 0x7FF or TESTER_RX
                        break
                    if f[1] in (0xD6, 0xD7, 0xD8):
                        raise TP20Error(f"channel refused: {f[1]:02X}")
            if self.tx is not None:
                break
        if self.tx is None:
            raise TP20Error(f"no reply to channel setup for logical id 0x{self.dest:02X}")
        self.a.cmd(f"ATCRA{self.rx:03X}")
        if not any(f[:1] == b"\xA1" for _, f in self._send(self.tx, PARAMS)):
            raise TP20Error("no A1 reply to parameter request")
        return self

    def close(self) -> None:
        if self.tx is not None:
            try:
                self._send(self.tx, b"\xA8", timeout=0.5)
            except AdapterError:
                pass
            self.tx = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    def keepalive(self) -> list[tuple[int, bytes]]:
        return self._send(self.tx, b"\xA3")

    # -- message level --------------------------------------------------
    def request(self, payload: bytes, timeout: float = 5.0) -> bytes:
        """Send one KWP2000 message (single frame) and return the ECU's reply payload.
        Handles ACKs, multi-frame replies and 0x7F .. 0x78 (response pending)."""
        if self.tx is None:
            raise TP20Error("channel not open")
        body = len(payload).to_bytes(2, "big") + payload
        if len(body) > 7:
            raise TP20Error("multi-frame requests are not needed for read-only services")
        frame = bytes([0x10 | self.tx_seq]) + body
        self.tx_seq = (self.tx_seq + 1) & 0xF
        incoming = self._send(self.tx, frame)

        buf = bytearray()
        need: int | None = None
        deadline = time.time() + timeout
        while time.time() < deadline:
            for cid, f in incoming:
                if cid != self.rx or not f:
                    continue
                op, seq = f[0] >> 4, f[0] & 0xF
                if op in (0xB, 0x9) or f[0] in (0xA1, 0xA3):
                    continue  # ack / not-ready / param or keepalive answer
                if f[0] == 0xA8:
                    self.tx = None
                    raise TP20Error("ECU closed the channel")
                if op in (0x0, 0x1, 0x2, 0x3):
                    data = f[1:]
                    if need is None:
                        need = int.from_bytes(data[:2], "big")
                        data = data[2:]
                    buf += data
                    if op in (0x0, 0x1):  # ACK requested
                        incoming = self._send(self.tx, bytes([0xB0 | ((seq + 1) & 0xF)]))
                        break
                    if need is not None and len(buf) >= need:
                        break
            else:
                incoming = []
            if need is not None and len(buf) >= need:
                msg = bytes(buf[:need])
                if len(msg) >= 3 and msg[0] == 0x7F and msg[2] == 0x78:
                    buf.clear()
                    need = None  # response pending: keep listening
                else:
                    return msg
            if not incoming:
                incoming = self.keepalive()  # also serves as a listen window
        raise TP20Error("timeout waiting for ECU reply")
