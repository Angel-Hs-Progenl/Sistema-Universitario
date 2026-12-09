"""Recuperación de reservas interrumpidas con PostgreSQL de pruebas."""

from datetime import timedelta

from app.core.database import SessionLocal
from app.core.models import now
from app.modules.evaluacion_docente import analysis_worker as worker
from app.modules.evaluacion_docente.analysis_queue_service import (
    finalizar_tarea,
    renovar_bloqueo,
    tomar_tarea,
)
from app.modules.evaluacion_docente.analysis_storage_service import (
    obtener_configuracion_analisis,
)
from app.modules.evaluacion_docente.models import EvaluationAIAnalysis, EvaluationAIJob
from sqlalchemy import func, select
from test_analysis_cache import publicado  # noqa: F401
from test_analysis_worker import _registrar


def _reservar(datos_publicados, monkeypatch):
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "false")
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    with SessionLocal() as db:
        assert db.scalar(select(func.current_database())) == "uto_test"
    identificador = _registrar(datos_publicados)
    with SessionLocal.begin() as db:
        reserva = tomar_tarea(db, **obtener_configuracion_analisis())
        assert reserva is not None
        assert reserva["id"] == identificador
    return reserva


def _vencer_reserva(reserva):
    # Simula que el proceso terminó sin liberar su reserva.
    with SessionLocal.begin() as db:
        tarea = db.get(EvaluationAIJob, reserva["id"])
        tarea.locked_until = now() - timedelta(seconds=1)


def test_recupera_tarea_interrumpida(publicado, monkeypatch):  # noqa: F811
    _, _, llamadas, _, _ = publicado
    reserva = _reservar(publicado, monkeypatch)

    # Una reserva vigente no se puede tomar de nuevo.
    assert worker.procesar_una_tarea() is False
    assert not llamadas

    _vencer_reserva(reserva)
    assert worker.procesar_una_tarea() is True
    assert worker.procesar_una_tarea() is False
    assert len(llamadas) == 1
    with SessionLocal() as db:
        tarea = db.get(EvaluationAIJob, reserva["id"])
        assert tarea.status == "completado"
        assert tarea.attempts == 2
        assert tarea.lock_token is None
        assert tarea.locked_until is None
        assert tarea.finished_at is not None


def test_reserva_anterior_no_puede_modificar_tarea(publicado, monkeypatch):  # noqa: F811
    anterior = _reservar(publicado, monkeypatch)
    _vencer_reserva(anterior)

    with SessionLocal.begin() as db:
        nueva = tomar_tarea(db, **obtener_configuracion_analisis())
        assert nueva is not None
        assert nueva["id"] == anterior["id"]
        assert nueva["lock_token"] != anterior["lock_token"]
        assert not renovar_bloqueo(
            db, tarea_id=anterior["id"], lock_token=anterior["lock_token"]
        )
        assert not finalizar_tarea(
            db,
            tarea_id=anterior["id"],
            lock_token=anterior["lock_token"],
            estado="completado",
        )
        assert renovar_bloqueo(
            db, tarea_id=nueva["id"], lock_token=nueva["lock_token"]
        )

    with SessionLocal() as db:
        tarea = db.get(EvaluationAIJob, nueva["id"])
        assert tarea.status == "procesando"
        assert tarea.lock_token == nueva["lock_token"]
        assert tarea.attempts == 2


def test_recupera_resultado_guardado_antes_de_interrupcion(publicado, monkeypatch):  # noqa: F811
    _, _, llamadas, _, _ = publicado
    reserva = _reservar(publicado, monkeypatch)

    # Guarda el análisis pero omite finalizar la tarea, como en un cierre abrupto.
    assert worker._ejecutar(reserva) == ("completado", None, 0)
    assert len(llamadas) == 1
    with SessionLocal() as db:
        assert db.get(EvaluationAIJob, reserva["id"]).status == "procesando"
        assert db.scalar(select(func.count()).select_from(EvaluationAIAnalysis)) == 1

    _vencer_reserva(reserva)
    assert worker.procesar_una_tarea() is True
    assert worker.procesar_una_tarea() is False
    # El análisis ya guardado se reutiliza sin volver a llamar a la IA.
    assert len(llamadas) == 1
    with SessionLocal() as db:
        tarea = db.get(EvaluationAIJob, reserva["id"])
        assert tarea.status == "completado"
        assert tarea.attempts == 2
        assert db.scalar(select(func.count()).select_from(EvaluationAIAnalysis)) == 1
