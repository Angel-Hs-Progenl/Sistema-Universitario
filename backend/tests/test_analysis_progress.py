"""Consulta de progreso de IA sin llamadas externas."""

from datetime import timedelta

from app.core.database import SessionLocal
from app.core.models import now
from app.modules.evaluacion_docente.analysis_provider_quota_service import (
    registrar_pausa,
)
from app.modules.evaluacion_docente.models import EvaluationAIJob, Period
from sqlalchemy import select
from test_analysis_queue_publication import periodo_cerrado  # noqa: F401


def _publicar(datos, monkeypatch, *, automatico="true"):
    admin, periodo, _ = datos
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", automatico)
    respuesta = admin.post(
        f"/api/v1/evaluacion-docente/periodos/{periodo}/estado",
        json={"status": "publicado", "version": 4},
    )
    assert respuesta.status_code == 200, respuesta.text
    return f"/api/v1/evaluacion-docente/analisis-ia/cola?period_id={periodo}"


def test_progreso_permisos_y_estado(periodo_cerrado, clients, monkeypatch):  # noqa: F811
    admin, periodo, _ = periodo_cerrado
    url = f"/api/v1/evaluacion-docente/analisis-ia/cola?period_id={periodo}"
    assert admin.get(url).status_code == 409
    _publicar(periodo_cerrado, monkeypatch)
    assert clients["docente"].get(url).status_code == 403
    assert clients["estudiante"].get(url).status_code == 403
    respuesta = admin.get(url)
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["conteos"]["pendiente"] == 1
    assert datos["total_elegibles"] == 1
    assert datos["porcentaje_completado"] == 0
    assert datos["docentes"][0]["intentos"] == 0
    assert "lock_token" not in datos["docentes"][0]
    assert "comments" not in datos["docentes"][0]
    assert sum(datos["conteos"].values()) == datos["total_docentes"]
    with SessionLocal() as db:
        tarea = db.scalar(select(EvaluationAIJob).where(EvaluationAIJob.period_id == periodo))
        assert tarea.attempts == 0
        assert tarea.status == "pendiente"


def test_progreso_respeta_privacidad(periodo_cerrado, monkeypatch):  # noqa: F811
    admin, periodo, _ = periodo_cerrado
    with SessionLocal.begin() as db:
        db.get(Period, periodo).minimum_responses = 3
    url = _publicar(periodo_cerrado, monkeypatch)
    respuesta = admin.get(url)
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["conteos"]["no_disponible"] == 1
    assert datos["total_elegibles"] == 0
    assert datos["porcentaje_completado"] == 0


def test_progreso_pausa_y_reserva_vencida(periodo_cerrado, monkeypatch):  # noqa: F811
    admin, periodo, _ = periodo_cerrado
    url = _publicar(periodo_cerrado, monkeypatch, automatico="false")
    respuesta = admin.get(url)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["conteos"]["sin_tarea"] == 1
    assert respuesta.json()["automatizacion_habilitada"] is False
    # Datos ficticios y fixture que impide las llamadas a IA.
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "true")
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    assert admin.post(url).status_code == 200
    with SessionLocal.begin() as db:
        registrar_pausa(db, provider="groq", segundos=60)
        tarea = db.scalar(select(EvaluationAIJob).where(EvaluationAIJob.period_id == periodo))
        tarea.status = "procesando"
        tarea.locked_until = now() - timedelta(seconds=1)
        tarea.lock_token = "reserva-vencida"
        tarea.attempts = 1
    respuesta = admin.get(url)
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["provider"] == "groq"
    assert 0 < datos["segundos_pausa"] <= 60
    assert datos["conteos"]["pendiente"] == 1
    assert datos["docentes"][0]["intentos"] == 1
    with SessionLocal() as db:
        tarea = db.scalar(select(EvaluationAIJob).where(EvaluationAIJob.period_id == periodo))
        assert tarea.status == "procesando"
        assert tarea.lock_token == "reserva-vencida"
