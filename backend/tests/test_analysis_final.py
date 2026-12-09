"""Reintento administrativo y notificaciones, sin solicitudes reales a IA."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from app.core.database import SessionLocal
from app.core.models import Notification, User, now
from app.modules.evaluacion_docente import analysis_worker as worker
from app.modules.evaluacion_docente.models import EvaluationAIJob
from sqlalchemy import func, select
from test_analysis_cache import publicado  # noqa: F401
from test_analysis_queue_publication import periodo_cerrado  # noqa: F401
from test_analysis_worker import _registrar
from test_integration_modules import EVD


def _publicar(datos, monkeypatch):
    admin, periodo, _ = datos
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    respuesta = admin.post(
        f"{EVD}/periodos/{periodo}/estado",
        json={"status": "publicado", "version": 4},
    )
    assert respuesta.status_code == 200, respuesta.text
    return admin, periodo, f"{EVD}/analisis-ia/cola/reintentar?period_id={periodo}"


def test_reintento_permisos_y_fallido(periodo_cerrado, clients, monkeypatch):  # noqa: F811
    admin, periodo, url = _publicar(periodo_cerrado, monkeypatch)
    assert clients["docente"].post(url).status_code == 403
    assert clients["estudiante"].post(url).status_code == 403
    with SessionLocal.begin() as db:
        tarea = db.scalar(select(EvaluationAIJob).where(EvaluationAIJob.period_id == periodo))
        tarea.status = "fallido"
        tarea.attempts = 3
        tarea.last_error = "Fallo simulado."
        tarea.finished_at = now()
        identificador = tarea.id
    respuesta = admin.post(url)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["tareas_reintentadas"] == 1
    assert admin.post(url).json()["tareas_reintentadas"] == 0
    with SessionLocal() as db:
        tarea = db.get(EvaluationAIJob, identificador)
        assert tarea.status == "pendiente"
        assert tarea.attempts == 0
        assert tarea.last_error is None
        assert tarea.finished_at is None
        assert tarea.lock_token is None


def test_reintento_no_adelanta_pausa(periodo_cerrado, monkeypatch):  # noqa: F811
    admin, periodo, url = _publicar(periodo_cerrado, monkeypatch)
    with SessionLocal.begin() as db:
        tarea = db.scalar(select(EvaluationAIJob).where(EvaluationAIJob.period_id == periodo))
        tarea.status = "en_espera"
        tarea.next_retry_at = now() + timedelta(minutes=10)
        tarea.attempts = 1
        identificador = tarea.id
        fecha = tarea.next_retry_at
    assert admin.post(url).json()["tareas_reintentadas"] == 0
    with SessionLocal() as db:
        tarea = db.get(EvaluationAIJob, identificador)
        assert tarea.status == "en_espera"
        assert tarea.attempts == 1
        assert tarea.next_retry_at == fecha
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "false")
    assert admin.post(url).status_code == 409


def _url_aviso(url):
    periodo = parse_qs(urlsplit(url).query)["period_id"][0]
    return f"/evaluacion-docente/direccion/resultados?periodo={periodo}"


def test_notificacion_automatico_y_reutilizacion(publicado, monkeypatch):  # noqa: F811
    admin, url, llamadas, _, _ = publicado
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "false")
    identificador = _registrar(publicado)
    ruta = _url_aviso(url)
    assert worker.procesar_una_tarea() is True
    assert worker.procesar_una_tarea() is False
    assert len(llamadas) == 1
    periodo = parse_qs(urlsplit(url).query)["period_id"][0]
    respuesta = admin.post(f"{EVD}/analisis-ia/cola/reintentar?period_id={periodo}")
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["tareas_reintentadas"] == 0
    with SessionLocal() as db:
        assert db.get(EvaluationAIJob, identificador).status == "completado"
        admins = set(db.scalars(select(User.id).where(User.role == "administrador")))
        avisos = db.scalars(select(Notification).where(Notification.target_path == ruta)).all()
        assert admins
        assert {aviso.user_id for aviso in avisos} == admins
        assert len(avisos) == len(admins)
        assert all("Finalizó el análisis automático" in aviso.message for aviso in avisos)
    guardados = admin.get(url).json()["resultados"]
    assert len(guardados) == 1
    assert isinstance(guardados[0]["recomendaciones"], list)
    assert len(llamadas) == 1


def test_no_notificar_resultado_incompleto(publicado, monkeypatch):  # noqa: F811
    _, url, _, _, modulo = publicado
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "false")
    identificador = _registrar(publicado)

    def fallar(*args, **kwargs):
        raise RuntimeError("Fallo simulado.")

    monkeypatch.setattr(modulo, "analizar_comentarios", fallar)
    assert worker.procesar_una_tarea() is True
    with SessionLocal() as db:
        assert db.get(EvaluationAIJob, identificador).status == "en_espera"
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.target_path == _url_aviso(url),
        )) == 0
