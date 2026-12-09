"""Pruebas de la pausa compartida, sin solicitudes externas de IA."""

from datetime import timedelta

from app.core.database import SessionLocal
from app.modules.evaluacion_docente import analysis_worker as worker
from app.modules.evaluacion_docente.analysis_provider_quota_service import (
    registrar_pausa,
    segundos_de_pausa,
)
from app.modules.evaluacion_docente.models import (
    EvaluationAIJob,
    EvaluationAIProviderState,
)
from fastapi import HTTPException
from sqlalchemy import func, select
from test_analysis_cache import publicado  # noqa: F401
from test_analysis_worker import _registrar


def test_pausa_persiste_y_no_se_acorta(publicado):  # noqa: F811
    assert publicado is not None
    with SessionLocal.begin() as db:
        registrar_pausa(db, provider="groq", segundos=120)
        vencimiento = db.get(EvaluationAIProviderState, "groq").retry_at
    with SessionLocal.begin() as db:
        registrar_pausa(db, provider="groq", segundos=30)
        assert db.get(EvaluationAIProviderState, "groq").retry_at == vencimiento
        assert segundos_de_pausa(db, provider="groq") > 0
        assert segundos_de_pausa(db, provider="ollama") == 0


def test_worker_espera_y_reanuda(publicado, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "true")
    llamadas = []

    def simular(tarea):
        llamadas.append(tarea["id"])
        return "completado", None, 0

    monkeypatch.setattr(worker, "_ejecutar", simular)
    identificador = _registrar(publicado)
    with SessionLocal.begin() as db:
        registrar_pausa(db, provider="groq", segundos=120)
    assert worker.procesar_una_tarea() is False
    assert not llamadas
    with SessionLocal.begin() as db:
        tarea = db.get(EvaluationAIJob, identificador)
        assert tarea.status == "pendiente"
        assert tarea.attempts == 0
        db.get(EvaluationAIProviderState, "groq").retry_at = (
            db.scalar(select(func.now())) - timedelta(seconds=1)
        )
    assert worker.procesar_una_tarea() is True
    assert llamadas == [identificador]
    with SessionLocal() as db:
        assert db.get(EvaluationAIJob, identificador).status == "completado"


def test_worker_registra_pausa_ante_429(publicado, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "true")

    def fallar(_tarea):
        raise HTTPException(429, "Límite simulado", headers={"Retry-After": "120"})

    monkeypatch.setattr(worker, "_ejecutar", fallar)
    identificador = _registrar(publicado)
    assert worker.procesar_una_tarea() is True
    with SessionLocal() as db:
        assert db.get(EvaluationAIJob, identificador).status == "en_espera"
        assert segundos_de_pausa(db, provider="groq") > 0
    assert worker.procesar_una_tarea() is False
