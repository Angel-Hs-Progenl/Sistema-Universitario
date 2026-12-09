
"""Pruebas del trabajador sobre PostgreSQL de pruebas, sin solicitudes reales."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from app.core.database import SessionLocal
from app.core.models import now
from app.modules.evaluacion_docente import analysis_worker as worker
from app.modules.evaluacion_docente.analysis_queue_service import registrar_tarea
from app.modules.evaluacion_docente.groq_service import GroqRateLimitError
from app.modules.evaluacion_docente.models import (
    EvaluationAIAnalysis,
    EvaluationAIJob,
    Period,
)
from sqlalchemy import select
from test_analysis_cache import publicado  # noqa: F401

# ===== REGISTRO DE TAREAS DE PRUEBA =====

def _registrar(datos_publicados):
    """Registra una tarea y comprueba que no se duplique."""

    _, url, _, _, modulo = datos_publicados

    params = parse_qs(urlsplit(url).query)

    periodo = int(params["period_id"][0])
    docente = params["teacher_id"][0]

    with SessionLocal.begin() as db:

        reporte = modulo.results_for(
            db,
            db.get(Period, periodo),
            docente,
        )

        clave = modulo._clave_analisis(
            periodo,
            reporte,
            modulo._comentarios_para_analisis(reporte),
        )

        identificador = registrar_tarea(db, **clave)

        assert identificador is not None

        # No permitir tareas duplicadas.
        assert registrar_tarea(db, **clave) is None

    return identificador


# ===== PRUEBA 1: PROCESAMIENTO EXITOSO =====

def test_worker_completa_y_reutiliza(publicado, monkeypatch):  # noqa: F811
    """Comprueba que el trabajador complete y guarde el análisis."""

    monkeypatch.setenv(
        "AI_AUTO_ANALYSIS_ENABLED",
        "true",
    )

    _, _, llamadas, _, _ = publicado

    identificador = _registrar(publicado)

    assert worker.procesar_una_tarea() is True

    # No debe volver a procesar una tarea completada.
    assert worker.procesar_una_tarea() is False

    assert len(llamadas) == 1

    with SessionLocal() as db:

        tarea = db.get(
            EvaluationAIJob,
            identificador,
        )

        assert tarea.status == "completado"
        assert tarea.attempts == 1
        assert tarea.lock_token is None
        assert tarea.finished_at is not None

        assert db.scalar(
            select(EvaluationAIAnalysis.id)
        ) is not None


# ===== PRUEBA 2: CONTROL DEL LÍMITE DE GROQ =====

def test_worker_respeta_limite(publicado, monkeypatch):  # noqa: F811
    """Comprueba que el trabajador respete el límite de Groq."""

    monkeypatch.setenv(
        "AI_AUTO_ANALYSIS_ENABLED",
        "true",
    )

    # La fixture contiene datos ficticios.
    # La llamada al proveedor se sustituye por un error simulado.
    monkeypatch.setenv(
        "AI_PROVIDER",
        "groq",
    )

    monkeypatch.setenv(
        "AI_ALLOW_EXTERNAL_EVALUATIONS",
        "true",
    )

    _, _, _, _, modulo = publicado

    def fallar(*args, **kwargs):
        raise GroqRateLimitError(45)

    monkeypatch.setattr(
        modulo,
        "analizar_comentarios",
        fallar,
    )

    identificador = _registrar(publicado)

    antes = now()

    assert worker.procesar_una_tarea() is True

    # No reintentar inmediatamente después del límite.
    assert worker.procesar_una_tarea() is False

    with SessionLocal() as db:

        tarea = db.get(
            EvaluationAIJob,
            identificador,
        )

        assert tarea.status == "en_espera"

        assert tarea.next_retry_at >= (
            antes + timedelta(seconds=45)
        )

        assert tarea.lock_token is None
        assert tarea.attempts == 1

        # No guardar un análisis incompleto.
        assert db.scalar(
            select(EvaluationAIAnalysis.id)
        ) is None


# ===== PRUEBA 3: PROTECCIÓN DE TAREAS OBSOLETAS =====

def test_worker_omite_clave_obsoleta(publicado, monkeypatch):  # noqa: F811
    """Evita procesar tareas cuyos datos ya no coinciden."""

    monkeypatch.setenv(
        "AI_AUTO_ANALYSIS_ENABLED",
        "true",
    )

    _, _, llamadas, _, _ = publicado

    identificador = _registrar(publicado)

    # Simular una huella digital desactualizada.
    with SessionLocal.begin() as db:

        tarea = db.get(
            EvaluationAIJob,
            identificador,
        )

        tarea.input_hash = "0" * 64

    assert worker.procesar_una_tarea() is True

    # No debe llamar a la IA si la tarea está obsoleta.
    assert not llamadas

    with SessionLocal() as db:

        tarea = db.get(
            EvaluationAIJob,
            identificador,
        )

        assert tarea.status == "omitido"

        assert db.scalar(
            select(EvaluationAIAnalysis.id)
        ) is None
