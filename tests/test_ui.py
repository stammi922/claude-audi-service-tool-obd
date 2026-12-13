import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from audi_service import store
from audi_service.ui import server


def test_build_commands_maps_reads():
    assert server.build_commands("check") == ([["info"], ["vag-info", "1F"]], None)
    assert server.build_commands("dtc", "29") == ([["vag-dtc", "29"]], None)
    assert server.build_commands("blocks", "29", [3, 6, 999, 9]) == ([["vag-blocks", "29", "3", "6", "9"]], None)


def test_refresh_reads_what_the_panel_shows():
    assert server.build_commands("refresh", "29") == (
        [["vag-dtc", "29"], ["vag-blocks", "29", "3", "6", "9", "12", "15", "16"]], None)
    assert server.build_commands("refresh", "01") == ([["vag-info", "01"], ["vag-dtc", "01"]], None)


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
