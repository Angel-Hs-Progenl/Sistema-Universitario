"""La API solo acepta el origen público y el esquema de un proxy confiable."""

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

import app.main as main_module
from app.core.security import valid_https_origin


def test_https_origin_must_be_an_origin_without_path_or_credentials():
    assert valid_https_origin("https://portal.example.test")
    assert not valid_https_origin("http://portal.example.test")
    assert not valid_https_origin("https://portal.example.test/api")
    assert not valid_https_origin("https://user@portal.example.test")
    assert not valid_https_origin("https://portal.example.test:invalid")


def test_public_origin_cannot_be_bypassed_by_app_origins():
    env = os.environ.copy()
    env.update(
        APP_ENV="production",
        APP_ORIGIN="http://portal.example.test",
        APP_ORIGINS="https://portal.example.test",
    )
    env["PYTHONPATH"] = (
        str(Path(__file__).resolve().parents[1])
        + os.pathsep
        + env.get("PYTHONPATH", "")
    )
    result = subprocess.run(
        [sys.executable, "-c", "import app.core.security"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "APP_ORIGIN" in result.stderr

    env.update(APP_ORIGIN="https://portal.example.test", APP_ORIGINS="http://otro.example.test")
    result = subprocess.run(
        [sys.executable, "-c", "import app.core.security"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "APP_ORIGINS" in result.stderr


def test_google_check_omits_environment_values_and_callback():
    env = os.environ.copy()
    env.update(APP_ENV="development", APP_ORIGIN="http://127.0.0.1:5173")
    result = subprocess.run(
        [sys.executable, "backend/check_google_access.py", "--local"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "APP_ENV esperado:" in result.stdout
    assert "http://127.0.0.1:5173" not in result.stdout
    assert "/api/v1/auth/google/callback" not in result.stdout


def test_google_check_rejects_raw_server_ip_without_printing_it():
    env = os.environ.copy()
    env.update(
        APP_ENV="production",
        APP_ORIGIN="https://192.0.2.57",
        GOOGLE_CLIENT_ID="example-client-id",
        GOOGLE_CLIENT_SECRET="example-client-secret",
    )
    result = subprocess.run(
        [sys.executable, "backend/check_google_access.py"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "APP_ORIGIN HTTPS con dominio: pendiente" in result.stdout
    assert "192.0.2.57" not in result.stdout


def test_production_requires_public_host_and_trusted_https(monkeypatch):
    monkeypatch.setattr(main_module, "PRODUCTION", True)
    monkeypatch.setattr(main_module, "PUBLIC_HOST", "portal.example.test")

    with TestClient(main_module.app, base_url="https://portal.example.test") as client:
        assert client.get("/api/health").status_code == 200

    with TestClient(main_module.app, base_url="https://otro.example.test") as client:
        assert client.get("/api/health").status_code == 400

    with TestClient(main_module.app, base_url="http://portal.example.test") as client:
        assert client.get("/api/health").status_code == 400
        # Un encabezado enviado por el cliente no equivale a un proxy confiable.
        assert client.get(
            "/api/health", headers={"X-Forwarded-Proto": "https"}
        ).status_code == 400

    trusted_proxy = ProxyHeadersMiddleware(main_module.app, trusted_hosts=["testclient"])
    with TestClient(trusted_proxy, base_url="http://portal.example.test") as client:
        assert client.get(
            "/api/health", headers={"X-Forwarded-Proto": "https"}
        ).status_code == 200
