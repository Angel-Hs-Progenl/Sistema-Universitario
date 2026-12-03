import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Text, ForeignKey, Integer, Boolean, DateTime, Index, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


def now():
    return datetime.now(timezone.utc)


def uid():
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    role: Mapped[str | None] = mapped_column(String(25), nullable=True)
    password: Mapped[str] = mapped_column(Text)
    profile: Mapped[str] = mapped_column(Text, default="{}")
    display_name: Mapped[str] = mapped_column(String(80), default="")
    login_phone: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    google_sub: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    access_status: Mapped[str] = mapped_column(String(20), default="approved")
    access_version: Mapped[int] = mapped_column(Integer, default=1)
    access_name: Mapped[str] = mapped_column(String(150), default="")
    access_affiliation: Mapped[str] = mapped_column(String(150), default="")
    access_identifier: Mapped[str] = mapped_column(String(40), default="")
    access_reason: Mapped[str] = mapped_column(Text, default="")
    requested_role: Mapped[str | None] = mapped_column(String(25), nullable=True)
    google_domain: Mapped[str] = mapped_column(String(254), default="")
    google_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        Index("unique_login_phone", "login_phone", unique=True),
        Index("unique_google_sub", "google_sub", unique=True),
        CheckConstraint("role IN ('estudiante','docente','escolares','administrador','tesoreria','vinculacion','evaluador','auditor')", name="valid_role"),
        CheckConstraint("access_status IN ('pending','approved','rejected')", name="valid_access_status"),
        CheckConstraint("(access_status = 'approved' AND role IS NOT NULL) OR (access_status <> 'approved' AND role IS NULL)", name="valid_access_role"),
    )


class Session(Base):
    __tablename__ = "sessions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    csrf: Mapped[str] = mapped_column(String(64))
    expires: Mapped[int] = mapped_column(Integer)
    auth_method: Mapped[str] = mapped_column(String(20), default="password")


class Reset(Base):
    __tablename__ = "password_resets"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires: Mapped[int] = mapped_column(Integer)


class OAuthAttempt(Base):
    __tablename__ = "oauth_attempts"
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    browser_hash: Mapped[str] = mapped_column(String(64))
    nonce: Mapped[str] = mapped_column(String(64))
    verifier: Mapped[str] = mapped_column(String(128))
    next_path: Mapped[str] = mapped_column(String(500))
    expires: Mapped[int] = mapped_column(Integer, index=True)


class AccountEvent(Base):
    __tablename__ = "account_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    application_id: Mapped[int | None] = mapped_column(
        ForeignKey("title_applications.id"), nullable=True
    )
    message: Mapped[str] = mapped_column(Text)
    target_path: Mapped[str] = mapped_column(String(240), default="")
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
