import json

from audi_service import cli, config


def test_init_no_car_creates_env_and_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ENV_PATH", tmp_path / ".env")
    db = tmp_path / "h.sqlite"
    assert cli.main(["--db", str(db), "init", "--no-car"]) == 0
    assert db.exists()
    env = config.load(tmp_path / ".env")
    assert env["AUDI_SERVICE_DB"] == str(db)
    assert "AUDI_SERVICE_SETUP_DONE" not in env or env["AUDI_SERVICE_SETUP_DONE"] == ""


def test_init_without_adapter_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr("audi_service.adapter.find_port", lambda: None)
    assert cli.main(["--db", str(tmp_path / "h.sqlite"), "init", "--json"]) == 1
    events = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    assert events[-1]["step"] == "adapter" and events[-1]["state"] == "fail"
