"""Protecciones del comando portable, sin conectar a bases de la aplicación."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import pytest
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

spec = importlib.util.spec_from_file_location("portable_demo", Path(__file__).with_name("prepare_demo.py"))
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def test_profile_switch_preserves_other_settings_and_restores_selected_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    original = tmp_path / ".env"
    original.write_text("APP_ENV=development\nAPP_ORIGIN=http://localhost:5173\nOTHER_SETTING=conservar\nDATABASE_URL=old\n", encoding="utf-8")
    profile = tmp_path / "private.env"
    profile.write_text("DATABASE_URL=example-connection\nDATA_DIR=./data/example\nSMTP_HOST=\n", encoding="utf-8")
    demo.apply_profile(profile)
    result = dotenv_values(original)
    assert result["DATABASE_URL"] == "example-connection"
    assert result["DATA_DIR"] == "./data/example"
    assert result["OTHER_SETTING"] == "conservar"
    assert result["APP_ENV"] == "development"
    assert result["APP_ORIGIN"] == "http://localhost:5173"
    assert result["SMTP_HOST"] == ""
    assert not (tmp_path / ".env.demo-switch.tmp").exists()


@pytest.mark.parametrize("environment,url,message", [
    ("production", "postgresql+psycopg://example@127.0.0.1/example", "development"),
    ("development", "postgresql+psycopg://example@db.example.invalid/example", "local"),
])
def test_rejects_production_and_remote_databases_before_backup(tmp_path, monkeypatch, environment, url, message):
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setattr("sys.argv", ["prepare_demo.py"])
    (tmp_path / ".env").write_text(f"APP_ENV={environment}\nDATABASE_URL={url}\n", encoding="utf-8")
    monkeypatch.setattr(demo.database, "backup", lambda: pytest.fail("No debe respaldar ni modificar un destino rechazado"))
    with pytest.raises(RuntimeError, match=message):
        demo.main()


def test_docker_restore_uses_selected_database_and_binary_stdin(tmp_path, monkeypatch):
    monkeypatch.setattr(demo.shutil, "which", lambda name: "docker" if name == "docker" else None)
    monkeypatch.setattr(Path, "is_file", lambda path: False)
    monkeypatch.setenv("POSTGRES_PORT", "5433")
    dump = tmp_path / "example.dump"
    dump.write_bytes(b"PGDMP-example-only")
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        assert kwargs["stdin"].read() == b"PGDMP-example-only"
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(demo.subprocess, "run", run)
    demo.restore_copy(make_url("postgresql+psycopg://uto@127.0.0.1:5433/siaca_copy_example"), dump)
    assert calls == [["docker", "compose", "exec", "-T", "db", "pg_restore", "-U", "uto", "-d", "siaca_copy_example", "--exit-on-error"]]
