"""Local history of everything the tool reads, plus notes and findings.

SQLite (one file, stdlib, no server). Relational because the questions we ask are joins over
time: "J502's fault codes before vs after the recode", "battery voltage per session",
"which module identity did we see when". Raw blobs (adapter traffic, ident bytes) are kept
as text next to the parsed columns so nothing is lost.

Privacy: the database itself holds private data (full VIN, adapter serial, workshop-code
fields, raw traffic). `export_shareable` produces an anonymised extract for other owners.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
DEFAULT_PATH = Path(os.environ.get("AUDI_SERVICE_DB", "data/audi_service.sqlite"))

SCHEMA = """
CREATE TABLE vehicle (
    id          INTEGER PRIMARY KEY,
    vin         TEXT UNIQUE,              -- private; anonymised on export
    make        TEXT, model TEXT,
    type_code   TEXT,                     -- e.g. '42' (Audi R8 1st gen)
    model_year  TEXT,
    market      TEXT,                     -- e.g. 'EU'
    notes       TEXT,
    created_at  TEXT NOT NULL
);
CREATE TABLE adapter (
    id          INTEGER PRIMARY KEY,
    serial      TEXT UNIQUE,              -- private
    device      TEXT, chip TEXT, elm_version TEXT,
    first_seen  TEXT NOT NULL, last_seen TEXT NOT NULL
);
CREATE TABLE session (
    id            INTEGER PRIMARY KEY,
    started_at    TEXT NOT NULL,
    ended_at      TEXT,
    vehicle_id    INTEGER REFERENCES vehicle(id),
    adapter_id    INTEGER REFERENCES adapter(id),
    command       TEXT,                   -- CLI command line
    tool_version  TEXT,
    voltage_start REAL, voltage_end REAL,
    conditions    TEXT,                   -- JSON: ignition, engine, ambient, odometer ...
    result        TEXT,                   -- ok | error | interrupted
    error         TEXT,
    source        TEXT NOT NULL DEFAULT 'live',   -- live | backfill | import
    notes         TEXT
);
CREATE TABLE module (
    id          INTEGER PRIMARY KEY,
    vehicle_id  INTEGER REFERENCES vehicle(id),
    locator     TEXT NOT NULL,            -- how it is reached: 'can:7E0', 'tp20:1F', 'uds:710'
    address     INTEGER,                  -- VAG address word, e.g. 0x65 tire pressure
    name        TEXT,                     -- e.g. 'J502 Tire pressure monitoring'
    protocol    TEXT,                     -- obd | uds | tp20-kwp
    can_tx INTEGER, can_rx INTEGER,
    first_seen  TEXT NOT NULL, last_seen TEXT NOT NULL,
    UNIQUE (vehicle_id, locator)
);
CREATE TABLE module_ident (               -- identity/coding snapshots over time
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    module_id   INTEGER NOT NULL REFERENCES module(id),
    ts          TEXT NOT NULL,
    part_number TEXT, sw_version TEXT, component TEXT,
    coding      INTEGER, coding_type INTEGER,
    wsc_field   TEXT,                     -- private: workshop code / importer / equipment
    raw         TEXT
);
CREATE TABLE reading (
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    module_id   INTEGER REFERENCES module(id),
    ts          TEXT NOT NULL,
    source      TEXT NOT NULL,            -- adapter | obd | kwp-block | uds-did | manual
    key         TEXT NOT NULL,            -- stable id: 'obd:01.0C', 'kwp:block:001:2', 'adapter:voltage'
    name        TEXT,
    value_num   REAL, value_text TEXT, unit TEXT,
    raw         TEXT
);
CREATE TABLE dtc_read (                   -- one row per read, even when nothing is stored
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    module_id   INTEGER REFERENCES module(id),
    ts          TEXT NOT NULL,
    source      TEXT NOT NULL,            -- obd | uds | kwp
    count       INTEGER NOT NULL,
    raw         TEXT
);
CREATE TABLE dtc (
    id          INTEGER PRIMARY KEY,
    dtc_read_id INTEGER NOT NULL REFERENCES dtc_read(id),
    code        TEXT NOT NULL,            -- 'P0143', VAG '01331'
    kind        TEXT,                     -- stored | pending | permanent
    status      INTEGER,
    description TEXT
);
CREATE TABLE action (                     -- audit log of anything that writes to the car
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    module_id   INTEGER REFERENCES module(id),
    ts          TEXT NOT NULL,
    kind        TEXT NOT NULL,            -- coding_write | clear_dtc | ...
    description TEXT,
    before TEXT, after TEXT,
    request_hex TEXT, response_hex TEXT,
    result      TEXT,                     -- ok | rejected | error | aborted
    approved_by TEXT
);
CREATE TABLE io_log (                     -- raw adapter traffic, for desk-side debugging
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    ts          TEXT NOT NULL,
    direction   TEXT NOT NULL,            -- tx | rx
    text        TEXT NOT NULL
);
CREATE TABLE note (                       -- observations: drives, warning lights, work done
    id          INTEGER PRIMARY KEY,
    vehicle_id  INTEGER REFERENCES vehicle(id),
    session_id  INTEGER REFERENCES session(id),
    ts          TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'observation',
    text        TEXT NOT NULL,
    shareable   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE finding (                    -- conclusions worth keeping / sharing
    id          INTEGER PRIMARY KEY,
    vehicle_id  INTEGER REFERENCES vehicle(id),
    topic       TEXT,                     -- e.g. 'tpms'
    title       TEXT NOT NULL,
    body        TEXT,
    status      TEXT NOT NULL DEFAULT 'hypothesis',  -- hypothesis | confirmed | refuted | open
    confidence  TEXT,                     -- multiple-sources | single-source | inference | measured
    sources     TEXT,                     -- URLs / doc refs, one per line
    evidence    TEXT,                     -- session ids / reading keys backing it
    shareable   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX reading_key_ts ON reading(key, ts);
CREATE INDEX reading_session ON reading(session_id);
CREATE INDEX io_session ON io_log(session_id);

CREATE VIEW v_readings AS
    SELECT r.ts, s.id AS session_id, m.locator, m.name AS module, r.source, r.key, r.name,
           r.value_num, r.value_text, r.unit
    FROM reading r JOIN session s ON s.id = r.session_id LEFT JOIN module m ON m.id = r.module_id;
CREATE VIEW v_dtc_history AS
    SELECT d.ts, d.session_id, m.locator, m.name AS module, d.source, d.count,
           c.code, c.kind, c.status, c.description
    FROM dtc_read d LEFT JOIN dtc c ON c.dtc_read_id = d.id LEFT JOIN module m ON m.id = d.module_id;
CREATE VIEW v_module_ident_latest AS
    SELECT m.locator, m.address, m.name, i.* FROM module_ident i JOIN module m ON m.id = i.module_id
    WHERE i.id = (SELECT max(id) FROM module_ident j WHERE j.module_id = i.module_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: str | Path = DEFAULT_PATH):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        # timeout = busy wait: several sessions/processes may write the same file at once.
        self.db = sqlite3.connect(str(path), timeout=10.0)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout = 10000")
        if str(path) != ":memory:":
            # WAL: readers never block, writers only wait for each other briefly.
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute("PRAGMA synchronous = NORMAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self) -> None:
        v = self.db.execute("PRAGMA user_version").fetchone()[0]
        if v == 0:
            self.db.executescript(SCHEMA)
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self.db.commit()
        elif v > SCHEMA_VERSION:
            raise RuntimeError(f"database schema v{v} is newer than this tool (v{SCHEMA_VERSION})")

    def close(self) -> None:
        self.db.commit()
        self.db.close()

    def _ins(self, table: str, **cols) -> int:
        keys = ", ".join(cols)
        qs = ", ".join("?" for _ in cols)
        cur = self.db.execute(f"INSERT INTO {table} ({keys}) VALUES ({qs})", tuple(cols.values()))
        self.db.commit()
        return cur.lastrowid

    def q(self, sql: str, *args) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    # -- entities ---------------------------------------------------------
    def vehicle(self, vin: str | None = None, **info) -> int | None:
        """Upsert by VIN. Without a VIN, return the only vehicle on file (if exactly one)."""
        if vin:
            row = self.q("SELECT id FROM vehicle WHERE vin = ?", vin)
            if row:
                if info:
                    sets = ", ".join(f"{k} = coalesce(?, {k})" for k in info)
                    self.db.execute(f"UPDATE vehicle SET {sets} WHERE id = ?", (*info.values(), row[0]["id"]))
                    self.db.commit()
                return row[0]["id"]
            return self._ins("vehicle", vin=vin, created_at=now(), **info)
        rows = self.q("SELECT id FROM vehicle")
        return rows[0]["id"] if len(rows) == 1 else None

    def adapter(self, serial: str | None, **info) -> int:
        serial = serial or "unknown"
        row = self.q("SELECT id FROM adapter WHERE serial = ?", serial)
        if row:
            self.db.execute("UPDATE adapter SET last_seen = ? WHERE id = ?", (now(), row[0]["id"]))
            self.db.commit()
            return row[0]["id"]
        t = now()
        return self._ins("adapter", serial=serial, first_seen=t, last_seen=t, **info)

    def module(self, vehicle_id, locator: str, **info) -> int:
        row = self.q("SELECT id FROM module WHERE vehicle_id IS ? AND locator = ?", vehicle_id, locator)
        if row:
            mid = row[0]["id"]
            info = {k: v for k, v in info.items() if v is not None}
            sets = ", ".join([f"{k} = ?" for k in info] + ["last_seen = ?"])
            self.db.execute(f"UPDATE module SET {sets} WHERE id = ?", (*info.values(), now(), mid))
            self.db.commit()
            return mid
        t = now()
        return self._ins("module", vehicle_id=vehicle_id, locator=locator, first_seen=t, last_seen=t, **info)

    # -- knowledge --------------------------------------------------------
    def note(self, text: str, kind: str = "observation", shareable: bool = False,
             vehicle_id=None, session_id=None, ts: str | None = None) -> int:
        return self._ins("note", text=text, kind=kind, shareable=int(shareable),
                         vehicle_id=vehicle_id if vehicle_id is not None else self.vehicle(),
                         session_id=session_id, ts=ts or now())

    def finding(self, title: str, body: str = "", status: str = "hypothesis", topic: str = "",
                confidence: str = "", sources: str = "", evidence: str = "", shareable: bool = False,
                vehicle_id=None) -> int:
        t = now()
        return self._ins("finding", title=title, body=body, status=status, topic=topic,
                         confidence=confidence, sources=sources, evidence=evidence,
                         shareable=int(shareable),
                         vehicle_id=vehicle_id if vehicle_id is not None else self.vehicle(),
                         created_at=t, updated_at=t)

    # -- sharing ----------------------------------------------------------
    def _redactor(self):
        """Function that blanks identifiers in free text: VINs, adapter serials, workshop
        fields (plain or spaced hex) and anything shaped like a TPMS sensor ID."""
        secrets = [r["vin"] for r in self.q("SELECT vin FROM vehicle") if r["vin"]]
        secrets += [r["serial"] for r in self.q("SELECT serial FROM adapter") if r["serial"] not in (None, "", "unknown")]
        for r in self.q("SELECT DISTINCT wsc_field FROM module_ident WHERE wsc_field IS NOT NULL AND wsc_field != ''"):
            h = r["wsc_field"].replace(" ", "").upper()
            if len(h) == 12 and h.strip("0"):
                secrets += [h, " ".join(h[i:i + 2] for i in range(0, 12, 2))]
            elif r["wsc_field"].strip():
                secrets.append(r["wsc_field"])
        pats = [re.escape(x) for x in sorted(set(secrets), key=len, reverse=True)]
        pats.append(r"\b\d\.\d{3}\.\d{3}\.\d{3}\b")  # TPMS sensor ID
        rx = re.compile("|".join(pats), re.I)

        def red(v):
            return rx.sub("[redacted]", v) if isinstance(v, str) else v
        return red

    def export_shareable(self, include_readings: bool = False) -> dict:
        """Anonymised extract: no full VIN, adapter serial, workshop codes, raw traffic or
        private notes. Only notes/findings flagged shareable."""
        out: dict = {"format": "audi-service-share", "schema": SCHEMA_VERSION,
                     "exported_at": now(), "vehicles": []}
        for v in self.q("SELECT * FROM vehicle"):
            vin = v["vin"] or ""
            veh = {
                "vehicle": f"v{v['id']}",
                "vin_pattern": (vin[:8] + vin[9:11] + "******") if len(vin) == 17 else None,
                "make": v["make"], "model": v["model"], "type_code": v["type_code"],
                "model_year": v["model_year"], "market": v["market"],
                "modules": [dict(r) for r in self.q(
                    "SELECT m.locator, m.address, m.name, m.protocol, i.ts, i.part_number,"
                    " i.sw_version, i.component, i.coding, i.coding_type"
                    " FROM module m LEFT JOIN module_ident i ON i.module_id = m.id"
                    " WHERE m.vehicle_id = ? ORDER BY m.locator, i.ts", v["id"])],
                "fault_code_history": [dict(r) for r in self.q(
                    "SELECT d.ts, m.locator, m.name AS module, d.source, d.count, c.code, c.kind,"
                    " c.status, c.description FROM dtc_read d JOIN session s ON s.id = d.session_id"
                    " LEFT JOIN dtc c ON c.dtc_read_id = d.id LEFT JOIN module m ON m.id = d.module_id"
                    " WHERE s.vehicle_id = ? ORDER BY d.ts", v["id"])],
                "actions": [dict(r) for r in self.q(
                    "SELECT a.ts, m.name AS module, a.kind, a.description, a.before, a.after, a.result"
                    " FROM action a JOIN session s ON s.id = a.session_id"
                    " LEFT JOIN module m ON m.id = a.module_id WHERE s.vehicle_id = ? ORDER BY a.ts",
                    v["id"])],
                "notes": [dict(r) for r in self.q(
                    "SELECT ts, kind, text FROM note WHERE vehicle_id = ? AND shareable = 1 ORDER BY ts",
                    v["id"])],
                "findings": [dict(r) for r in self.q(
                    "SELECT topic, title, body, status, confidence, sources, updated_at FROM finding"
                    " WHERE (vehicle_id = ? OR vehicle_id IS NULL) AND shareable = 1 ORDER BY id",
                    v["id"])],
            }
            if include_readings:
                veh["readings"] = [dict(r) for r in self.q(
                    "SELECT r.ts, m.locator, r.source, r.key, r.name, r.value_num, r.value_text, r.unit"
                    " FROM reading r JOIN session s ON s.id = r.session_id"
                    " LEFT JOIN module m ON m.id = r.module_id"
                    " WHERE s.vehicle_id = ? AND r.key NOT LIKE 'obd:09.02%' ORDER BY r.ts", v["id"])]
            out["vehicles"].append(veh)
        red = self._redactor()
        for veh in out["vehicles"]:
            for k in ("actions", "notes", "findings", "readings", "fault_code_history"):
                if k not in veh:
                    continue
                rows = veh[k]
                if k == "readings":  # raw text-group bytes spell sensor IDs in hex
                    rows = [r for r in rows if not str(r.get("value_text") or "").startswith("raw 5F")]
                    veh[k] = rows
                for row in rows:
                    for col, v in row.items():
                        row[col] = red(v)
        return out


class Recorder:
    """Binds one CLI run (a session) to the store. All methods are safe no-ops when disabled."""

    def __init__(self, store: Store | None, command: str = "", tool_version: str = "",
                 source: str = "live"):
        self.store = store
        self.session_id = None
        self.vehicle_id = None
        if store:
            self.vehicle_id = store.vehicle()
            self.session_id = store._ins("session", started_at=now(), command=command,
                                         tool_version=tool_version, source=source,
                                         vehicle_id=self.vehicle_id)

    @property
    def on(self) -> bool:
        return self.store is not None

    def _upd(self, **cols) -> None:
        if not self.on:
            return
        sets = ", ".join(f"{k} = ?" for k in cols)
        self.store.db.execute(f"UPDATE session SET {sets} WHERE id = ?", (*cols.values(), self.session_id))
        self.store.db.commit()

    def attach_adapter(self, a) -> None:
        if not self.on:
            return
        info = getattr(a, "info", {})
        aid = self.store.adapter(info.get("serial"), device=info.get("device"),
                                 chip=info.get("chip"), elm_version=info.get("elm"))
        self._upd(adapter_id=aid)
        a.on_io = self.io

    def set_vehicle(self, vin: str, **info) -> None:
        if not self.on:
            return
        self.vehicle_id = self.store.vehicle(vin, **info)
        self._upd(vehicle_id=self.vehicle_id)

    def voltage(self, v: float | None, end: bool = False) -> None:
        if not self.on or v is None:
            return
        self._upd(**{"voltage_end" if end else "voltage_start": v})
        self.reading("adapter", "adapter:voltage", "Adapter voltage", v, unit="V")

    def module(self, locator: str, **info) -> int | None:
        if not self.on:
            return None
        return self.store.module(self.vehicle_id, locator, **info)

    def reading(self, source, key, name=None, value_num=None, value_text=None, unit=None,
                raw=None, module_id=None) -> None:
        if not self.on:
            return
        self.store._ins("reading", session_id=self.session_id, module_id=module_id, ts=now(),
                        source=source, key=key, name=name, value_num=value_num,
                        value_text=value_text, unit=unit, raw=raw)

    def dtcs(self, source: str, codes: list[dict], module_id=None, raw=None) -> None:
        """codes: [{'code': 'P0143', 'kind': 'stored', 'status': 0x23, 'description': ...}]"""
        if not self.on:
            return
        rid = self.store._ins("dtc_read", session_id=self.session_id, module_id=module_id, ts=now(),
                              source=source, count=len(codes), raw=raw)
        for c in codes:
            self.store._ins("dtc", dtc_read_id=rid, code=c["code"], kind=c.get("kind"),
                            status=c.get("status"), description=c.get("description"))

    def ident(self, module_id, raw=None, **fields) -> None:
        if not self.on or module_id is None:
            return
        self.store._ins("module_ident", session_id=self.session_id, module_id=module_id, ts=now(),
                        raw=raw, **fields)

    def action(self, kind: str, **cols) -> None:
        if self.on:
            self.store._ins("action", session_id=self.session_id, ts=now(), kind=kind, **cols)

    def io(self, direction: str, text: str) -> None:
        if self.on:
            # Committed per line so no write lock is held between adapter commands.
            self.store.db.execute(
                "INSERT INTO io_log (session_id, ts, direction, text) VALUES (?, ?, ?, ?)",
                (self.session_id, now(), direction, text))
            self.store.db.commit()

    def note(self, text: str, kind: str = "observation", shareable: bool = False) -> None:
        if self.on:
            self.store.note(text, kind, shareable, vehicle_id=self.vehicle_id, session_id=self.session_id)

    def finish(self, result: str = "ok", error: str | None = None) -> None:
        if not self.on:
            return
        self._upd(ended_at=now(), result=result, error=error)
        self.store.db.commit()


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False, default=str)

