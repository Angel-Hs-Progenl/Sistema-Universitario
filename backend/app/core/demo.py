"""Cuentas exclusivamente ficticias; sin expedientes ni decisiones académicas."""
import os
from sqlalchemy import select, func
from .models import User
from .security import hash_password

DEMO_ACCOUNTS = (
    ("estudiante", "Estudiante de demostración", "estudiante"),
    ("egresado2", "Otro estudiante de demostración", "estudiante"),
    ("docente", "Docente de demostración", "docente"),
    ("escolares", "Escolares de demostración", "escolares"),
    ("tesoreria", "Tesorería de demostración", "tesoreria"),
    ("vinculacion", "Vinculación de demostración", "vinculacion"),
    ("evaluador", "Comité de Becas de demostración", "evaluador"),
    ("auditor", "Auditoría de demostración", "auditor"),
    ("administrador", "Administración de demostración", "administrador"),
)


def create_demo_accounts(db):
    if os.getenv("APP_ENV") not in ("development", "test"):
        raise RuntimeError("Las cuentas ficticias solo se permiten en desarrollo o pruebas.")
    if db.scalar(select(func.count()).select_from(User)):
        raise RuntimeError("La base ya tiene usuarios. Utiliza una base nueva; no se reemplazaron cuentas.")
    password = hash_password("Demo-UTO-2026!")
    for account, name, role in DEMO_ACCOUNTS:
        db.add(User(
            email=f"{account}@demo.uto.local", name=name, role=role,
            password=password, profile="{}", access_status="approved",
            login_phone="+12025550100" if account == "estudiante" else None,
        ))
    db.flush()
