"""VW TP 2.0 transport over an ELM327/STN adapter (OBDLink EX), 11-bit CAN 500k.

References (behaviour cross-checked against open implementations):
  * channel setup / params / framing: ecu_diagnostics vwtp.rs, I-CAN-hack/pq-flasher tp20.py,
    MartijnD92/PyVCDS vwtp.py
  * STN timing on the same OBDLink EX fw 5.12.4: DaSonOfPoseidon/OBDCracker
    docs/elm327.md and docs/design/tp20-stn-listen.md

Frame summary (tester side):
  setup     0x200       [dest, C0, 00, 10, rxLo, rxHi, 01]       DLC 7 (needs ATV1, else padded to 8)
  reply     0x200+dest  [xx, D0, 00, 03, txLo, txHi, 01]       -> tester sends on tx, listens on rx
  params    tx          A0 0F 8A FF 32 FF                       -> ECU answers A1 ...
  data      tx          op|seq + payload; op 0x1 last+ack wanted, 0x2 more/no ack,
                        0x0 block end+ack wanted, 0x3 last/no ack
  ack       both        B(seq+1)  (0x9_ = ack, not ready)
  keepalive tx          A3 -> A1 ...      disconnect  A8

What works on the R8 with an OBDLink EX (car tests 2026-12-13, see docs/learnings/01 and 02):
  * Raw CAN in user protocol B (STFAC ATPBC001 ATSPB, ATCAF0 ATV1) -- see CONFIG. In
    protocol 6 no module ever answered the 0x200 setup.
  * ATST05 only around the setup frame so A0 follows D0 quickly; ATCRA<rx> before A0.
  * ATAT1 (adaptive timing). ATAT0 with a fixed ATST let the ECU's ACK timeout expire.
  * Plain ATR1 send-and-listen: every frame we send doubles as a short listen window.
    STBC batching ('<frame>|STM') and STCMM 1 are opt-in (configure(batch=True)) and unused;
    the car tests that seemed to show they break TP 2.0 were confounded, so they are unproven.
  * An A3 keep-alive sent between the ECU's ACK and its answer can make it drop the channel.
    Send A3 only after an idle gap or while 'response pending' is outstanding.
  * A reply length word with bit 15 set means another record follows (multi-record
    identities); see Channel.records.
"""
from __future__ import annotations

import time

from .adapter import Adapter, AdapterError

TESTER_RX = 0x300
SETUP_ID = 0x200
USUAL_TX = 0x740  # id VW gateways hand the tester; used to close a stale channel before setup
# Block size 16, ACK timeout 100 ms, inter-frame gap 5 ms (0x32; PoloCornering needed this
# value on a module that rejected 1 ms).
PARAMS = bytes([0xA0, 0x0F, 0x8A, 0xFF, 0x32, 0xFF])
KEEPALIVE_IDLE = 0.8   # seconds without traffic before an A3 is allowed
LISTEN_WINDOW = 0.6    # seconds per send-and-listen

# Adapter configuration for raw TP 2.0. '?' replies (unsupported on plain ELM) are ignored.
# User protocol B = raw 11-bit CAN, variable DLC, 500 kbit/s. In ATSP6 (ISO 15765) the R8's
# gateway never answered channel setup; in protocol B it sends D0 (car test 2026-12-13).
CONFIG = ("STFAC", "ATPBC001", "ATSPB", "ATH1", "ATS0", "ATCAF0", "ATCFC0", "ATV1", "ATAT1", "ATR1", "ATST32")
# Receive timeout (x4 ms) for channel setup only: with ATST32 the gateway repeats D0 until A0
# arrives and the channel times out; with ATST05 the setup returns right after the first D0.
SETUP_ST = "ATST05"
DATA_ST = "ATST32"


class TP20Error(AdapterError):
    pass


def configure(a: Adapter, batch: bool = False) -> bool:
    """Set the adapter up for raw TP 2.0. Returns True if STN command batching is in use.
    Batching ('<frame>|STM', needs STCMM1) is opt-in: on the R8 in protocol B, STCMM1 caused
    CAN ERROR and batched setup got no D0 (car test 2026-12-13)."""
    for c in CONFIG:
        try:
            a.cmd(c)
        except AdapterError:
            pass
    if not batch:
        return False
    try:
        a.cmd("STCMM1")
        return a.cmd("STBC1")[:1] == ["OK"]
    except AdapterError:
        return False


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

    def __init__(self, a: Adapter, dest: int, batch: bool | None = None):
        self.a = a
        self.dest = dest
        self.batch = batch
        self.tx: int | None = None
        self.tx_id: int | None = None  # kept after close, for recording
        self.records: list[bytes] = []  # every record of the last reply (bit-15 chains)
        self.rx = TESTER_RX
        self.tx_seq = 0
        self.last_io = 0.0
        self._sh: int | None = None

    # -- low level ------------------------------------------------------
    def _header(self, can_id: int) -> None:
        if self._sh != can_id:  # avoid a serial round trip when the header is unchanged
            self.a.cmd(f"ATSH{can_id:03X}")
            self._sh = can_id

    def _xfer(self, can_id: int, data: bytes | None, done=None,
              window: float = LISTEN_WINDOW) -> list[tuple[int, bytes]]:
        """Send one frame (or nothing, to just listen) and return frames received.
        done(frames) -> True ends the listen early (batched mode)."""
        if self.batch:
            if data is not None:
                self._header(can_id)
                cmd = f"{data.hex().upper()}|STM"
            else:
                cmd = "STM"
            stop = (lambda lines: done(parse_frames(lines))) if done else None
            lines = self.a.monitor(cmd, stop=stop, timeout=window)
        else:
            if data is None:
                return []  # plain ELM cannot listen without sending
            self._header(can_id)
            lines = self.a.cmd(data.hex().upper(), timeout=max(window, 1.5))
        self.last_io = time.time()
        if any("CAN ERROR" in l or "BUS ERROR" in l for l in lines):
            raise TP20Error(" ".join(lines))
        return parse_frames(lines)

    def _from_ecu(self, frames):
        return [f for cid, f in frames if cid == self.rx and f]

    def open(self, retries: int = 2) -> "Channel":
        if self.batch is None:  # callers that already configured pass batch explicitly
            self.batch = configure(self.a)
        self._sh = None
        # The gateway allows one channel at a time; one left open by an aborted run makes it
        # ignore or refuse (D7) new setups. Close it first; no reply is expected.
        try:
            self.a.cmd("ATCRA")
            self._xfer(USUAL_TX, b"\xA8", window=0.2)
        except AdapterError:
            pass
        self.a.cmd(f"ATCRA{SETUP_ID + self.dest:03X}")
        req = bytes([self.dest, 0xC0, 0x00, 0x10, TESTER_RX & 0xFF, TESTER_RX >> 8, 0x01])
        reply_id = SETUP_ID + self.dest
        for _ in range(retries + 1):
            if not self.batch:
                self.a.cmd(SETUP_ST)
            frames = self._xfer(SETUP_ID, req, done=lambda fs: any(c == reply_id for c, _ in fs),
                                window=0.3)
            if not self.batch:
                self.a.cmd(DATA_ST)
            for cid, f in frames:
                if cid == reply_id and len(f) >= 6:
                    if f[1] == 0xD0:
                        self.tx = self.tx_id = (f[4] | (f[5] << 8)) & 0x7FF
                        self.rx = (f[2] | (f[3] << 8)) & 0x7FF or TESTER_RX
                        break
                    if f[1] in (0xD6, 0xD7, 0xD8):
                        raise TP20Error(f"channel refused: {f[1]:02X}")
            if self.tx is not None:
                break
        if self.tx is None:
            raise TP20Error(f"no reply to channel setup for logical id 0x{self.dest:02X}")
        # Narrow the filter to the ECU's id before A0: in protocol B a cleared ATCRA hid the A1
        # reply on 0x300 (car test 2026-12-13).
        self.a.cmd(f"ATCRA{self.rx:03X}")
        params = self._xfer(self.tx, PARAMS, done=lambda fs: any(f[:1] == b"\xA1" for _, f in fs))
        if not any(f[:1] == b"\xA1" for _, f in params):
            raise TP20Error("no A1 reply to parameter request")
        self.a.cmd(f"ATCRA{self.rx:03X}")
        return self

    def close(self) -> None:
        if self.tx is not None:
            try:
                self._xfer(self.tx, b"\xA8", window=0.2)
            except AdapterError:
                pass
            self.tx = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    def keepalive(self) -> list[tuple[int, bytes]]:
        return self._xfer(self.tx, b"\xA3", done=lambda fs: any(f[:1] == b"\xA1" for _, f in fs))

    def keepalive_if_idle(self) -> None:
        if self.tx is not None and time.time() - self.last_io > KEEPALIVE_IDLE:
            self.keepalive()

    # -- message level --------------------------------------------------
    @staticmethod
    def _needs_attention(frames) -> bool:
        """Stop listening once the ECU sends a frame that ends a block or the message."""
        return any(f and (f[0] >> 4) in (0x0, 0x1, 0x3) for _, f in frames)

    def _send_unacked(self, chunks: list[bytes]) -> None:
        """Send the leading frames of a multi-frame message back to back (op 0x2, no ACK).
        Plain ELM: responses off (ATR0) so the adapter does not wait ~ATST after each frame."""
        if not self.batch:
            self.a.cmd("ATR0")
        try:
            for c in chunks:
                frame = bytes([0x20 | self.tx_seq]) + c
                self.tx_seq = (self.tx_seq + 1) & 0xF
                if self.batch:
                    self._xfer(self.tx, frame, window=0.02)
                    continue
                self._header(self.tx)
                lines = self.a.cmd(frame.hex().upper())
                if any("CAN ERROR" in l or "BUS ERROR" in l for l in lines):
                    raise TP20Error(" ".join(lines))
            self.last_io = time.time()
        finally:
            if not self.batch:
                self.a.cmd("ATR1")

    def request(self, payload: bytes, timeout: float = 5.0) -> bytes:
        """Send one KWP2000 message and return the ECU's reply payload.
        Long messages go out as several frames: 0x2n (more follow, no ACK) ... then a final
        0x1n that the ECU acknowledges. Handles ACKs, multi-frame replies and 0x7F .. 0x78
        (response pending)."""
        if self.tx is None:
            raise TP20Error("channel not open")
        body = len(payload).to_bytes(2, "big") + payload
        chunks = [body[i:i + 7] for i in range(0, len(body), 7)]
        if len(chunks) > 15:  # block size negotiated in PARAMS (0x0F)
            raise TP20Error("message longer than one TP 2.0 block")
        self.keepalive_if_idle()
        if len(chunks) > 1:
            self._send_unacked(chunks[:-1])
        frame = bytes([0x10 | self.tx_seq]) + chunks[-1]
        self.tx_seq = (self.tx_seq + 1) & 0xF
        incoming = self._xfer(self.tx, frame, done=self._needs_attention)

        buf = bytearray()
        need: int | None = None
        more = False  # bit 15 of the length word: another record follows this one
        records: list[bytes] = []
        self.records = records
        pending = False
        deadline = time.time() + timeout
        while time.time() < deadline:
            ack_seq = None
            for f in self._from_ecu(incoming):
                op, seq = f[0] >> 4, f[0] & 0xF
                if op in (0xB, 0x9) or f[0] in (0xA1, 0xA3):
                    continue  # ack / not-ready / param or keepalive answer
                if f[0] == 0xA8:
                    closed_tx, self.tx = self.tx, None
                    if need is not None and len(buf) >= need:  # reply complete, then closed
                        msg = bytes(buf[:need])
                        if ack_seq is not None:
                            self._xfer(closed_tx, bytes([0xB0 | ((ack_seq + 1) & 0xF)]), window=0.1)
                        if not (len(msg) >= 3 and msg[0] == 0x7F and msg[2] == 0x78):
                            records.append(msg)
                            return records[0]
                    if records:  # closed after the last full record of a multi-record reply
                        return records[0]
                    raise TP20Error("ECU closed the channel")
                if op in (0x0, 0x1, 0x2, 0x3):
                    data = f[1:]
                    if need is not None and more and len(buf) >= need:
                        # previous record of a chain is complete; this frame starts the next one
                        records.append(bytes(buf[:need]))
                        buf.clear()
                        need, more = None, False
                    if need is None:
                        raw = int.from_bytes(data[:2], "big")
                        need, more = raw & 0x7FFF, bool(raw & 0x8000)
                        data = data[2:]
                    buf += data
                    if op in (0x0, 0x1):
                        ack_seq = seq
            if need is not None and len(buf) >= need and more:
                # One of several records (e.g. sub-component identities); keep listening.
                records.append(bytes(buf[:need]))
                buf.clear()
                need, more = None, False
                ack = bytes([0xB0 | ((ack_seq + 1) & 0xF)]) if ack_seq is not None else None
                incoming = self._xfer(self.tx, ack, done=self._needs_attention)
                continue
            if need is not None and len(buf) >= need:
                msg = bytes(buf[:need])
                if ack_seq is not None:  # acknowledge the final frame first
                    self._xfer(self.tx, bytes([0xB0 | ((ack_seq + 1) & 0xF)]), window=0.1)
                if len(msg) >= 3 and msg[0] == 0x7F and msg[2] == 0x78:
                    buf.clear()
                    need = None
                    pending = True
                    incoming = []
                else:
                    records.append(msg)
                    return records[0]
            elif ack_seq is not None:  # block end: ACK and keep listening for the rest
                incoming = self._xfer(self.tx, bytes([0xB0 | ((ack_seq + 1) & 0xF)]),
                                      done=self._needs_attention)
                continue
            if incoming and need is not None:
                incoming = self._xfer(self.tx, None, done=self._needs_attention)
                continue
            # Nothing useful arrived. Listen again; send A3 only when idle or while a
            # 'response pending' is outstanding (an A3 mid-answer can drop the channel).
            if self.batch and not (pending and time.time() - self.last_io > KEEPALIVE_IDLE):
                incoming = self._xfer(self.tx, None, done=self._needs_attention)
            else:
                incoming = self.keepalive()
        raise TP20Error("timeout waiting for ECU reply")
