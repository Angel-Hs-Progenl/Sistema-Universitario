"""Solicitudes de acceso y asignación de roles de la identidad compartida."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DBSession

from .database import get_db
from .models import AccountEvent, Session, User, now
from .security import ROLES, current_user, require_role

router = APIRouter(prefix="/api/v1", tags=["Acceso y roles"])


class AccessRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str = Field(min_length=3, max_length=150)
    requested_role: str = Field(min_length=3, max_length=25)
    affiliation: str = Field(min_length=3, max_length=150)
    identifier: str = Field(min_length=3, max_length=40)
    reason: str = Field(default="", max_length=500)
    version: int = Field(ge=1)


class DecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: str = Field(pattern=r"^(approved|rejected)$")
    role: str | None = None
    note: str = Field(min_length=5, max_length=500)
    version: int = Field(ge=1)


class RolePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: str
    note: str = Field(min_length=5, max_length=500)
    version: int = Field(ge=1)


def access_data(user):
    return {
        "id": user.id,
        "email": user.email,
        "google_name": user.name,
        "google_domain": user.google_domain,
        "google_linked": bool(user.google_sub),
        "google_verified_at": user.google_verified_at,
        "status": user.access_status,
        "role": user.role,
        "requested_role": user.requested_role,
        "full_name": user.access_name,
        "affiliation": user.access_affiliation,
        "identifier": user.access_identifier,
        "reason": user.access_reason,
        "review_note": user.review_note,
        "reviewed_at": user.reviewed_at,
        "created_at": user.created_at,
        "version": user.access_version,
    }


@router.get("/auth/access-request")
def own_request(user=Depends(current_user)):
    return access_data(user)


@router.put("/auth/access-request")
def submit_request(
    body: AccessRequestPayload,
    request: Request,
    user=Depends(current_user),
    db: DBSession = Depends(get_db),
):
    if user.access_status == "approved" or not user.google_sub or request.state.session.auth_method != "google":
        raise HTTPException(403, "La solicitud requiere acceso con Google pendiente de aprobación.")
    if body.requested_role not in ROLES:
        raise HTTPException(422, "Selecciona un rol válido.")
    target = db.scalar(select(User).where(User.id == user.id).with_for_update())
    if target.access_version != body.version:
        raise HTTPException(409, "La solicitud cambió. Actualiza la página.")
    target.access_name = body.full_name
    target.requested_role = body.requested_role
    target.access_affiliation = body.affiliation
    target.access_identifier = body.identifier
    target.access_reason = body.reason
    target.access_status = "pending"
    target.review_note = ""
    target.reviewed_at = None
    target.access_version += 1
    db.add(AccountEvent(user_id=target.id, actor_id=target.id, action="Solicitud de acceso enviada"))
    db.commit()
    return access_data(target)


@router.get("/admin/users")
def users(
    status: str = "pending",
    offset: int = 0,
    user=Depends(current_user),
    db: DBSession = Depends(get_db),
):
    require_role(user, "administrador")
    if status not in {"pending", "approved", "rejected"} or not 0 <= offset <= 100000:
        raise HTTPException(422, "Filtro no válido.")
    condition = User.access_status == status
    total = db.scalar(select(func.count()).select_from(User).where(condition))
    records = db.scalars(
        select(User).where(condition).order_by(User.created_at.desc(), User.id).offset(offset).limit(100)
    ).all()
    return {"items": [access_data(record) for record in records], "total": total, "offset": offset}


@router.get("/admin/users/{user_id}")
def user_detail(user_id: str, user=Depends(current_user), db: DBSession = Depends(get_db)):
    require_role(user, "administrador")
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "Cuenta no encontrada.")
    profile = json.loads(target.profile or "{}")
    academic = {key: profile.get(key) for key in ("matricula", "carrera") if profile.get(key)} if isinstance(profile, dict) else {}
    events = db.scalars(
        select(AccountEvent).where(AccountEvent.user_id == target.id).order_by(AccountEvent.id.desc()).limit(20)
    ).all()
    return {
        **access_data(target),
        "academic": academic,
        "events": [{"action": event.action, "created_at": event.created_at} for event in events],
    }


@router.post("/admin/users/{user_id}/decision")
def decide(
    user_id: str,
    body: DecisionPayload,
    user=Depends(current_user),
    db: DBSession = Depends(get_db),
):
    require_role(user, "administrador")
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not target:
        raise HTTPException(404, "Cuenta no encontrada.")
    if target.access_status != "pending" or not target.google_sub or not target.access_name:
        raise HTTPException(409, "La solicitud no está lista para dictamen.")
    if target.access_version != body.version:
        raise HTTPException(409, "La solicitud cambió. Actualiza la página.")
    if body.decision == "approved":
        if body.role not in ROLES:
            raise HTTPException(422, "Asigna un rol válido antes de aprobar.")
        target.role = body.role
    elif body.role:
        raise HTTPException(422, "El rechazo no asigna un rol.")
    target.access_status = body.decision
    target.review_note = body.note
    target.reviewed_at = now()
    target.access_version += 1
    db.execute(delete(Session).where(Session.user_id == target.id))
    action = f"Acceso aprobado: {target.role}" if body.decision == "approved" else "Acceso rechazado"
    db.add(AccountEvent(user_id=target.id, actor_id=user.id, action=action))
    db.commit()
    return access_data(target)


@router.post("/admin/users/{user_id}/role")
def change_role(
    user_id: str,
    body: RolePayload,
    user=Depends(current_user),
    db: DBSession = Depends(get_db),
):
    require_role(user, "administrador")
    if user_id == user.id:
        raise HTTPException(403, "No puedes cambiar tu propio rol.")
    if body.role not in ROLES:
        raise HTTPException(422, "Selecciona un rol válido.")
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not target:
        raise HTTPException(404, "Cuenta no encontrada.")
    if target.access_status != "approved":
        raise HTTPException(409, "Primero aprueba la solicitud de acceso.")
    if target.access_version != body.version:
        raise HTTPException(409, "La cuenta cambió. Actualiza la página.")
    if target.role == body.role:
        raise HTTPException(409, "La cuenta ya tiene ese rol.")
    previous_role = target.role
    target.role = body.role
    target.review_note = body.note
    target.reviewed_at = now()
    target.access_version += 1
    db.execute(delete(Session).where(Session.user_id == target.id))
    db.add(AccountEvent(user_id=target.id, actor_id=user.id, action=f"Rol: {previous_role} → {body.role}"))
    db.commit()
    return access_data(target)
