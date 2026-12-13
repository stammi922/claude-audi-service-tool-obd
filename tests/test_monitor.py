from audi_service.adapter import Adapter, _complete_lines


class FakeSerial:
    """Streams chunks like an STN in monitor mode; stops (STOPPED + prompt) on any input."""

    def __init__(self, chunks, ends_itself=False):
        self.chunks = list(chunks)
        self.ends_itself = ends_itself
        self.written = []
        self.stopped = False

    def reset_input_buffer(self):
        pass

    def write(self, b):
        self.written.append(b)
        if b == b"X":
            self.stopped = True

    def read(self, n):
        if self.stopped:
            self.stopped = False
            return b"STOPPED\r\r>"
        return self.chunks.pop(0) if self.chunks else b""


def adapter_with(ser):
    a = Adapter.__new__(Adapter)
    a.ser = ser
    a.timeout = 1.0
    return a


def test_complete_lines_drops_partial_tail():
    assert _complete_lines(b"300B1\r3001000025A\r3001") == ["300B1", "3001000025A"]


def test_monitor_stops_when_condition_met_and_interrupts():
    ser = FakeSerial([b"300B1\r", b"30010000", b"25A9B\r", b"300209\r"])
    a = adapter_with(ser)
    lines = a.monitor("100002109B|STM", stop=lambda ls: any(l.startswith("3001") for l in ls),
                      timeout=1.0)
    assert lines == ["300B1", "3001000025A9B"]
    assert ser.written[0] == b"100002109B|STM\r"
    assert ser.written[-1] == b"X"  # monitoring was interrupted


def test_monitor_returns_when_adapter_ends_itself():
    ser = FakeSerial([b"CAN ERROR\r\r>"])
    a = adapter_with(ser)
    assert a.monitor("STM", timeout=1.0) == ["CAN ERROR"]
    assert ser.written == [b"STM\r"]  # no interrupt needed
