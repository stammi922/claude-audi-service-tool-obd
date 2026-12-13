from audi_service import config


def test_load_parses_quotes_comments(tmp_path):
    p = tmp_path / ".env"
    p.write_text('# comment\n\nAUDI_SERVICE_VIN="WAUZZZ00000000000"\nAUDI_SERVICE_PORT=/dev/x # trailing\nBAD LINE\n')
    assert config.load(p) == {"AUDI_SERVICE_VIN": "WAUZZZ00000000000", "AUDI_SERVICE_PORT": "/dev/x"}


def test_load_missing_file_is_empty(tmp_path):
    assert config.load(tmp_path / "nope") == {}


def test_save_updates_in_place_keeps_comments(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# keep me\nAUDI_SERVICE_PORT=/dev/old\nOTHER=1\n")
    config.save({"AUDI_SERVICE_PORT": "/dev/new", "AUDI_SERVICE_VIN": "V"}, p)
    assert p.read_text() == "# keep me\nAUDI_SERVICE_PORT=/dev/new\nOTHER=1\nAUDI_SERVICE_VIN=V\n"


def test_save_none_removes_key(tmp_path):
    p = tmp_path / ".env"
    p.write_text("AUDI_SERVICE_PORT=/dev/old\nOTHER=1\n")
    config.save({"AUDI_SERVICE_PORT": None}, p)
    assert p.read_text() == "OTHER=1\n"


def test_roles_parses_lists():
    r = config.roles({"AUDI_SERVICE_TPMS_ID": "29", "AUDI_SERVICE_ENGINE_IDS": "01, 15",
                      "AUDI_SERVICE_OIL_GROUP": "9", "AUDI_SERVICE_GATEWAY_ID": "1f"})
    assert r == {"gateway": "1F", "tpms": "29", "engines": ["01", "15"], "cluster": None, "oil_group": 9}


def test_roles_empty():
    assert config.roles({}) == {"gateway": None, "tpms": None, "engines": [], "cluster": None, "oil_group": None}


def test_env_var_wins(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    p.write_text("AUDI_SERVICE_PORT=/dev/file\nAUDI_SERVICE_VIN=FILEVIN\n")
    monkeypatch.setenv("AUDI_SERVICE_PORT", "/dev/env")
    monkeypatch.delenv("AUDI_SERVICE_VIN", raising=False)
    merged = config.apply(p)
    assert merged["AUDI_SERVICE_PORT"] == "/dev/env"
    assert merged["AUDI_SERVICE_VIN"] == "FILEVIN"
