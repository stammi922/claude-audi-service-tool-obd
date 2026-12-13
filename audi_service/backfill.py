"""One-time import of what was measured and learned before the database existed
(2026-12-12 / 2026-12-13). Times are approximate; sessions are marked source='backfill'.
Running it twice does nothing."""
from __future__ import annotations

import os

from .store import Store

# The author's own car; real values come from the local .env (never committed).
VIN = os.environ.get("AUDI_SERVICE_VIN") or "WUAZZZ4248N000000"
SERIAL = os.environ.get("AUDI_SERVICE_ADAPTER_SERIAL") or "000000000000"
RT_R8 = "https://wiki.ross-tech.com/wiki/index.php/Audi_R8_(42)_Tire_Pressure_Monitoring_System"
R8TALK_RECODE = "https://www.r8talk.com/threads/tpms-sensor-help.6922/"
R8TALK_NEWWHEELS = "https://www.r8talk.com/threads/installed-new-wheels-and-the-tpms-is-not-working.4731/"
R8TALK_MENU = "https://www.r8talk.com/threads/oem-tpms.180046/"
R8TALK_CLONE = "https://www.r8talk.com/threads/tpms-cloning-and-programming-for-gen-1-and-gen-2-r8.177408/"
R8_MANUAL_FAULT = "https://manualesaudi.com/AudiR8/R82015/de_DE/ba/page_00475.htm"
OBDCRACKER = "https://github.com/DaSonOfPoseidon/OBDCracker"
POLOCORNERING = "https://github.com/victorwitkamp/PoloCornering"
KW1281TEST = "https://github.com/gmenounos/kw1281test"
OVTSUITE = "https://github.com/bbear3d/ovtsuite"
PYVCDS = "https://github.com/MartijnD92/PyVCDS"
WIRING = "Workshop manual: R8 Wiring Diagram No. 9 (TPMS) and Component Locations 804/16, 862/1 (docs/r8-422-manuals)"


def _session(s: Store, ts: str, command: str, vehicle_id, adapter_id, v_start=None, result="ok",
             error=None, conditions=None, notes=None) -> int:
    return s._ins("session", started_at=ts, ended_at=ts, vehicle_id=vehicle_id, adapter_id=adapter_id,
                  command=command, tool_version="0.1.0", voltage_start=v_start, result=result,
                  error=error, conditions=conditions, source="backfill", notes=notes)


def _r(s: Store, sid, ts, source, key, name=None, num=None, text=None, unit=None, mid=None):
    s._ins("reading", session_id=sid, module_id=mid, ts=ts, source=source, key=key, name=name,
           value_num=num, value_text=text, unit=unit)


def backfill(s: Store) -> str:
    if s.q("SELECT 1 FROM session WHERE source = 'backfill' LIMIT 1"):
        return "Backfill already present; nothing done."

    vid = s.vehicle(VIN, make="Audi", model="R8 Coupé 4.2 FSI quattro", type_code="42",
                    model_year="2008 (VIN digit 10 = 8)", market="EU",
                    notes="Owner says 2007; VIN model-year code reads 2008.")
    aid = s.adapter(SERIAL, device="OBDLink EX r2.7.1", chip="STN2232 v5.12.4",
                    elm_version="ELM327 v1.4b")
    eng = s.module(vid, "can:7E0", name="Engine (OBD-II)", protocol="obd", can_tx=0x7E0, can_rx=0x7E8)
    ecu2 = s.module(vid, "can:7E2", name="Second OBD-II ECU (answers on 7EA; likely transmission)",
                    protocol="obd", can_tx=0x7E2, can_rx=0x7EA)
    j502 = s.module(vid, "vag:65", address=0x65, name="J502 Tire pressure monitoring (not yet reached)",
                    protocol="tp20-kwp")

    # 1. Adapter on the desk, no car.
    t = "2026-12-12T13:30:00.000+00:00"
    sid = _session(s, t, "audi-service info", None, aid, v_start=0.0, notes="Adapter only, not in a car.")
    _r(s, sid, t, "adapter", "adapter:voltage", "Adapter voltage", 0.0, unit="V")

    # 2. In the car, ignition off.
    t = "2026-12-13T10:20:00.000+00:00"
    sid = _session(s, t, "audi-service scan / raw ATSP6,7,0 0100", vid, aid, v_start=12.1, result="error",
                   error="SEARCHING... UNABLE TO CONNECT",
                   conditions='{"ignition": "off", "engine": "off"}')
    _r(s, sid, t, "adapter", "adapter:voltage", "Adapter voltage", 12.1, unit="V")
    _r(s, sid, t, "obd", "obd:protocol", "OBD protocol", text="UNABLE TO CONNECT (auto); NO DATA on CAN 11/500 and 29/500")

    # 3. Ignition on: generic OBD-II.
    t = "2026-12-13T10:30:00.000+00:00"
    sid = _session(s, t, "audi-service scan; dtc; live", vid, aid, v_start=11.8,
                   conditions='{"ignition": "on", "engine": "off"}')
    _r(s, sid, t, "adapter", "adapter:voltage", "Adapter voltage", 11.8, unit="V")
    _r(s, sid, t, "obd", "obd:protocol", "OBD protocol", text="ISO 15765-4 (CAN 11/500)")
    _r(s, sid, t, "obd", "obd:09.02", "VIN", text=VIN, mid=eng)
    _r(s, sid, t, "obd", "obd:supported_pids", "Supported PIDs", 39,
       "01 03 04 05 06 07 08 09 0C 0D 0E 0F 10 11 12 13 19 1F 20 23 2E 30 31 33 38 3D 40 41 42 43 44 45 46 47 49 4A 4C 56 58",
       mid=eng)
    for key, name, val, unit in (("0C", "Engine RPM", 0.0, "rpm"), ("0D", "Vehicle speed", 0.0, "km/h"),
                                 ("05", "Coolant temp", 3.0, "°C"), ("0F", "Intake air temp", 6.0, "°C"),
                                 ("04", "Engine load", 0.0, "%"), ("42", "Control module voltage", 12.0, "V"),
                                 ("11", "Throttle position", 15.7, "%")):
        _r(s, sid, t, "obd", f"obd:01.{key}", name, val, unit=unit, mid=eng)
    _r(s, sid, t, "obd", "obd:01.0B", "Intake manifold pressure", text="NO DATA (PID not supported)", mid=eng)
    rid = s._ins("dtc_read", session_id=sid, module_id=eng, ts=t, source="obd", count=0,
                 raw="modes 03/07/0A: none stored, pending or permanent")
    _ = rid

    # 4. Probing for the VAG modules (engine running).
    t = "2026-12-13T11:40:00.000+00:00"
    sid = _session(s, t, "modules; raw TP 2.0 setups; K-line; accept-all rescan", vid, aid, v_start=14.2,
                   conditions='{"ignition": "on", "engine": "running"}',
                   notes="TP 2.0 setups were sent before ATV1/STCMM1 were added: frames were likely padded "
                         "to 8 bytes, so 'no reply' is not conclusive.")
    _r(s, sid, t, "adapter", "adapter:voltage", "Adapter voltage", 14.2, unit="V")
    _r(s, sid, t, "uds", "uds:scan_count", "UDS modules 0x700-0x7FF (default filter)", 0)
    _r(s, sid, t, "uds", "uds:scan_count_acceptall", "UDS/KWP modules 0x700-0x7FF (accept-all filter; 3E, 22 F187, 1A 9B)", 0)
    _r(s, sid, t, "tp20", "tp20:setup_no_reply", "TP 2.0 setup without reply (DLC padded)",
       text="logical ids 01 02 03 08 17 19 46 65")
    _r(s, sid, t, "obd", "obd:kline", "K-line (ISO 9141 / KWP fast / 5-baud)", text="BUS INIT: ERROR")
    _r(s, sid, t, "obd", "obd:second_ecu", "Second ECU answering OBD 0100", text="7EA064100BF9FE08300", mid=ecu2)
    _r(s, sid, t, "adapter", "adapter:bus_traffic", "Passive monitor (ATMA) on OBD pins", text="silent")
    s._ins("note", vehicle_id=vid, session_id=sid, ts=t, kind="work", shareable=0,
           text="Another Claude session held the serial port during probing; one session per adapter.")

    # Owner observations.
    for ts, kind, text, share in (
        ("2026-12-12T12:00:00.000+00:00", "work",
         "Changed to winter wheels with aftermarket TPMS sensors (described as compatible).", 1),
        ("2026-12-13T09:00:00.000+00:00", "drive",
         "Drove well over 10 minutes above 40 km/h without stop-and-go the day before; TPMS warning still on.", 1),
        ("2026-12-13T09:05:00.000+00:00", "warning",
         "Tire pressures checked at the pump: all at the specified value. Warning persists.", 1),
        ("2026-12-13T12:30:00.000+00:00", "parts",
         "Valve stems: metal clamp-in valve, hex union nut with collar, grey ribbed Audi-style cap. "
         "Consistent with Huf/Beru design; no brand marking visible (the 'emblem' on the stem was a water droplet).", 1),
    ):
        s._ins("note", vehicle_id=vid, session_id=None, ts=ts, kind=kind, text=text, shareable=share)

    F = []

    def f(title, body, status, confidence, sources, share=1, topic="tpms"):
        F.append(s.finding(title, body=body, status=status, topic=topic, confidence=confidence,
                           sources="\n".join(sources), shareable=bool(share), vehicle_id=None))

    f("R8 (42) TPMS 'Tyre pressure: fault' with correct pressures means sensors not received / not learned",
      "The manual separates the system-fault message (sensor missing or incompatible when learning ended, "
      "faulty sensor, interference) from low-pressure warnings (lamp only, or 'Reifenpanne!').",
      "hypothesis", "multiple-sources", [R8_MANUAL_FAULT, RT_R8])
    f("J502 stores two wheel sets; a third set needs a recode of address 65 and then a drive",
      "Fix reported by several owners and Ross-Tech: VCDS 65 -> Coding -> 'Do It!' with the existing coding, "
      "then drive >= 10 min above 40 km/h without stop-and-go.",
      "hypothesis", "multiple-sources", [RT_R8, R8TALK_RECODE, R8TALK_NEWWHEELS])
    f("Pre-mid-2011 R8 (42) has no TPMS menu in the cluster",
      "Owners report no driver-side 'store pressures' function on early cars; the E492 button's role is undocumented.",
      "hypothesis", "multiple-sources", [R8TALK_MENU])
    f("Address 65 coding layout on R8 (42): 0ABCDEF",
      "A = antenna/frequency (4 = 433 MHz PR-7K7, 5 = 315 MHz PR-7K8), B = country (2 RoW, 6 USA), "
      "CD = front and EF = rear specified pressure in tenths of a bar. EU car should start '04'.",
      "hypothesis", "single-source", [RT_R8])
    f("Huf sensors work on the R8 (42); programmable aftermarket sensors have mixed results",
      "Huf (Beru's successor, OE 4F0907275B/D, now 7PP907275F, 433 MHz) reported working. Autel MX etc. must be "
      "programmed/cloned for the R8; some Gen1 owners failed.",
      "hypothesis", "multiple-sources", [R8TALK_CLONE, R8TALK_MENU])
    f("J502 sits on the Comfort CAN behind gateway J533; mounted behind the left rear parcel shelf (Coupé)",
      "Two antennas: R60 right front, R62 right rear. Sensors G222-G225. Power via fuse SB2.",
      "confirmed", "workshop-manual", [WIRING])
    f("On the R8 (42) OBD socket only generic OBD-II answers directly",
      "Engine on 7E0->7E8 and a second ECU on 7EA answer OBD-II. No UDS on 0x700-0x7FF (accept-all filter), "
      "no K-line, bus silent when idle. Other modules must be reached via TP 2.0 through the gateway.",
      "confirmed", "measured", ["sessions marked backfill in this database"])
    f("OBDLink EX (STN2232) needs ATV1, STCMM 1 and STBC batching for VW TP 2.0",
      "Without ATV1 frames are padded to 8 bytes (TP 2.0 setup must be DLC 7). STCMM 1 makes the adapter ACK "
      "module frames. Batching '<frame>|STM' avoids losing the first reply frames. Not yet verified on this car.",
      "hypothesis", "multiple-sources", [OBDCRACKER, POLOCORNERING], topic="adapter")
    f("TP 2.0 destination byte is a logical id, not the VAG address word",
      "E.g. gateway 0x1F (address 19), power steering 0x09 (address 44). J502's logical id is unknown; sweep 00-EF.",
      "hypothesis", "single-source", [PYVCDS, "https://github.com/I-CAN-hack/pq-flasher"], topic="protocol")
    f("KWP2000 coding write on TP 2.0 modules: 3B 9A <WSC 6> <SW 4> 03 <coding 3>",
      "Same layout as the 1A 9B identity record (coding at body offset 18..20 after '9B'). Session 10 89; module "
      "re-initialises ~3 s after the write. Confirmed in code from K-line captures; untested on J502.",
      "hypothesis", "single-source", [KW1281TEST, OVTSUITE], topic="protocol")
    f("Recoding address 65 on the R8 (42) does not appear to need a login",
      "Ross-Tech's R8 procedure and two owner reports (2011, 2015) contain no login step; Ross-Tech says only "
      "'some modules' need one.", "hypothesis", "multiple-sources",
      [RT_R8, "https://www.r8talk.com/threads/tpms-and-vcd-vag-com.92353/",
       "https://www.r8talk.com/threads/tpms-sensor-adaptation.7701/"])
    f("Coding writes are not a hardware limitation of ELM/STN adapters",
      "VCDS/ODIS interfaces run TP 2.0 in firmware; ELM/STN can do it with host-side timing care. TP 2.0 sessions "
      "are shown on the same OBDLink EX firmware; verified coding writes over TP 2.0 with an ELM327 clone.",
      "hypothesis", "multiple-sources", [OBDCRACKER, POLOCORNERING], topic="adapter")
    f("Which sensors are fitted to the winter wheels (brand, 433 MHz, programmed)?",
      "Valve design matches Huf/Beru; confirm with a tire shop's TPMS tool or rtl_433, or via J502 measuring blocks.",
      "open", "inference", [], share=0)
    return f"Backfilled 4 sessions, 3 modules, 5 notes and {len(F)} findings for {VIN[:8]}…"
