"""Local status page for audi-service (`audi-service ui`).

Serves one page plus a small JSON API on 127.0.0.1. Status and history come from the SQLite
history database. Every action that talks to the car runs the existing CLI as a subprocess,
so the same safeguards (typed confirmations, voltage floor, read-back) and the same
recording apply. Only one action runs at a time, and the serial port is held only while it
runs.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import config, store
from ..kwp import ident_fallback

STATIC = Path(__file__).with_name("static")
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2", ".svg": "image/svg+xml"}
HEX_ID = re.compile(r"^[0-9A-Fa-f]{2}$")
CODING = re.compile(r"^\d{7}$")


# -- actions ------------------------------------------------------------------
def settings() -> dict[str, str]:
    """Current .env values, re-read on every call so a finished setup shows up without a restart."""
    return {**{k: v for k, v in os.environ.items() if k.startswith("AUDI_SERVICE_")}, **config.load(config.ENV_PATH)}


def build_commands(action: str, mid: str | None = None, groups: list[int] | None = None,
                   expect: str | None = None, roles: dict | None = None) -> tuple[list[list[str]], str | None]:
    """Map a UI action to CLI argument lists and the stdin confirmation word it needs.
    Raises ValueError for anything the page is not allowed to ask for."""
    roles = config.roles(settings()) if roles is None else roles
    if action == "check":
        return [["info"]] + ([["vag-info", roles["gateway"]]] if roles.get("gateway") else []), None
    if action == "scan":
        return [["vag-scan"]], None
    if action == "setup":  # read-only discovery; writes only the local .env
        return [["init", "--json"]], None
    if mid is None or not HEX_ID.match(mid):
        raise ValueError("module id must be two hex digits")
    mid = mid.upper()
    if action == "refresh":
        if mid == roles.get("tpms"):  # fault codes, the four stored sensor IDs, spare slot, sensor heard now
            return [["vag-dtc", mid], ["vag-blocks", mid, "3", "6", "9", "12", "15", "16"]], None
        if mid in roles.get("engines", []) and roles.get("oil_group"):
            # identity, fault codes, oil level with coolant (004) and idle (011) for context
            return [["vag-info", mid], ["vag-dtc", mid],
                    ["vag-blocks", mid, "4", str(roles["oil_group"]), "11"]], None
        return [["vag-info", mid], ["vag-dtc", mid]], None
    if action == "ident":
        return [["vag-info", mid]], None
    if action == "dtc":
        return [["vag-dtc", mid]], None
    if action == "blocks":
        gs = [g for g in (groups or []) if isinstance(g, int) and 0 < g < 256][:8]
        if not gs:
            raise ValueError("pick 1 to 8 measuring groups between 1 and 255")
        return [["vag-blocks", mid, *map(str, gs)]], None
    if action in ("recode-dry", "recode"):
        if expect is None or not CODING.match(expect):
            raise ValueError("coding must be the 7 digits the module reports")
        args = ["vag-recode-same", mid, "--expect", expect]
        if action == "recode":
            return [args + ["--send"]], f"RECODE {expect}"
        return [args], None
    if action == "clear":
        return [["vag-clear", mid]], f"CLEAR {mid}"
    raise ValueError(f"unknown action {action!r}")


class Jobs:
    """One action at a time; keeps the last job's log for the page."""

    def __init__(self, db: str):
        self.db = db
        self.lock = threading.Lock()
        self.current: dict | None = None
        self.seq = 0
        self.proc: subprocess.Popen | None = None

    def snapshot(self) -> dict | None:
        with self.lock:
            return json.loads(json.dumps(self.current)) if self.current else None

    def start(self, action: str, label: str, commands: list[list[str]], stdin_word: str | None) -> dict:
        with self.lock:
            if self.current and self.current["state"] == "running":
                raise RuntimeError("another action is still running")
            self.seq += 1
            self.current = {"id": self.seq, "action": action, "label": label, "state": "running",
                            "started": store.now(), "ended": None, "log": [], "exit": None}
            job = self.current
        threading.Thread(target=self._run, args=(job, commands, stdin_word), daemon=True).start()
        return job

    def _append(self, job: dict, line: str) -> None:
        with self.lock:
            job["log"].append(line.rstrip("\n"))
            del job["log"][:-400]

    def _run(self, job: dict, commands: list[list[str]], stdin_word: str | None) -> None:
        rc = 0
        for args in commands:
            argv = [sys.executable, "-u", "-m", "audi_service.cli", "--db", self.db,
                    "--note", f"via status page: {job['label']}", *args]
            self._append(job, "$ audi-service " + " ".join(args))
            try:
                p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, bufsize=1)
            except OSError as e:
                self._append(job, f"could not start: {e}")
                rc = 1
                break
            self.proc = p
            if stdin_word is not None:
                p.stdin.write(stdin_word + "\n")
            p.stdin.close()
            for line in p.stdout:
                self._append(job, line)
            rc = p.wait()
            self.proc = None
            if rc != 0:
                break
        with self.lock:
            job["state"] = "ok" if rc == 0 else "error"
            job["exit"] = rc
            job["ended"] = store.now()


# -- status -------------------------------------------------------------------
def port_state(job_running: bool) -> dict:
    ports = sorted(glob.glob("/dev/cu.usbserial*"))
    if not ports:
        return {"path": None, "present": False, "holder": None}
    holder = None
    try:
        out = subprocess.run(["lsof", "-Fpc", ports[0]], capture_output=True, text=True, timeout=2).stdout
        pid = re.search(r"^p(\d+)", out, re.M)
        cmd = re.search(r"^c(.+)$", out, re.M)
        if pid:
            holder = {"pid": int(pid.group(1)), "command": cmd.group(1) if cmd else "?",
                      "self": job_running}
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"path": ports[0], "present": True, "holder": holder}


def _ro(db: str) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def mask_vin(vin: str | None) -> str | None:
    return vin[:6] + "…" + vin[-3:] if vin and len(vin) == 17 else vin


def mask(value: str | None, keep: int = 3) -> str | None:
    return value[:keep] + "…" + value[-3:] if value and len(value) > keep + 4 else value


def setup_state(env: dict[str, str]) -> dict:
    return {"done": bool(env.get("AUDI_SERVICE_SETUP_DONE")), "date": env.get("AUDI_SERVICE_SETUP_DONE") or None,
            "port": env.get("AUDI_SERVICE_PORT") or None,
            "adapter_serial": mask(env.get("AUDI_SERVICE_ADAPTER_SERIAL")),
            "vin": mask_vin(env.get("AUDI_SERVICE_VIN"))}


def status(db: str, jobs: Jobs) -> dict:
    job = jobs.snapshot()
    env = settings()
    out: dict = {"now": store.now(), "port": port_state(bool(job and job["state"] == "running")),
                 "job": job, "vehicle": None, "adapter": None, "battery": None, "car": None,
                 "setup": setup_state(env), "roles": config.roles(env)}
    if not Path(db).exists():
        return out
    with _ro(db) as c:
        v = c.execute("SELECT vin, model, type_code, model_year FROM vehicle ORDER BY id LIMIT 1").fetchone()
        if v:
            out["vehicle"] = {"vin": mask_vin(v["vin"]), "model": v["model"], "type": v["type_code"],
                              "year": v["model_year"]}
        a = c.execute("SELECT device, chip, serial, last_seen FROM adapter WHERE serial != 'unknown' "
                      "ORDER BY last_seen DESC LIMIT 1").fetchone()
        if a:
            out["adapter"] = {**dict(a), "serial": mask(a["serial"])}
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        volts = c.execute("SELECT ts, value_num FROM reading WHERE key = 'adapter:voltage' AND value_num > 0 "
                          "ORDER BY ts DESC LIMIT 1").fetchone()
        hist = c.execute("SELECT ts, value_num FROM reading WHERE key = 'adapter:voltage' AND ts >= ? "
                         "AND value_num > 0 ORDER BY ts", (since,)).fetchall()
        if volts:
            out["battery"] = {"volts": volts["value_num"], "ts": volts["ts"],
                              "history": [[r["ts"], r["value_num"]] for r in hist][-60:]}
        gw_id = out["roles"]["gateway"]
        gw = c.execute("SELECT i.ts FROM module_ident i JOIN module m ON m.id = i.module_id "
                       "WHERE m.locator = ? ORDER BY i.ts DESC LIMIT 1", (f"tp20:{gw_id}",)).fetchone() if gw_id else None
        last_ok = c.execute("SELECT max(ts) AS ts FROM ("
                            "SELECT i.ts FROM module_ident i UNION ALL SELECT ts FROM dtc_read "
                            "UNION ALL SELECT r.ts FROM reading r WHERE r.source = 'kwp-block')").fetchone()
        last_session = c.execute("SELECT started_at, result, error, command FROM session "
                                 "WHERE source = 'live' ORDER BY id DESC LIMIT 1").fetchone()
        out["car"] = {"gateway_seen": gw["ts"] if gw else None,
                      "last_module_reply": last_ok["ts"] if last_ok else None,
                      "last_session": dict(last_session) if last_session else None}
    return out


def modules(db: str) -> list[dict]:
    if not Path(db).exists():
        return []
    rows = []
    with _ro(db) as c:
        for m in c.execute("SELECT id, locator, address, name, can_tx FROM module "
                           "WHERE locator LIKE 'tp20:%' ORDER BY locator"):
            ident = c.execute("SELECT ts, part_number, sw_version, component, coding, coding_type, raw "
                              "FROM module_ident WHERE module_id = ? ORDER BY ts DESC LIMIT 1",
                              (m["id"],)).fetchone()
            dr = c.execute("SELECT id, ts, count FROM dtc_read WHERE module_id = ? ORDER BY ts DESC LIMIT 1",
                           (m["id"],)).fetchone()
            codes = [dict(r) for r in c.execute("SELECT code, status FROM dtc WHERE dtc_read_id = ?",
                                                (dr["id"],))] if dr else []
            last = c.execute("SELECT max(ts) AS ts FROM reading WHERE module_id = ?", (m["id"],)).fetchone()
            seen = max(filter(None, [ident["ts"] if ident else None, dr["ts"] if dr else None,
                                     last["ts"] if last else None]), default=None)
            part, sw, name = (ident["part_number"], ident["sw_version"], ident["component"]) if ident else (None, None, None)
            if ident and ident["raw"] and not part:
                part, sw, comp = ident_fallback(ident["raw"])
                name = name or comp
            name = name or m["name"]
            state = "faults" if codes else ("ok" if dr else "unread")
            rows.append({
                "id": m["locator"].split(":")[1], "name": name, "tx": m["can_tx"],
                "part": part, "sw": sw,
                "coding": f"{ident['coding']:07d}" if ident and ident["coding"] is not None else None,
                "faults": codes, "fault_read": dr["ts"] if dr else None, "seen": seen, "state": state,
            })
    rank = {"faults": 0, "ok": 1, "unread": 2}
    rows.sort(key=lambda r: (rank[r["state"]], r["id"]))
    return rows


def sessions(db: str, limit: int = 15) -> list[dict]:
    if not Path(db).exists():
        return []
    with _ro(db) as c:
        return [dict(r) for r in c.execute(
            "SELECT s.id, s.started_at, s.ended_at, s.command, s.result, s.error, s.source, s.voltage_start,"
            " (SELECT count(*) FROM reading WHERE session_id = s.id) AS readings,"
            " (SELECT count(*) FROM action WHERE session_id = s.id) AS writes"
            " FROM session s ORDER BY s.id DESC LIMIT ?", (limit,))]


TRIPLET = re.compile(r"raw ((?:[0-9A-F]{2} ?){3})")


def group_text(value: str | None) -> str | None:
    """Readable text for one measuring group. Text groups (formula 0x5F) arrive as raw
    triplets: the first carries the formula and length, the rest are ASCII."""
    if not value or not value.startswith("raw 5F"):
        return re.split(r"[^\x20-\x7e]", value)[0].strip() if value else value
    data = bytes.fromhex("".join(TRIPLET.findall(value)).replace(" ", ""))
    text = data[2:2 + data[1]]  # 5F <length> <ASCII>; fields after the text are not text
    return " ".join("".join(chr(b) if 32 <= b < 127 else " " for b in text).split()) or value




def _groups(c: sqlite3.Connection, module_id: int) -> list[dict]:
    """Latest reading of every measuring group. Some sessions stored whole groups
    (kwp:block:GGG), others only fields (kwp:block:GGG:F); fields of the newest read
    are joined so both show up."""
    out = {}
    for r in c.execute(
            "SELECT key, value_text, max(ts) AS ts FROM reading WHERE module_id = ? AND source = 'kwp-block' "
            "AND key GLOB 'kwp:block:[0-9][0-9][0-9]' GROUP BY key", (module_id,)):
        out[int(r["key"].rsplit(":", 1)[1])] = {"text": group_text(r["value_text"]), "ts": r["ts"]}
    fields: dict[int, dict] = {}
    for r in c.execute(
            "SELECT key, value_text, ts FROM reading WHERE module_id = ? AND source = 'kwp-block' "
            "AND key GLOB 'kwp:block:[0-9][0-9][0-9]:*' ORDER BY ts", (module_id,)):
        g, f = r["key"].split(":")[2:4]
        if not f.isdigit():
            continue
        cur = fields.setdefault(int(g), {"ts": "", "f": {}})
        if r["ts"][:19] > cur["ts"][:19]:  # newer read of this group (fields land within ms): start over
            cur["f"] = {}
        cur["ts"] = max(cur["ts"], r["ts"])
        cur["f"][int(f)] = r["value_text"] or ""
    for g, v in fields.items():
        if g not in out or v["ts"] > out[g]["ts"]:
            out[g] = {"text": group_text(" | ".join(v["f"][k] for k in sorted(v["f"]))), "ts": v["ts"]}
    return [{"group": g, **out[g]} for g in sorted(out)]


def _oil(c: sqlite3.Connection, module_id: int, group: int = 9) -> list[dict]:
    """Engine oil-level group field 1 (likely mm) with field 2 and coolant from the same read."""
    rows = []
    for r in c.execute(
            "SELECT ts, session_id, value_num FROM reading WHERE module_id = ? AND key = ? "
            "AND value_num IS NOT NULL ORDER BY ts", (module_id, f"kwp:block:{group:03d}:1")):
        f2 = c.execute("SELECT value_num FROM reading WHERE module_id = ? AND key = ? "
                       "AND substr(ts, 1, 19) = substr(?, 1, 19)",
                       (module_id, f"kwp:block:{group:03d}:2", r["ts"])).fetchone()
        cool = c.execute("SELECT value_num FROM reading WHERE module_id = ? AND session_id = ? AND unit = '°C' "
                         "AND key IN ('kwp:block:004:3', 'kwp:block:011:2') ORDER BY abs(julianday(ts) - julianday(?)) "
                         "LIMIT 1", (module_id, r["session_id"], r["ts"])).fetchone()
        rows.append({"ts": r["ts"], "mm": r["value_num"], "field2": f2["value_num"] if f2 else None,
                     "coolant": cool["value_num"] if cool else None})
    return rows


def findings(db: str, topic: str | None = None) -> list[dict]:
    if not Path(db).exists():
        return []
    q = "SELECT id, topic, title, body, status, confidence, created_at FROM finding"
    with _ro(db) as c:
        rows = c.execute(q + (" WHERE topic = ?" if topic else "") + " ORDER BY id DESC",
                         (topic,) if topic else ()).fetchall()
    return [dict(r) for r in rows]


def module_detail(db: str, mid: str, roles: dict | None = None) -> dict:
    mid = mid.upper()
    roles = config.roles(settings()) if roles is None else roles
    with _ro(db) as c:
        m = c.execute("SELECT id FROM module WHERE locator = ?", (f"tp20:{mid}",)).fetchone()
        if not m:
            return {"groups": [], "actions": [], "findings": []}
        acts = [dict(r) for r in c.execute(
            "SELECT ts, kind, description, before, after, result FROM action WHERE module_id = ? "
            "ORDER BY ts DESC LIMIT 5", (m["id"],))]
        out = {"groups": _groups(c, m["id"]), "actions": acts}
        if mid in roles["engines"][:1] and roles["oil_group"]:
            out["oil"] = _oil(c, m["id"], roles["oil_group"])
    topics = (["tpms"] if mid == roles["tpms"] else []) + (["oil"] if mid in roles["engines"][:1] else [])
    out["findings"] = [f for t in topics for f in findings(db, t)]
    return out


# -- HTTP ---------------------------------------------------------------------
def make_handler(db: str, jobs: Jobs):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            try:
                if u.path == "/api/status":
                    return self._json(status(db, jobs))
                if u.path == "/api/modules":
                    return self._json(modules(db))
                if u.path == "/api/sessions":
                    n = int(parse_qs(u.query).get("limit", ["15"])[0])
                    return self._json(sessions(db, min(max(n, 1), 100)))
                if u.path.startswith("/api/module/") and HEX_ID.match(u.path[-2:]):
                    return self._json(module_detail(db, u.path[-2:]))
                if u.path == "/api/findings":
                    return self._json(findings(db))
                if u.path == "/api/job":
                    return self._json(jobs.snapshot())
            except sqlite3.Error as e:
                return self._json({"error": f"history database: {e}"}, 500)
            name = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
            f = (STATIC / name).resolve()
            if STATIC.resolve() not in f.parents or not f.is_file():
                self.send_error(404)
                return
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", TYPES.get(f.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if urlparse(self.path).path != "/api/run":
                self.send_error(404)
                return
            # Only same-origin page requests: refuse cross-site form posts to a local service.
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._json({"error": "JSON only"}, 415)
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                cmds, word = build_commands(req.get("action", ""), req.get("id"), req.get("groups"),
                                            req.get("expect"))
                if word is not None and (req.get("confirm") or "").strip() != word:
                    return self._json({"error": f"type {word} exactly to confirm"}, 400)
                job = jobs.start(req["action"], req.get("label") or req["action"], cmds, word)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except RuntimeError as e:
                return self._json({"error": str(e)}, 409)
            return self._json(job, 202)

    return H


def serve(db: str, host: str = "127.0.0.1", port: int = 8742, open_browser: bool = True) -> None:
    db = str(Path(db).resolve())
    jobs = Jobs(db)
    httpd = ThreadingHTTPServer((host, port), make_handler(db, jobs))
    url = f"http://{host}:{port}/"
    print(f"audi-service status page: {url}  (Ctrl-C to stop)", flush=True)
    if open_browser and os.environ.get("AUDI_SERVICE_NO_OPEN") is None:
        threading.Timer(0.5, lambda: subprocess.run(["open", url], check=False)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if jobs.proc and jobs.proc.poll() is None:
            jobs.proc.terminate()
