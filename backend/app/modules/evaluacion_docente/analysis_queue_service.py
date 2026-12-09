"""Administración transaccional de la cola de análisis docente."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ...core.models import now
from .models import EvaluationAIJob

VIGENCIA_BLOQUEO = 300

MOTIVOS = {
    "limite_groq": "Límite de uso del proveedor de IA.",
    "error_temporal": "Fallo temporal durante el análisis.",
    "error_permanente": "El análisis requiere revisión técnica.",
    "no_disponible": "Resultados no disponibles para el análisis.",
    "configuracion_cambiada": "La configuración o los datos del análisis cambiaron.",
    "intentos_agotados": "Se agotaron los intentos de procesamiento.",
}


def registrar_tarea(
    db: Session,
    *,
    period_id: int,
    teacher_id: str,
    provider: str,
    model: str,
    analysis_version: str,
    input_hash: str,
):
    """Registra una tarea nueva; no modifica otra que ya existe."""
    sentencia = insert(EvaluationAIJob).values(
        period_id=period_id,
        teacher_id=teacher_id,
        provider=provider,
        model=model,
        analysis_version=analysis_version,
        input_hash=input_hash,
    ).on_conflict_do_nothing(
        constraint="unique_evaluation_ai_job",
    ).returning(EvaluationAIJob.id)

    return db.execute(sentencia).scalar_one_or_none()


def tomar_tarea(
    db: Session,
    *,
    provider: str,
    model: str,
    analysis_version: str,
):
    """Reserva una tarea disponible para un trabajador compatible."""
    fecha = now()
    job = EvaluationAIJob

    consulta = (
        select(job)
        .where(
            job.provider == provider,
            job.model == model,
            job.analysis_version == analysis_version,
            or_(
                and_(
                    job.status.in_(("pendiente", "en_espera")),
                    job.next_retry_at <= fecha,
                ),
                and_(
                    job.status == "procesando",
                    or_(job.locked_until.is_(None), job.locked_until <= fecha),
                ),
            ),
        )
        .order_by(job.next_retry_at, job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )

    tarea = db.scalar(consulta)
    if tarea is None:
        return None

    tarea.status = "procesando"
    tarea.attempts += 1
    tarea.lock_token = uuid4().hex
    tarea.locked_until = fecha + timedelta(seconds=VIGENCIA_BLOQUEO)
    tarea.started_at = fecha
    tarea.finished_at = None
    tarea.updated_at = fecha
    db.flush()

    return {
        "id": tarea.id,
        "period_id": tarea.period_id,
        "teacher_id": tarea.teacher_id,
        "provider": tarea.provider,
        "model": tarea.model,
        "analysis_version": tarea.analysis_version,
        "input_hash": tarea.input_hash,
        "attempts": tarea.attempts,
        "lock_token": tarea.lock_token,
    }


def _actualizar_reserva(db, tarea_id, lock_token, fecha, valores):
    """Impide que un trabajador con una reserva vencida modifique la tarea."""
    sentencia = (
        update(EvaluationAIJob)
        .where(
            EvaluationAIJob.id == tarea_id,
            EvaluationAIJob.status == "procesando",
            EvaluationAIJob.lock_token == lock_token,
            EvaluationAIJob.locked_until > fecha,
        )
        .values(**valores, updated_at=fecha)
        .returning(EvaluationAIJob.id)
    )
    return db.execute(sentencia).scalar_one_or_none() is not None


def renovar_bloqueo(db: Session, *, tarea_id: int, lock_token: str):
    """Renueva una reserva vigente durante un análisis prolongado."""
    fecha = now()
    return _actualizar_reserva(
        db, tarea_id, lock_token, fecha,
        {"locked_until": fecha + timedelta(seconds=VIGENCIA_BLOQUEO)},
    )


def finalizar_tarea(
    db: Session,
    *,
    tarea_id: int,
    lock_token: str,
    estado: str,
    motivo: str | None = None,
    segundos_espera: int = 0,
):
    """Finaliza o aplaza una tarea si la reserva sigue siendo válida."""
    if estado not in {"completado", "en_espera", "fallido", "omitido"}:
        raise ValueError("Estado final de tarea inválido.")
    if motivo is not None and motivo not in MOTIVOS:
        raise ValueError("Motivo de tarea inválido.")
    if type(segundos_espera) is not int or segundos_espera < 0:
        raise ValueError("Tiempo de espera inválido.")
    if estado == "en_espera" and segundos_espera == 0:
        raise ValueError("Una tarea aplazada requiere tiempo de espera.")
    if estado != "en_espera" and segundos_espera:
        raise ValueError("Solo se aplazan tareas en espera.")

    fecha = now()
    return _actualizar_reserva(
        db, tarea_id, lock_token, fecha,
        {
            "status": estado,
            "last_error": MOTIVOS.get(motivo) if motivo else None,
            "next_retry_at": fecha + timedelta(seconds=segundos_espera),
            "locked_until": None,
            "lock_token": None,
            "finished_at": None if estado == "en_espera" else fecha,
        },
    )
