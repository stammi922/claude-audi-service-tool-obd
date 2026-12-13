"""Local settings in a gitignored .env file (KEY=value lines).

Holds what identifies this car and adapter (VIN, adapter serial, port) and which TP 2.0
module plays which role. `audi-service init` discovers and writes these; nothing here is
committed. Real environment variables win over the file.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ENV_PATH = Path(os.environ.get("AUDI_SERVICE_ENV", ".env"))
EXAMPLE_PATH = Path(__file__).resolve().parent.parent / ".env.example"
LINE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*$")
HEX_ID = re.compile(r"^[0-9A-F]{2}$")


def _value(raw: str) -> str:
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw[1:]
    return raw.split(" #", 1)[0].strip()


def load(path: str | Path = ENV_PATH) -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text().splitlines():
        m = LINE.match(line)
        if m and not line.lstrip().startswith("#"):
            out[m.group(1)] = _value(m.group(2))
    return out


def save(values: dict[str, str | None], path: str | Path = ENV_PATH) -> None:
    """Rewrite the given keys in place (None removes one); keep every other line as it is."""
    p = Path(path)
    lines = p.read_text().splitlines() if p.exists() else []
    todo = dict(values)
    out = []
    for line in lines:
        m = LINE.match(line)
        if m and not line.lstrip().startswith("#") and m.group(1) in todo:
            v = todo.pop(m.group(1))
            if v is not None:
                out.append(f"{m.group(1)}={v}")
            continue
        out.append(line)
    out += [f"{k}={v}" for k, v in todo.items() if v is not None]
    p.write_text("\n".join(out) + "\n")


def apply(path: str | Path = ENV_PATH) -> dict[str, str]:
    """Load the file into os.environ without overriding variables that are already set."""
    for k, v in load(path).items():
        os.environ.setdefault(k, v)
    return {k: v for k, v in os.environ.items() if k.startswith("AUDI_SERVICE_")}


def _id(v: str | None) -> str | None:
    v = (v or "").strip().upper()
    return v if HEX_ID.match(v) else None


def roles(env: dict[str, str] | None = None) -> dict:
    """Which module is which, from AUDI_SERVICE_* keys (default: the current environment)."""
    e = os.environ if env is None else env
    group = (e.get("AUDI_SERVICE_OIL_GROUP") or "").strip()
    return {
        "gateway": _id(e.get("AUDI_SERVICE_GATEWAY_ID")),
        "tpms": _id(e.get("AUDI_SERVICE_TPMS_ID")),
        "engines": [x for x in (_id(s) for s in (e.get("AUDI_SERVICE_ENGINE_IDS") or "").split(",")) if x],
        "cluster": _id(e.get("AUDI_SERVICE_CLUSTER_ID")),
        "oil_group": int(group) if group.isdigit() and 0 < int(group) < 256 else None,
    }
