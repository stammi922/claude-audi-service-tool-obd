"""audi-service: command line service tool for Audi/VAG cars via ELM327/OBDLink adapters."""
from __future__ import annotations

import argparse
import sys
import time

from . import __version__, kwp, obd, tp20, uds
from .adapter import Adapter, AdapterError, NoData


def _open(args) -> Adapter:
    return Adapter(args.port, args.baud).open()


def cmd_info(args) -> int:
    with _open(args) as a:
        print(f"Port:      {a.port} @ {a.baud} baud")
        for k in ("device", "chip", "elm", "serial"):
            if k in a.info:
                print(f"{k.capitalize():10} {a.info[k]}")
        v = a.voltage()
        print(f"Voltage:   {v} V" + ("  (no car / ignition off)" if v is not None and v < 6 else ""))
    return 0


def _connect_car(a: Adapter, proto: str) -> None:
    v = a.voltage()
    if v is not None and v < 6:
        raise AdapterError(f"Adapter sees {v} V - plug into the car's OBD port and switch ignition on.")
    print(f"Protocol: {a.set_protocol(proto)}")
    a.request("0100", timeout=10.0)  # triggers protocol search
    print(f"Connected: {' '.join(a.cmd('ATDP'))}")


def cmd_scan(args) -> int:
    with _open(args) as a:
        _connect_car(a, args.protocol)
        try:
            print("VIN:", obd.read_vin(a))
        except NoData:
            print("VIN: not reported")
        pids = obd.supported_pids(a)
        print(f"Supported PIDs ({len(pids)}):", " ".join(f"{p:02X}" for p in pids))
    return 0


def cmd_dtc(args) -> int:
    with _open(args) as a:
        _connect_car(a, args.protocol)
        res = obd.read_dtcs(a)
        for kind, codes in res.items():
            print(f"{kind.capitalize():10}", ", ".join(codes) if codes else "none")
    return 0


def cmd_clear(args) -> int:
    if not args.yes:
        if input("Clear all stored DTCs and freeze-frame data? Type 'yes': ") != "yes":
            print("Aborted.")
            return 1
    with _open(args) as a:
        _connect_car(a, args.protocol)
        print("Cleared." if obd.clear_dtcs(a) else "Car did not confirm clearing.")
    return 0


def cmd_live(args) -> int:
    names = args.pid or ["engine_rpm", "vehicle_speed", "coolant_temp"]
    try:
        pids = [obd.BY_NAME[n] for n in names]
    except KeyError as e:
        print(f"Unknown PID {e}. Choices: {', '.join(obd.BY_NAME)}", file=sys.stderr)
        return 2
    with _open(args) as a:
        _connect_car(a, args.protocol)
        try:
            while True:
                row = []
                for p in pids:
                    try:
                        row.append(f"{p.name}: {obd.read_pid(a, p):.1f} {p.unit}")
                    except NoData:
                        row.append(f"{p.name}: n/a")
                print(" | ".join(row), flush=True)
                time.sleep(args.interval)
        except KeyboardInterrupt:
            pass
    return 0


def _hex(v: str) -> int:
    return int(v, 16)


def _uds_session(args):
    a = _open(args)
    v = a.voltage()
    if v is not None and v < 6:
        a.close()
        raise AdapterError(f"Adapter sees {v} V - plug into the car's OBD port and switch ignition on.")
    uds.setup(a)
    return a


def cmd_modules(args) -> int:
    a = _uds_session(args)
    try:
        lo, hi = args.range
        print(f"Scanning CAN ids 0x{lo:03X}-0x{hi:03X} (read-only, ~0.15 s per id)...")

        def hit(m):
            print(f"\n[0x{m.tx_id:03X} -> 0x{m.rx_id:03X}] {m.name}")
            for k, v in m.ident.items():
                print(f"    {k}: {v}")

        def prog(tx):
            print(f"\r  0x{tx:03X}", end="", file=sys.stderr, flush=True)

        mods = uds.scan(a, lo, hi, on_hit=hit, on_progress=prog)
        print(f"\n\n{len(mods)} module(s) found.")
    finally:
        uds.teardown(a)
        a.close()
    return 0


def cmd_did(args) -> int:
    a = _uds_session(args)
    try:
        val = uds.read_did(a, args.module, args.did)
        txt = val.decode("ascii", "ignore")
        print(val.hex().upper(), f"({txt!r})" if txt.isprintable() else "")
    finally:
        uds.teardown(a)
        a.close()
    return 0


def cmd_uddtc(args) -> int:
    a = _uds_session(args)
    try:
        codes = uds.read_dtcs(a, args.module)
        if not codes:
            print("No DTCs.")
        for c, st in codes:
            print(f"{c}  status 0x{st:02X}")
    finally:
        uds.teardown(a)
        a.close()
    return 0


def _vag_session(args):
    a = _open(args)
    v = a.voltage()
    if v is not None and v < 6:
        a.close()
        raise AdapterError(f"Adapter sees {v} V - plug into the car's OBD port and switch ignition on.")
    tp20.configure(a)
    return a


def cmd_vag_scan(args) -> int:
    """Open (and immediately close) a TP 2.0 channel to each logical id; read identity of hits."""
    a = _vag_session(args)
    found = 0
    try:
        lo, hi = args.range
        print(f"TP 2.0 sweep, logical ids 0x{lo:02X}-0x{hi:02X} (read-only)...")
        for dest in range(lo, hi + 1):
            print(f"\r  0x{dest:02X}", end="", file=sys.stderr, flush=True)
            ch = tp20.Channel(a, dest)
            try:
                ch.open(retries=0)
            except tp20.TP20Error:
                continue
            found += 1
            tx = ch.tx
            try:
                kwp.start_session(ch)
                ident = kwp.read_ident(ch)["text"]
            except tp20.TP20Error as e:
                ident = f"(identity not readable: {e})"
            finally:
                ch.close()
            print(f"\n[0x{dest:02X}] tx 0x{tx:03X}  {ident}")
        print(f"\n\n{found} module(s) answered.")
    finally:
        a.close()
    return 0


def _with_channel(args, fn) -> int:
    a = _vag_session(args)
    try:
        with tp20.Channel(a, args.id) as ch:
            kwp.start_session(ch)
            fn(ch)
    finally:
        a.close()
    return 0


def cmd_vag_info(args) -> int:
    return _with_channel(args, lambda ch: print(kwp.read_ident(ch)["text"]))


def cmd_vag_dtc(args) -> int:
    def show(ch):
        dtcs = kwp.read_dtcs(ch)
        print("No fault codes stored." if not dtcs else "\n".join(map(str, dtcs)))
    return _with_channel(args, show)


def cmd_vag_blocks(args) -> int:
    def show(ch):
        for g in args.groups:
            try:
                vals = kwp.read_group(ch, g)
                print(f"Group {g:03d}: " + " | ".join(vals))
            except tp20.TP20Error as e:
                print(f"Group {g:03d}: {e}")
    return _with_channel(args, show)


def cmd_raw(args) -> int:
    with _open(args) as a:
        for c in args.commands:
            print(f"> {c}")
            try:
                for l in a.cmd(c, timeout=args.timeout):
                    print(l)
            except AdapterError as e:
                print(f"! {e}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="audi-service", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--port", help="serial port (default: auto-detect usbserial)")
    p.add_argument("--baud", type=int, help="baud rate (default: auto, OBDLink EX = 115200)")
    p.add_argument("--protocol", default="0", help="ATSP code, 0=auto 6=CAN11/500 5=KWP fast 4=KWP 5-baud")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="adapter info (works without a car)").set_defaults(fn=cmd_info)
    sub.add_parser("scan", help="connect to car: VIN + supported PIDs").set_defaults(fn=cmd_scan)
    sub.add_parser("dtc", help="read trouble codes").set_defaults(fn=cmd_dtc)
    c = sub.add_parser("clear", help="clear trouble codes")
    c.add_argument("-y", "--yes", action="store_true")
    c.set_defaults(fn=cmd_clear)
    l = sub.add_parser("live", help="live data, Ctrl-C to stop")
    l.add_argument("pid", nargs="*", help="e.g. engine_rpm vehicle_speed coolant_temp")
    l.add_argument("-i", "--interval", type=float, default=0.5)
    l.set_defaults(fn=cmd_live)
    m = sub.add_parser("modules", help="UDS scan of all control modules (read-only)")
    m.add_argument("--range", nargs=2, type=_hex, default=[0x700, 0x7FF], metavar=("LO", "HI"),
                   help="hex CAN request id range (default 700 7FF)")
    m.set_defaults(fn=cmd_modules)
    d = sub.add_parser("read-did", help="read one UDS data identifier from a module")
    d.add_argument("module", type=_hex, help="request id, hex, e.g. 7E0")
    d.add_argument("did", type=_hex, help="data identifier, hex, e.g. F190")
    d.set_defaults(fn=cmd_did)
    u = sub.add_parser("uds-dtc", help="read a module's UDS trouble codes")
    u.add_argument("module", type=_hex, help="request id, hex, e.g. 7E0")
    u.set_defaults(fn=cmd_uddtc)
    vs = sub.add_parser("vag-scan", help="find VAG modules via TP 2.0 (read-only)")
    vs.add_argument("--range", nargs=2, type=_hex, default=[0x00, 0xEF], metavar=("LO", "HI"),
                    help="hex TP 2.0 logical id range (default 00 EF; gateway is usually 1F)")
    vs.set_defaults(fn=cmd_vag_scan)
    for name, fn, hlp in (("vag-info", cmd_vag_info, "identity of one module"),
                          ("vag-dtc", cmd_vag_dtc, "fault codes of one module")):
        q = sub.add_parser(name, help=hlp + " (TP 2.0 logical id, hex)")
        q.add_argument("id", type=_hex)
        q.set_defaults(fn=fn)
    vb = sub.add_parser("vag-blocks", help="measuring blocks of one module")
    vb.add_argument("id", type=_hex)
    vb.add_argument("groups", type=int, nargs="+", help="group numbers, e.g. 1 2 3")
    vb.set_defaults(fn=cmd_vag_blocks)
    r = sub.add_parser("raw", help="send raw AT/ST/hex commands")
    r.add_argument("commands", nargs="+")
    r.add_argument("-t", "--timeout", type=float, default=3.0)
    r.set_defaults(fn=cmd_raw)
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except (AdapterError, NoData) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
