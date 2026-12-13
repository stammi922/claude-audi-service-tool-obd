import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from audi_service import store
from audi_service.ui import server


R8 = {"gateway": "1F", "tpms": "29", "engines": ["01", "15"], "cluster": "07", "oil_group": 9}


def test_build_commands_maps_reads():
    assert server.build_commands("check", roles=R8) == ([["info"], ["vag-info", "1F"]], None)
    assert server.build_commands("dtc", "29") == ([["vag-dtc", "29"]], None)
    assert server.build_commands("blocks", "29", [3, 6, 999, 9]) == ([["vag-blocks", "29", "3", "6", "9"]], None)


def test_refresh_reads_what_the_panel_shows():
    assert server.build_commands("refresh", "29", roles=R8) == (
        [["vag-dtc", "29"], ["vag-blocks", "29", "3", "6", "9", "12", "15", "16"]], None)
    assert server.build_commands("refresh", "01", roles=R8) == (
        [["vag-info", "01"], ["vag-dtc", "01"], ["vag-blocks", "01", "4", "9", "11"]], None)
    assert server.build_commands("refresh", "07", roles=R8) == ([["vag-info", "07"], ["vag-dtc", "07"]], None)


def test_build_commands_writes_need_their_confirmation_word():
    assert server.build_commands("recode-dry", "29", expect="0422426") == (
        [["vag-recode-same", "29", "--expect", "0422426"]], None)
    assert server.build_commands("recode", "29", expect="0422426") == (
        [["vag-recode-same", "29", "--expect", "0422426", "--send"]], "RECODE 0422426")
    assert server.build_commands("clear", "29") == ([["vag-clear", "29"]], "CLEAR 29")


@pytest.mark.parametrize("args", [("dtc", "29; rm"), ("dtc", None), ("recode", "29", None, "42"),
                                  ("blocks", "29", []), ("raw", "29"), ("unknown",)])
def test_build_commands_refuses_anything_else(args):
    with pytest.raises(ValueError):
        server.build_commands(*args)


def test_group_text_decodes_text_triplets():
    v = ("raw 5F 28 20 | raw 20 20 20 | raw 31 2E 30 | 12334.0 count  (raw 30 30 2E) | raw 30 30 30 | "
         "raw 2E 30 30 | raw 34 20 53 | raw 74 61 74 | raw 75 73 20 | raw 30 30 68")
    assert server.group_text(v) == "1.000.000.004 Status 00h"
    assert server.group_text("1.000.000.002 Status 00h\x00\xad") == "1.000.000.002 Status 00h"


def test_ident_fallback_reads_long_coding_identity():
    raw = (b"1K0907530L  0180\x10\x00\x00\x00\x00\x00\x00\x00\x00\x00J533__Gateway   H15 ").hex()
    assert server.ident_fallback(raw) == ("1K0907530L", "0180", "J533 Gateway H15")


@pytest.fixture
def page(tmp_path, monkeypatch):
    db = tmp_path / "h.sqlite"
    store.Store(str(db)).close()
    jobs = server.Jobs(str(db))
    started = []

    def fake_run(job, commands, word):  # never touch the adapter in tests
        started.append((commands, word))
        time.sleep(0.3)
        with jobs.lock:
            job["state"] = "ok"
    monkeypatch.setattr(jobs, "_run", fake_run)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(str(db), jobs))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", started
    httpd.shutdown()


def post(url, body, ctype="application/json"):
    req = urllib.request.Request(url + "/api/run", data=json.dumps(body).encode(), headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_write_refused_without_exact_confirmation(page):
    url, started = page
    code, body = post(url, {"action": "clear", "id": "29", "confirm": "clear 29"})
    assert code == 400 and "CLEAR 29" in body["error"]
    assert started == []


def test_write_runs_with_confirmation_and_only_one_at_a_time(page):
    url, started = page
    assert post(url, {"action": "clear", "id": "29", "confirm": "CLEAR 29"})[0] == 202
    code, body = post(url, {"action": "dtc", "id": "29"})
    assert code == 409
    assert started == [([["vag-clear", "29"]], "CLEAR 29")]


def test_form_posts_are_refused(page):
    url, started = page
    assert post(url, {"action": "check"}, ctype="text/plain")[0] == 415
    assert started == []


def test_status_and_static_on_empty_db(page):
    url, _ = page
    with urllib.request.urlopen(url + "/api/status") as r:
        st = json.load(r)
    assert st["vehicle"] is None and "port" in st
    with urllib.request.urlopen(url + "/") as r:
        assert b"Modules" in r.read()
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(url + "/../server.py")


def test_detail_joins_field_only_groups_and_reads_oil(tmp_path):
    db = str(tmp_path / "h.sqlite")
    st = store.Store(db)
    c = st.db
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO module (locator, address, protocol, first_seen, last_seen) VALUES ('tp20:01', 1, 'tp20', 'x', 'x')")
    mid = c.execute("SELECT id FROM module").fetchone()[0]
    rows = [("2026-12-13T12:25:21.907+00:00", "kwp:block:009:1", 62.0, "mm", "62.0 mm"),
            ("2026-12-13T12:25:21.908+00:00", "kwp:block:009:2", 38.0, "mm", "38.0 mm"),
            ("2026-12-13T12:25:21.502+00:00", "kwp:block:004:3", 93.0, "°C", "93.0 °C")]
    for ts, key, num, unit, text in rows:
        c.execute("INSERT INTO reading (session_id, module_id, ts, source, key, value_num, value_text, unit) "
                  "VALUES (1, ?, ?, 'kwp-block', ?, ?, ?, ?)", (mid, ts, key, num, text, unit))
    c.execute("INSERT INTO finding (topic, title, body, status, shareable, created_at, updated_at) VALUES ('oil', 'oil level', 'b', 'hypothesis', 0, 'x', 'x')")
    c.commit()
    st.close()
    d = server.module_detail(db, "01", roles=R8)
    assert {"group": 9, "text": "62.0 mm | 38.0 mm", "ts": "2026-12-13T12:25:21.908+00:00"} in d["groups"]
    assert d["oil"] == [{"ts": "2026-12-13T12:25:21.907+00:00", "mm": 62.0, "field2": 38.0, "coolant": 93.0}]
    assert [f["title"] for f in d["findings"]] == ["oil level"]


def test_unconfigured_car_gets_plain_actions():
    none = {"gateway": None, "tpms": None, "engines": [], "cluster": None, "oil_group": None}
    assert server.build_commands("check", roles=none) == ([["info"]], None)
    assert server.build_commands("refresh", "29", roles=none) == ([["vag-info", "29"], ["vag-dtc", "29"]], None)


def test_setup_action_runs_init_json():
    assert server.build_commands("setup") == ([["init", "--json"]], None)


def test_setup_state_masks_values():
    s = server.setup_state({"AUDI_SERVICE_SETUP_DONE": "2026-12-13", "AUDI_SERVICE_VIN": "WAUZZZ0000X000123",
                            "AUDI_SERVICE_ADAPTER_SERIAL": "000000000999", "AUDI_SERVICE_PORT": "/dev/x"})
    assert s == {"done": True, "date": "2026-12-13", "port": "/dev/x", "adapter_serial": "000…999",
                 "vin": "WAUZZZ…123"}
    assert server.setup_state({})["done"] is False


def test_field_only_text_group_is_decoded(tmp_path):
    db = str(tmp_path / "h.sqlite")
    st = store.Store(db)
    c = st.db
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO module (locator, address, protocol, first_seen, last_seen) VALUES ('tp20:29', 41, 'tp20', 'x', 'x')")
    mid = c.execute("SELECT id FROM module").fetchone()[0]
    fields = ["raw 5F 28 20", "raw 20 20 20", "raw 31 2E 30", "12334.0 count  (raw 30 30 2E)", "raw 30 30 30",
              "raw 2E 30 30", "raw 34 20 53", "raw 74 61 74", "raw 75 73 20", "raw 30 30 68"]
    for i, v in enumerate(fields, 1):
        c.execute("INSERT INTO reading (session_id, module_id, ts, source, key, value_text) "
                  "VALUES (1, ?, '2026-12-13T13:23:00.000+00:00', 'kwp-block', ?, ?)", (mid, f"kwp:block:003:{i}", v))
    c.commit()
    st.close()
    g = [x for x in server.module_detail(db, "29", roles=R8)["groups"] if x["group"] == 3][0]
    assert g["text"] == "1.000.000.004 Status 00h"


def test_group_text_keeps_first_char_and_drops_trailing_fields():
    v = "raw 5F 0D 30 | raw 2E 30 30 | raw 30 2E 30 | raw 30 30 2E | raw 30 30 31 | raw 25 00 AD"
    assert server.group_text(v) == "0.000.000.001"
