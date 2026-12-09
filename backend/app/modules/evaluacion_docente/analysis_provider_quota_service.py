"""Estado compartido de la pausa de un proveedor de IA en PostgreSQL."""

from datetime import timedelta
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import EvaluationAIProviderState


def segundos_de_pausa(db: Session, *, provider: str) -> int:
    """Devuelve los segundos restantes según el reloj de PostgreSQL."""
    estado = EvaluationAIProviderState
    fila = db.execute(
        select(estado.retry_at, func.clock_timestamp()).where(estado.provider == provider)
    ).one_or_none()
    if fila is None:
        return 0
    vencimiento, fecha = fila
    return max(0, ceil((vencimiento - fecha).total_seconds()))


def registrar_pausa(db: Session, *, provider: str, segundos: int) -> None:
    """Registra o extiende la pausa; nunca acorta una pausa existente."""
    if type(segundos) is not int or segundos <= 0:
        raise ValueError("El tiempo de pausa debe ser un entero positivo.")
    estado = EvaluationAIProviderState
    # now() queda fijo al inicio de la transacción; usar el reloj real.
    fecha = db.scalar(select(func.clock_timestamp()))
    sentencia = insert(estado).values(
        provider=provider,
        retry_at=fecha + timedelta(seconds=segundos),
        updated_at=fecha,
    )
    db.execute(
        sentencia.on_conflict_do_update(
            index_elements=[estado.provider],
            set_={
                "retry_at": func.greatest(estado.retry_at, sentencia.excluded.retry_at),
                "updated_at": func.clock_timestamp(),
            },
        )
    )
