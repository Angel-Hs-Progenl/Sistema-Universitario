"""Control de cuota compartido en PostgreSQL, con transporte HTTP simulado."""

import io
import json
from datetime import timedelta
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from app.core.database import SessionLocal
from app.modules.evaluacion_docente import analysis_worker as worker
from app.modules.evaluacion_docente import groq_service as groq
from app.modules.evaluacion_docente.analysis_provider_quota_service import (
    registrar_pausa,
    segundos_de_pausa,
)
from app.modules.evaluacion_docente.models import (
    EvaluationAIJob,
    EvaluationAIProviderState,
)
from sqlalchemy import func, select
from test_analysis_cache import publicado  # noqa: F401
from test_analysis_worker import _registrar


def _configurar(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "clave-ficticia-de-prueba")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")


def _respuesta(*_args, **_kwargs):
    return io.BytesIO(json.dumps({
        "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
    }).encode("utf-8"))


def test_429_manual_persiste_y_pausa_worker(publicado, monkeypatch):  # noqa: F811
    _configurar(monkeypatch)
    admin, url, _, _, modulo = publicado
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "true")
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    llamadas = []

    def limite(solicitud, **_kwargs):
        llamadas.append(solicitud.full_url)
        raise HTTPError(groq.GROQ_URL, 429, "Simulado", {"Retry-After": "120"}, None)

    def analizar(*_args, **_kwargs):
        return groq.analizar_con_groq("Comentario ficticio", formato_json=True)

    monkeypatch.setattr(groq, "urlopen", limite)
    monkeypatch.setattr(modulo, "analizar_comentarios", analizar)
    identificador = _registrar(publicado)

    respuesta = admin.post(url)
    assert respuesta.status_code == 429, respuesta.text
    assert int(respuesta.headers["Retry-After"]) == 120
    assert len(llamadas) == 1

    with SessionLocal.begin() as db:
        assert segundos_de_pausa(db, provider="groq") > 0
        vencimiento = db.get(EvaluationAIProviderState, "groq").retry_at

    respuesta = admin.post(url)
    assert respuesta.status_code == 429, respuesta.text
    assert 0 < int(respuesta.headers["Retry-After"]) <= 120
    assert worker.procesar_una_tarea() is False
    assert len(llamadas) == 1
    with SessionLocal() as db:
        assert db.get(EvaluationAIProviderState, "groq").retry_at == vencimiento
        tarea = db.get(EvaluationAIJob, identificador)
        assert tarea.status == "pendiente"
        assert tarea.attempts == 0


def test_groq_reanuda_al_vencer_pausa(publicado, monkeypatch):  # noqa: F811
    assert publicado is not None
    _configurar(monkeypatch)
    llamadas = []

    def simular(*args, **kwargs):
        llamadas.append(1)
        return _respuesta(*args, **kwargs)

    monkeypatch.setattr(groq, "urlopen", simular)
    with SessionLocal.begin() as db:
        registrar_pausa(db, provider="groq", segundos=120)
    with pytest.raises(groq.GroqRateLimitError):
        groq.analizar_con_groq("Datos ficticios", formato_json=True)
    assert not llamadas

    with SessionLocal.begin() as db:
        db.get(EvaluationAIProviderState, "groq").retry_at = (
            db.scalar(select(func.clock_timestamp())) - timedelta(seconds=1)
        )
    assert groq.analizar_con_groq("Datos ficticios", formato_json=True) == "{}"
    assert len(llamadas) == 1


def test_groq_no_envia_si_otro_proceso_tiene_bloqueo(publicado, monkeypatch):  # noqa: F811
    assert publicado is not None
    _configurar(monkeypatch)
    llamadas = []

    def simular(*args, **kwargs):
        llamadas.append(1)
        return _respuesta(*args, **kwargs)

    monkeypatch.setattr(groq, "urlopen", simular)
    with SessionLocal.begin() as db:
        db.execute(select(func.pg_advisory_xact_lock(groq.BLOQUEO_SOLICITUD_GROQ)))
        with pytest.raises(RuntimeError, match="Groq está ocupado"):
            groq.analizar_con_groq("Datos ficticios", formato_json=True)
        assert not llamadas
    assert groq.analizar_con_groq("Datos ficticios", formato_json=True) == "{}"
    assert len(llamadas) == 1


def test_groq_revalida_pausa_antes_de_reintentar(publicado, monkeypatch):  # noqa: F811
    assert publicado is not None
    _configurar(monkeypatch)
    llamadas = []

    def temporal(solicitud, **_kwargs):
        llamadas.append(solicitud.full_url)
        raise HTTPError(groq.GROQ_URL, 503, "Simulado", {}, None)

    def otra_solicitud_registra_pausa(_segundos):
        with SessionLocal.begin() as db:
            registrar_pausa(db, provider="groq", segundos=120)

    monkeypatch.setattr(groq, "urlopen", temporal)
    monkeypatch.setattr(groq, "time", SimpleNamespace(sleep=otra_solicitud_registra_pausa))
    with pytest.raises(groq.GroqRateLimitError):
        groq.analizar_con_groq("Datos ficticios", formato_json=True)
    assert len(llamadas) == 1
