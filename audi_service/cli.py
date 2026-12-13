"""audi-service: command line service tool for Audi/VAG cars via ELM327/OBDLink adapters.

Every command that talks to the car is recorded in a local SQLite history
(default data/audi_service.sqlite, override with --db or AUDI_SERVICE_DB; --no-record to skip).
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import os

from . import __version__, coding, config, kwp, obd, store, tp20, uds
from .adapter import Adapter, AdapterError, NoData

CAR_COMMANDS = {"info", "scan", "dtc", "clear", "live", "modules", "read-did", "uds-dtc",
                "vag-scan", "vag-info", "vag-dtc", "vag-blocks", "vag-recode-same", "vag-clear", "raw", "init"}


def _open(args) -> Adapter:
    a = Adapter(args.port, args.baud).open()
    args.rec.attach_adapter(a)
    args.rec.voltage(a.voltage())
    return a


def _close(args, a: Adapter) -> None:
    if a.ser is None:  # already closed
        return
    try:
        args.rec.voltage(a.voltage(), end=True)
    except AdapterError:
        pass
    a.close()


def _require_power(args, a: Adapter) -> None:
    """Raise if the adapter is not powered by a car. Callers close the adapter."""
    v = a.voltage()
    if v is not None and v < 6:
        raise AdapterError(f"Adapter sees {v} V - plug into the car's OBD port and switch ignition on.")


def cmd_info(args) -> int:
    a = _open(args)
    try:
        print(f"Port:      {a.port} @ {a.baud} baud")
        for k in ("device", "chip", "elm", "serial"):
            if k in a.info:
                print(f"{k.capitalize():10} {a.info[k]}")
        v = a.voltage()
        print(f"Voltage:   {v} V" + ("  (no car / ignition off)" if v is not None and v < 6 else ""))
    finally:
        _close(args, a)
    return 0


def _connect_car(args, a: Adapter) -> int | None:
    _require_power(args, a)
    print(f"Protocol: {a.set_protocol(args.protocol)}")
    a.request("0100", timeout=10.0)  # triggers protocol search
    proto = " ".join(a.cmd("ATDP"))
    print(f"Connected: {proto}")
    args.rec.reading("obd", "obd:protocol", "OBD protocol", value_text=proto)
    return args.rec.module("can:7E0", name="Engine (OBD-II)", protocol="obd", can_tx=0x7E0, can_rx=0x7E8)


def cmd_scan(args) -> int:
    a = _open(args)
    try:
        mid = _connect_car(args, a)
        try:
            vin = obd.read_vin(a)
            print("VIN:", vin)
            args.rec.set_vehicle(vin, make="Audi")
            args.rec.reading("obd", "obd:09.02", "VIN", value_text=vin, module_id=mid)
        except NoData:
            print("VIN: not reported")
        pids = obd.supported_pids(a)
        txt = " ".join(f"{p:02X}" for p in pids)
        print(f"Supported PIDs ({len(pids)}):", txt)
        args.rec.reading("obd", "obd:supported_pids", "Supported PIDs", len(pids), txt, module_id=mid)
    finally:
        _close(args, a)
    return 0


def cmd_dtc(args) -> int:
    a = _open(args)
    try:
        mid = _connect_car(args, a)
        res = obd.read_dtcs(a)
        codes = []
        for kind, lst in res.items():
            print(f"{kind.capitalize():10}", ", ".join(lst) if lst else "none")
            codes += [{"code": c, "kind": kind} for c in lst]
        args.rec.dtcs("obd", codes, module_id=mid)
    finally:
        _close(args, a)
    return 0


def cmd_clear(args) -> int:
    if not args.yes:
        if input("Clear all stored DTCs and freeze-frame data? Type 'yes': ") != "yes":
            print("Aborted.")
            return 1
    a = _open(args)
    try:
        mid = _connect_car(args, a)
        ok = obd.clear_dtcs(a)
        print("Cleared." if ok else "Car did not confirm clearing.")
        args.rec.action("clear_dtc", module_id=mid, description="OBD-II mode 04",
                        request_hex="04", result="ok" if ok else "error", approved_by="owner (CLI prompt)")
    finally:
        _close(args, a)
    return 0


def cmd_live(args) -> int:
    names = args.pid or ["engine_rpm", "vehicle_speed", "coolant_temp"]
    try:
        pids = [obd.BY_NAME[n] for n in names]
    except KeyError as e:
        print(f"Unknown PID {e}. Choices: {', '.join(obd.BY_NAME)}", file=sys.stderr)
        return 2
    a = _open(args)
    try:
        mid = _connect_car(args, a)
        n = 0
        while args.count == 0 or n < args.count:
            row = []
            for p in pids:
                try:
                    val = obd.read_pid(a, p)
                    row.append(f"{p.name}: {val:.1f} {p.unit}")
                    args.rec.reading("obd", f"obd:01.{p.code:02X}", p.name, val, unit=p.unit, module_id=mid)
                except NoData:
                    row.append(f"{p.name}: n/a")
            print(" | ".join(row), flush=True)
            n += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        _close(args, a)
    return 0


def _hex(v: str) -> int:
    return int(v, 16)


def _uds_session(args):
    a = _open(args)
    try:
        _require_power(args, a)
        uds.setup(a)
    except BaseException:
        _close(args, a)
        raise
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
            mid = args.rec.module(f"uds:{m.tx_id:03X}", name=m.name, protocol="uds",
                                  can_tx=m.tx_id, can_rx=m.rx_id)
            args.rec.ident(mid, raw=json.dumps(m.ident), part_number=m.ident.get("Part number"),
                           sw_version=m.ident.get("Software version"))

        def prog(tx):
            print(f"\r  0x{tx:03X}", end="", file=sys.stderr, flush=True)

        mods = uds.scan(a, lo, hi, on_hit=hit, on_progress=prog)
        print(f"\n\n{len(mods)} module(s) found.")
        args.rec.reading("uds", "uds:scan_count", f"UDS modules 0x{lo:03X}-0x{hi:03X}", len(mods))
    finally:
        uds.teardown(a)
        _close(args, a)
    return 0


def cmd_did(args) -> int:
    a = _uds_session(args)
    try:
        val = uds.read_did(a, args.module, args.did)
        txt = val.decode("ascii", "ignore")
        print(val.hex().upper(), f"({txt!r})" if txt.isprintable() else "")
        mid = args.rec.module(f"uds:{args.module:03X}", protocol="uds", can_tx=args.module)
        args.rec.reading("uds-did", f"uds:did:{args.did:04X}", None, value_text=txt if txt.isprintable() else None,
                         raw=val.hex().upper(), module_id=mid)
    finally:
        uds.teardown(a)
        _close(args, a)
    return 0


def cmd_uddtc(args) -> int:
    a = _uds_session(args)
    try:
        codes = uds.read_dtcs(a, args.module)
        print("No DTCs." if not codes else "\n".join(f"{c}  status 0x{st:02X}" for c, st in codes))
        mid = args.rec.module(f"uds:{args.module:03X}", protocol="uds", can_tx=args.module)
        args.rec.dtcs("uds", [{"code": c, "status": st} for c, st in codes], module_id=mid)
    finally:
        uds.teardown(a)
        _close(args, a)
    return 0


def _vag_session(args):
    a = _open(args)
    try:
        _require_power(args, a)
        a.tp20_batch = tp20.configure(a)
    except BaseException:
        _close(args, a)
        raise
    args.rec.reading("adapter", "adapter:stn_batching", "STN batching (STBC)", int(a.tp20_batch))
    return a


def _record_ident(args, dest: int, tx: int | None, ident: dict) -> int | None:
    mid = args.rec.module(f"tp20:{dest:02X}", protocol="tp20-kwp", can_tx=tx,
                          name=ident.get("component") or None)
    fields = {k: ident.get(k) for k in ("part_number", "sw_version", "component", "coding",
                                         "coding_type", "wsc_field")}
    args.rec.ident(mid, raw=ident.get("raw"), **fields)
    return mid


def _print_ident(ident: dict) -> None:
    if "coding" in ident:
        print(f"  Part number: {ident['part_number']}   SW: {ident['sw_version']}")
        print(f"  Component:   {ident['component']}")
        print(f"  Coding:      {ident['coding']:07d}  (type 0x{ident['coding_type']:02X})")
    else:
        print(f"  {ident['text']}")
        print("  (identity layout not recognised; coding not parsed)")


def cmd_vag_scan(args) -> int:
    """Open (and immediately close) a TP 2.0 channel to each logical id; read identity of hits."""
    a = _vag_session(args)
    found = 0
    try:
        lo, hi = args.range
        print(f"TP 2.0 sweep, logical ids 0x{lo:02X}-0x{hi:02X} (read-only)...")
        for dest in range(lo, hi + 1):
            print(f"\r  0x{dest:02X}", end="", file=sys.stderr, flush=True)
            ch = tp20.Channel(a, dest, batch=a.tp20_batch)
            try:
                ch.open(retries=0)
            except tp20.TP20Error:
                continue
            found += 1
            tx = ch.tx
            ident: dict = {}
            try:
                kwp.start_session(ch)
                ident = kwp.read_ident(ch)
            except tp20.TP20Error as e:
                ident = {"text": f"(identity not readable: {e})"}
            finally:
                ch.close()
            print(f"\n[0x{dest:02X}] tx 0x{tx:03X}")
            _print_ident(ident)
            _record_ident(args, dest, tx, ident)
        print(f"\n\n{found} module(s) answered.")
        args.rec.reading("tp20", "tp20:scan_count", f"TP 2.0 modules 0x{lo:02X}-0x{hi:02X}", found)
    finally:
        _close(args, a)
    return 0


def _with_channel(args, fn) -> int:
    a = _vag_session(args)
    try:
        with tp20.Channel(a, args.id, batch=a.tp20_batch) as ch:
            kwp.start_session(ch)
            mid = args.rec.module(f"tp20:{args.id:02X}", protocol="tp20-kwp", can_tx=ch.tx)
            fn(ch, mid)
    finally:
        _close(args, a)
    return 0


def cmd_vag_info(args) -> int:
    def show(ch, mid):
        ident = kwp.read_ident(ch)
        _print_ident(ident)
        _record_ident(args, args.id, ch.tx, ident)
    return _with_channel(args, show)


def cmd_vag_dtc(args) -> int:
    def show(ch, mid):
        dtcs = kwp.read_dtcs(ch)
        print("No fault codes stored." if not dtcs else "\n".join(map(str, dtcs)))
        args.rec.dtcs("kwp", [{"code": f"{d.code:05d}", "status": d.status} for d in dtcs], module_id=mid)
    return _with_channel(args, show)


def cmd_vag_blocks(args) -> int:
    def show(ch, mid):
        for g in args.groups:
            try:
                vals = kwp.read_group(ch, g)
                print(f"Group {g:03d}: " + " | ".join(vals))
                for i, v in enumerate(vals, 1):
                    num = None
                    if not v.startswith("raw"):
                        try:
                            num = float(v.split()[0])
                        except ValueError:
                            pass
                    unit = v.split()[1] if num is not None and len(v.split()) > 1 else None
                    args.rec.reading("kwp-block", f"kwp:block:{g:03d}:{i}", None, num, v, unit,
                                     module_id=mid)
            except tp20.TP20Error as e:
                print(f"Group {g:03d}: {e}")
                args.rec.reading("kwp-block", f"kwp:block:{g:03d}", None, value_text=f"error: {e}",
                                 module_id=mid)
    return _with_channel(args, show)


def cmd_vag_recode_same(args) -> int:
    """Write a module's own coding back to it (dry run unless --send)."""
    try:
        expect = int(args.expect, 10)
    except ValueError:
        print("--expect takes the 7-digit coding as shown by vag-info, e.g. 0422426", file=sys.stderr)
        return 2
    a = _vag_session(args)
    try:
        result = coding.recode_same(a, args.id, expect, do_send=args.send, rec=args.rec)
    finally:
        _close(args, a)
    return 0 if result in ("dry-run", "ok") else 1


def cmd_vag_clear(args) -> int:
    """Clear one module's fault codes (shows them and asks for a typed confirmation)."""
    a = _vag_session(args)
    try:
        result = coding.clear_dtcs(a, args.id, rec=args.rec)
    finally:
        _close(args, a)
    return 0 if result in ("ok", "none") else 1


def cmd_init(args) -> int:
    """First run: create .env and the database, then discover adapter, VIN and module roles."""
    import shutil
    from datetime import date

    from . import discover
    from .adapter import find_port

    def emit(e: dict) -> None:
        if args.json:
            print(json.dumps(e), flush=True)
        elif e["state"] != "run" or e["step"] != "modules":
            mark = {"run": "..", "ok": "ok", "warn": "!!", "fail": "XX"}[e["state"]]
            print(f"[{mark}] {e['text']}", flush=True)

    env_path = config.ENV_PATH
    if not env_path.exists():
        if config.EXAMPLE_PATH.exists():
            shutil.copy(config.EXAMPLE_PATH, env_path)
        else:
            env_path.write_text("")
    emit({"step": "files", "state": "ok", "text": f"Settings in {env_path}, history in {args.db}"})
    found = {"AUDI_SERVICE_DB": args.db}
    if args.no_car:
        config.save(found, env_path)
        return 0
    port = args.port or find_port()
    if not port:
        emit({"step": "adapter", "state": "fail",
              "text": "No adapter found. Plug the OBDLink into USB (and the car), then run setup again."})
        config.save(found, env_path)
        return 1
    args.port = port
    failed = []

    def track(e: dict) -> None:
        if e["state"] == "fail":
            failed.append(e["step"])
        emit(e)

    a = _open(args)
    try:
        lo, hi = args.range
        found.update(discover.run(a, track, lo, hi,
                                  on_ident=lambda dest, tx, ident: _record_ident(args, dest, tx, ident)))
    finally:
        _close(args, a)
    if found.get("AUDI_SERVICE_VIN"):
        args.rec.set_vehicle(found["AUDI_SERVICE_VIN"], make="Audi")
    if not failed:
        found["AUDI_SERVICE_SETUP_DONE"] = date.today().isoformat()
    config.save({k: v for k, v in found.items() if v}, env_path)
    emit({"step": "done", "state": "fail" if failed else "ok",
          "text": "Setup stopped early; fix the step above and run it again." if failed
          else f"Setup done. Values saved to {env_path}."})
    return 1 if failed else 0


def cmd_ui(args) -> int:
    from .ui.server import serve
    serve(args.db, port=args.ui_port, open_browser=not args.no_open)
    return 0


def cmd_raw(args) -> int:
    a = _open(args)
    try:
        for c in args.commands:
            print(f"> {c}")
            try:
                for l in a.cmd(c, timeout=args.timeout):
                    print(l)
            except AdapterError as e:
                print(f"! {e}")
    finally:
        _close(args, a)
    return 0


# -- knowledge commands (no car needed) -------------------------------------
def cmd_note(args) -> int:
    nid = args.store.note(args.text, kind=args.kind, shareable=args.share)
    print(f"Note {nid} saved.")
    return 0


def cmd_finding(args) -> int:
    s = args.store
    if args.action == "add":
        fid = s.finding(args.title, body=args.body or "", status=args.status, topic=args.topic or "",
                        confidence=args.confidence or "", sources="\n".join(args.source or []),
                        shareable=args.share)
        print(f"Finding {fid} saved.")
    elif args.action == "set":
        s.db.execute("UPDATE finding SET status = ?, updated_at = ? WHERE id = ?",
                     (args.status, store.now(), args.id))
        s.db.commit()
        print(f"Finding {args.id} -> {args.status}")
    else:
        for r in s.q("SELECT id, status, confidence, shareable, topic, title FROM finding ORDER BY id"):
            share = "shared" if r["shareable"] else "private"
            print(f"[{r['id']:3}] {r['status']:<10} {r['confidence'] or '':<16} {share:<7} "
                  f"{r['topic'] or '':<6} {r['title']}")
    return 0


def cmd_db(args) -> int:
    s = args.store
    if args.action == "path":
        print(s.path.resolve())
    elif args.action == "sessions":
        for r in s.q("SELECT s.id, s.started_at, s.source, s.result, s.voltage_start, s.command,"
                     " (SELECT count(*) FROM reading WHERE session_id = s.id) AS n_read,"
                     " (SELECT count(*) FROM dtc_read WHERE session_id = s.id) AS n_dtc"
                     " FROM session s ORDER BY s.id DESC LIMIT ?", args.limit):
            v = f"{r['voltage_start']:.1f}V" if r["voltage_start"] is not None else "  -  "
            print(f"[{r['id']:4}] {r['started_at'][:19]} {r['source']:<8} {r['result'] or '':<6} {v:>6}"
                  f"  readings {r['n_read']:3}  dtc-reads {r['n_dtc']}  {r['command'] or ''}")
    elif args.action == "show":
        sid = args.id or s.q("SELECT max(id) AS id FROM session")[0]["id"]
        sess = s.q("SELECT * FROM session WHERE id = ?", sid)
        if not sess:
            print(f"No session {sid}.")
            return 1
        print(store.dumps(dict(sess[0])))
        for title, sql in (("Readings", "SELECT ts, locator, key, name, value_num, value_text, unit"
                                        " FROM v_readings WHERE session_id = ? ORDER BY ts"),
                           ("Fault-code reads", "SELECT ts, locator, source, count, code, kind, status"
                                                " FROM v_dtc_history WHERE session_id = ?"),
                           ("Notes", "SELECT ts, kind, text FROM note WHERE session_id = ?")):
            rows = s.q(sql, sid)
            if rows:
                print(f"\n{title}:")
                for r in rows:
                    print("  " + "  ".join("" if v is None else str(v) for v in tuple(r)))
    elif args.action == "export":
        data = s.export_shareable(include_readings=args.readings)
        text = store.dumps(data)
        if args.out:
            with open(args.out, "w") as f:
                f.write(text + "\n")
            print(f"Wrote anonymised export to {args.out}")
        else:
            print(text)
    elif args.action == "backfill":
        from .backfill import backfill
        print(backfill(s))
    return 0


def main(argv=None) -> int:
    config.apply(config.ENV_PATH)  # local .env: port, VIN, DB path, module roles
    p = argparse.ArgumentParser(prog="audi-service", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    port = os.environ.get("AUDI_SERVICE_PORT") or None
    p.add_argument("--port", default=port if port and os.path.exists(port) else None,
                   help="serial port (default: AUDI_SERVICE_PORT from .env, else auto-detect usbserial)")
    p.add_argument("--baud", type=int, help="baud rate (default: auto, OBDLink EX = 115200)")
    p.add_argument("--protocol", default="0", help="ATSP code, 0=auto 6=CAN11/500 5=KWP fast 4=KWP 5-baud")
    p.add_argument("--db", default=os.environ.get("AUDI_SERVICE_DB") or str(store.DEFAULT_PATH),
                   help="history database (SQLite; default AUDI_SERVICE_DB from .env)")
    p.add_argument("--no-record", action="store_true", help="do not record this run")
    p.add_argument("--note", help="attach an observation to this run's session")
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
    l.add_argument("-n", "--count", type=int, default=0, help="stop after N rows (0 = until Ctrl-C)")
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
    for name, fn, hlp in (("vag-info", cmd_vag_info, "identity and coding of one module"),
                          ("vag-dtc", cmd_vag_dtc, "fault codes of one module")):
        q = sub.add_parser(name, help=hlp + " (TP 2.0 logical id, hex)")
        q.add_argument("id", type=_hex)
        q.set_defaults(fn=fn)
    vb = sub.add_parser("vag-blocks", help="measuring blocks of one module")
    vb.add_argument("id", type=_hex)
    vb.add_argument("groups", type=int, nargs="+", help="group numbers, e.g. 1 2 3")
    vb.set_defaults(fn=cmd_vag_blocks)
    rc = sub.add_parser("vag-recode-same",
                        help="write a module's own coding back to it (dry run unless --send)")
    rc.add_argument("id", type=_hex, help="TP 2.0 logical id, hex (R8 tire pressure: 29)")
    rc.add_argument("--expect", required=True, help="the coding vag-info shows, e.g. 0422426")
    rc.add_argument("--send", action="store_true",
                    help="really write (asks for a typed confirmation first)")
    rc.set_defaults(fn=cmd_vag_recode_same)
    vc = sub.add_parser("vag-clear", help="clear one module's fault codes (asks first)")
    vc.add_argument("id", type=_hex, help="TP 2.0 logical id, hex")
    vc.set_defaults(fn=cmd_vag_clear)
    ui = sub.add_parser("ui", help="local status page in the browser")
    ui.add_argument("--port", dest="ui_port", type=int, default=8742)
    ui.add_argument("--no-open", action="store_true", help="do not open the browser")
    ui.set_defaults(fn=cmd_ui)
    r = sub.add_parser("raw", help="send raw AT/ST/hex commands")
    r.add_argument("commands", nargs="+")
    r.add_argument("-t", "--timeout", type=float, default=3.0)
    r.set_defaults(fn=cmd_raw)

    n = sub.add_parser("note", help="record an observation (e.g. after a drive)")
    n.add_argument("text")
    n.add_argument("--kind", default="observation", help="observation | drive | warning | work | parts")
    n.add_argument("--share", action="store_true", help="include in anonymised exports")
    n.set_defaults(fn=cmd_note)
    f = sub.add_parser("finding", help="manage findings (conclusions worth keeping or sharing)")
    f.add_argument("action", choices=["list", "add", "set"])
    f.add_argument("--id", type=int)
    f.add_argument("--title")
    f.add_argument("--body")
    f.add_argument("--status", default="hypothesis", choices=["hypothesis", "confirmed", "refuted", "open"])
    f.add_argument("--confidence", help="measured | multiple-sources | single-source | inference")
    f.add_argument("--topic")
    f.add_argument("--source", action="append", help="URL or document reference (repeatable)")
    f.add_argument("--share", action="store_true")
    f.set_defaults(fn=cmd_finding)
    it = sub.add_parser("init", help="first-run setup: .env, database, discover adapter, VIN and modules (read-only)")
    it.add_argument("--json", action="store_true", help="one JSON progress event per line (for the status page)")
    it.add_argument("--no-car", action="store_true", help="only create .env and the database")
    it.add_argument("--range", nargs=2, type=_hex, default=[0x00, 0xEF], metavar=("LO", "HI"),
                    help="hex TP 2.0 logical id range to sweep (default 00 EF)")
    it.set_defaults(fn=cmd_init)
    db = sub.add_parser("db", help="inspect the history database")
    db.add_argument("action", choices=["path", "sessions", "show", "export", "backfill"])
    db.add_argument("--id", type=int, help="session id for 'show' (default: latest)")
    db.add_argument("-n", "--limit", type=int, default=20)
    db.add_argument("--out", help="file for 'export'")
    db.add_argument("--readings", action="store_true", help="include readings in 'export'")
    db.set_defaults(fn=cmd_db)

    args = p.parse_args(argv)
    st = store.Store(args.db) if not (args.no_record and args.cmd in CAR_COMMANDS) else None
    args.store = st
    args.rec = store.Recorder(st if args.cmd in CAR_COMMANDS else None,
                              command="audi-service " + " ".join(argv if argv is not None else sys.argv[1:]),
                              tool_version=__version__)
    if args.note:
        args.rec.note(args.note)
    try:
        rc = args.fn(args)
        args.rec.finish("ok" if rc == 0 else "error")
        return rc
    except KeyboardInterrupt:
        args.rec.finish("interrupted")
        return 130
    except (AdapterError, NoData, tp20.TP20Error) as e:
        args.rec.finish("error", str(e))
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        if st:
            st.close()


if __name__ == "__main__":
    raise SystemExit(main())
