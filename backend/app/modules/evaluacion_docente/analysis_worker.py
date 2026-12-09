"""Trabajador independiente para la cola de evaluación docente."""

import logging
import os
from threading import Event, Thread
from urllib.error import HTTPError

from fastapi import HTTPException
from sqlalchemy import func, select

from ...core.database import SessionLocal, engine
from ...core.models import now
from .analysis_provider_quota_service import registrar_pausa, segundos_de_pausa
from .analysis_queue_service import (
    MOTIVOS,
    finalizar_tarea,
    renovar_bloqueo,
    tomar_tarea,
)
from .analysis_storage_service import obtener_configuracion_analisis
from .models import EvaluationAIJob, Period
from .router import (
    _clave_analisis,
    _comentarios_para_analisis,
    _generar_analisis_reportes,
    _notificar_fin_cola_ia,
    results_for,
)

logger = logging.getLogger(__name__)
MAX_INTENTOS = 3
INTERVALO_RENOVACION = 60
INTERVALO_COLA = 5
# Bloqueo exclusivo de los trabajadores; no sustituye el bloqueo por análisis.
BLOQUEO_TRABAJADOR = 782146501832


def habilitado():
    return (
        os.getenv("AI_AUTO_ANALYSIS_ENABLED", "false").strip().lower() == "true"
        and os.getenv("AI_COMMENT_ENGINE", "legacy").strip().lower() == "structured"
    )


def _clave_tarea(tarea):
    return {
        campo: tarea[campo]
        for campo in (
            "period_id", "teacher_id", "provider", "model", "analysis_version", "input_hash"
        )
    }


def _renovar_reserva(tarea, detener):
    """Usa sesiones independientes; nunca comparte la sesión del análisis."""
    while not detener.wait(INTERVALO_RENOVACION):
        try:
            with SessionLocal.begin() as db:
                vigente = renovar_bloqueo(
                    db, tarea_id=tarea["id"], lock_token=tarea["lock_token"]
                )
            if not vigente:
                logger.warning("Reserva de tarea %s perdida.", tarea["id"])
                return
        except Exception:  # noqa: BLE001
            # No incluir información de evaluaciones ni credenciales en el registro.
            logger.warning("No se pudo renovar la reserva de tarea %s.", tarea["id"])
            return


def _ejecutar(tarea):
    """Revalida publicación, umbral de privacidad, datos y proveedor efectivo."""
    with SessionLocal() as db:
        periodo = db.get(Period, tarea["period_id"])
        if periodo is None or periodo.status != "publicado":
            return "omitido", "no_disponible", 0
        try:
            reporte = results_for(db, periodo, tarea["teacher_id"])
        except HTTPException as error:
            if error.status_code == 404:
                return "omitido", "no_disponible", 0
            raise
        if not reporte["available"] or not reporte.get("published"):
            return "omitido", "no_disponible", 0
        if not habilitado() or _clave_analisis(
            periodo.id, reporte, _comentarios_para_analisis(reporte)
        ) != _clave_tarea(tarea):
            return "omitido", "configuracion_cambiada", 0
        respuesta = _generar_analisis_reportes(
            periodo.id, [reporte], db, regenerar=False
        )
        resultado = respuesta["resultados"][0]
        if resultado.get("guardado") is not True:
            raise RuntimeError("No se obtuvo un análisis completo y guardado.")
    return "completado", None, 0


def _clasificar_error(error, intentos):
    """Conserva el aplazamiento de cuota y acota otros reintentos."""
    if isinstance(error, HTTPException):
        if error.status_code == 429:
            try:
                segundos = max(1, int((error.headers or {}).get("Retry-After", "60")))
            except (ValueError, TypeError):
                segundos = 60
            return "en_espera", "limite_groq", segundos
        if error.status_code == 409 and "Ya se está generando" in str(error.detail):
            if intentos < MAX_INTENTOS:
                return "en_espera", "error_temporal", 30
            return "fallido", "intentos_agotados", 0
        if error.status_code != 503:
            return "fallido", "error_permanente", 0
    causa = error
    while causa is not None:
        if isinstance(causa, HTTPError) and causa.code in {400, 401, 403, 404}:
            return "fallido", "error_permanente", 0
        causa = causa.__cause__
    if isinstance(error, (HTTPException, RuntimeError)):
        if intentos < MAX_INTENTOS:
            return "en_espera", "error_temporal", 30 * intentos
        return "fallido", "intentos_agotados", 0
    return "fallido", "error_permanente", 0


def _procesar_reserva(tarea):
    detener = Event()
    renovador = Thread(target=_renovar_reserva, args=(tarea, detener), daemon=True)
    renovador.start()
    try:
        try:
            estado, motivo, espera = _ejecutar(tarea)
        except Exception as error:  # noqa: BLE001
            estado, motivo, espera = _clasificar_error(error, tarea["attempts"])
            logger.warning("Tarea %s: %s (%s).", tarea["id"], estado, motivo)
    finally:
        detener.set()
        renovador.join()
    with SessionLocal.begin() as db:
        # Mantener el mismo orden de bloqueo que el reintento: periodo, tarea.
        periodo = None
        if estado == "completado":
            periodo = db.scalar(select(Period).where(
                Period.id == tarea["period_id"],
            ).with_for_update())
        if tarea["provider"] == "groq" and motivo == "limite_groq":
            registrar_pausa(db, provider="groq", segundos=espera)
        actualizado = finalizar_tarea(
            db,
            tarea_id=tarea["id"],
            lock_token=tarea["lock_token"],
            estado=estado,
            motivo=motivo,
            segundos_espera=espera,
        )
        if actualizado and estado == "completado":
            _notificar_fin_cola_ia(db, periodo, tarea)
    if not actualizado:
        logger.warning("No se finalizó la tarea %s: reserva vencida.", tarea["id"])
    return actualizado


def procesar_una_tarea():
    """Ejecuta como máximo una tarea. Devuelve False si no hay trabajo disponible."""
    if not habilitado():
        return False
    configuracion = obtener_configuracion_analisis()
    # La transacción de coordinación es independiente de las reservas y del análisis.
    # El bloqueo se libera incluso si el proceso termina inesperadamente.
    with engine.begin() as coordinacion:
        if not coordinacion.scalar(select(func.pg_try_advisory_xact_lock(BLOQUEO_TRABAJADOR))):
            return False
        with SessionLocal.begin() as db:
            if segundos_de_pausa(db, provider=configuracion["provider"]):
                return False
            # Conservar las pausas de tareas registradas antes de esta actualización.
            pausa = db.scalar(
                select(EvaluationAIJob.id).where(
                    EvaluationAIJob.provider == configuracion["provider"],
                    EvaluationAIJob.status == "en_espera",
                    EvaluationAIJob.last_error == MOTIVOS["limite_groq"],
                    EvaluationAIJob.next_retry_at > now(),
                ).limit(1)
            )
            if pausa is not None:
                return False
            tarea = tomar_tarea(db, **configuracion)
        if tarea is None:
            return False
        _procesar_reserva(tarea)
        return True


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not habilitado():
        logger.info("Trabajador deshabilitado. Requiere AI_AUTO_ANALYSIS_ENABLED y motor structured.")
        return
    if engine.dialect.name != "postgresql":
        raise RuntimeError("La cola de análisis requiere PostgreSQL.")
    logger.info("Trabajador de evaluación docente iniciado.")
    espera = Event()
    try:
        while habilitado():
            try:
                if not procesar_una_tarea():
                    espera.wait(INTERVALO_COLA)
            except Exception:  # noqa: BLE001
                logger.error("Fallo en el ciclo de la cola. Se volverá a consultar.")
                espera.wait(INTERVALO_COLA)
    except KeyboardInterrupt:
        logger.info("Trabajador detenido.")


if __name__ == "__main__":
    main()
