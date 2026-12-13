"""Low-level driver for ELM327 / STN (OBDLink) serial adapters."""
from __future__ import annotations

import glob
import time

import serial

DEFAULT_BAUDS = (115200, 38400, 500000, 9600)


class AdapterError(Exception):
    pass


class NoData(AdapterError):
    """Adapter is fine but the car did not answer."""


def find_port() -> str | None:
    """Prefer an OBDLink/FTDI style usbserial port."""
    ports = sorted(glob.glob("/dev/cu.usbserial*")) + sorted(glob.glob("/dev/ttyUSB*"))
    return ports[0] if ports else None


class Adapter:
    def __init__(self, port: str | None = None, baud: int | None = None, timeout: float = 3.0):
        self.port = port or find_port()
        if not self.port:
            raise AdapterError("No USB serial adapter found. Plug in the OBDLink EX or pass --port.")
        self.baud = baud
        self.timeout = timeout
        self.ser: serial.Serial | None = None
        self.is_stn = False
        self.info: dict[str, str] = {}

    # -- connection -------------------------------------------------
    def open(self) -> "Adapter":
        bauds = (self.baud,) if self.baud else DEFAULT_BAUDS
        for b in bauds:
            try:
                self.ser = serial.Serial(self.port, b, timeout=0.2)
            except serial.SerialException as e:
                raise AdapterError(f"Cannot open {self.port}: {e}") from e
            self.ser.reset_input_buffer()
            try:
                out = self.cmd("ATZ", timeout=2.5)
            except AdapterError:
                out = []
            if any("ELM" in l for l in out):
                self.baud = b
                break
            self.ser.close()
            self.ser = None
        if not self.ser:
            raise AdapterError(f"Adapter on {self.port} did not answer at {bauds}.")
        self.cmd("ATE0")
        self.cmd("ATL0")
        self.cmd("ATS0")  # no spaces in responses
        self.cmd("ATH1")  # show headers
        self.cmd("ATCAF1")
        self._read_info()
        return self

    def close(self) -> None:
        if self.ser:
            self.ser.close()
            self.ser = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *a):
        self.close()

    def _read_info(self) -> None:
        self.info["elm"] = " ".join(self.cmd("ATI"))
        try:
            sti = " ".join(self.cmd("STI"))
            if sti and "?" not in sti:
                self.is_stn = True
                self.info["chip"] = sti
                self.info["device"] = " ".join(self.cmd("STDI"))
                self.info["serial"] = " ".join(self.cmd("STSN"))
        except AdapterError:
            pass

    # -- commands ---------------------------------------------------
    def cmd(self, command: str, timeout: float | None = None) -> list[str]:
        """Send a command, return response lines (echo/prompt stripped)."""
        assert self.ser
        self._io("tx", command)
        self.ser.reset_input_buffer()
        self.ser.write((command + "\r").encode())
        buf = b""
        end = time.time() + (timeout or self.timeout)
        while time.time() < end:
            chunk = self.ser.read(256)
            if chunk:
                buf += chunk
                if buf.rstrip().endswith(b">"):
                    break
        else:
            self._io("rx", "<timeout>")
            raise AdapterError(f"Timeout waiting for reply to {command!r}")
        text = buf.decode("ascii", "ignore").replace(">", "")
        lines = [l.strip() for l in text.replace("\n", "\r").split("\r") if l.strip()]
        if lines and lines[0].upper() == command.upper():
            lines = lines[1:]
        self._io("rx", " | ".join(lines))
        return lines

    def _io(self, direction: str, text: str) -> None:
        """Optional traffic hook (set by the recorder); never lets logging break I/O."""
        hook = getattr(self, "on_io", None)
        if hook:
            try:
                hook(direction, text)
            except Exception:
                pass

    def monitor(self, command: str, stop=None, timeout: float = 1.0) -> list[str]:
        """Run a command that keeps streaming (e.g. STN 'STM', or a batched '<frame>|STM')
        and collect complete lines until stop(lines) is true or the timeout ends.
        Any character stops STN monitoring; we then wait for the '>' prompt."""
        assert self.ser
        self._io("tx", command)
        self.ser.reset_input_buffer()
        self.ser.write((command + "\r").encode())
        buf = b""
        end = time.time() + timeout
        ended_by_adapter = False
        while time.time() < end:
            chunk = self.ser.read(256)
            if not chunk:
                continue
            buf += chunk
            if b">" in chunk:
                ended_by_adapter = True
                break
            if stop and stop(_complete_lines(buf, command)):
                break
        if not ended_by_adapter:
            self.ser.write(b"X")
            end = time.time() + 1.0
            while time.time() < end:
                buf += self.ser.read(256)
                if buf.rstrip().endswith(b">"):
                    break
        text = buf.decode("ascii", "ignore").replace(">", "") + "\r"
        lines = [l for l in _complete_lines(text.encode(), command) if l.upper() != "STOPPED"]
        self._io("rx", " | ".join(lines))
        return lines


    def voltage(self) -> float | None:
        try:
            return float(self.cmd("ATRV")[0].rstrip("Vv"))
        except (ValueError, IndexError, AdapterError):
            return None

    def set_protocol(self, proto: str = "0") -> str:
        """ATSP code: 0 auto, 6 CAN 11/500, 7 CAN 29/500, 5 KWP fast, 4 KWP 5-baud, 3 ISO9141."""
        self.cmd(f"ATSP{proto}")
        return " ".join(self.cmd("ATDP"))

    def request(self, hexcmd: str, timeout: float | None = None) -> list[bytes]:
        """Send an OBD/UDS request (hex), return data bytes of each response frame
        with the CAN header stripped (ATH1). Raises NoData if the car is silent."""
        lines = self.cmd(hexcmd, timeout=timeout or 6.0)
        joined = " ".join(lines).upper()
        for bad in ("NO DATA", "UNABLE TO CONNECT", "BUS INIT", "CAN ERROR", "BUS BUSY", "?"):
            if bad in joined:
                raise NoData(joined)
        out = []
        for l in lines:
            if l.upper().startswith(("SEARCHING", "STOPPED")):
                continue
            l = l.replace(" ", "")
            l = l[3:] if len(l) % 2 else l[8:]  # strip 11-bit (3 hex) or 29-bit (8 hex) CAN id
            if l and _is_hex([l]):
                out.append(bytes.fromhex(l))
        if not out:
            raise NoData(joined or "empty reply")
        return out


def _is_hex(lines: list[str]) -> bool:
    try:
        for l in lines:
            bytes.fromhex(l.replace(" ", ""))
        return bool(lines)
    except ValueError:
        return False


def _complete_lines(buf: bytes, command: str = "") -> list[str]:
    """Lines terminated by CR/LF; a trailing partial line is left out."""
    text = buf.decode("ascii", "ignore").replace(">", "").replace("\n", "\r")
    parts = text.split("\r")[:-1]
    lines = [l.strip() for l in parts if l.strip()]
    if lines and lines[0].upper() == command.upper():
        lines = lines[1:]
    return lines
