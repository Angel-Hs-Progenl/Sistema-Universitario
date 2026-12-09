"""Distinguir almacenamiento, aceptación SMTP y fallos, sin correos reales."""
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.models import Notification
from app.modules.becas import email_service
from app.modules.becas.models import ScholarshipApplication, ScholarshipPaymentOrder, ScholarshipAuditLog
from app.core.models import now
from test_becas_guardrails import create_call, create_application


@pytest.fixture
def order(clients):
    call_id = create_call(clients["administrador"])
    app_id = create_application(clients["estudiante"], call_id)
    with SessionLocal() as db:
        application = db.get(ScholarshipApplication, app_id)
        application.status = "aprobada"
        row = ScholarshipPaymentOrder(
            application_id=app_id,
            folio_orden="ORD-FICTICIA-CORREO", period="Periodo de prueba",
            amount=100, scheduled_date=now(), status="programada",
        )
        db.add(row)
        db.commit()
        return row.id


def upload(clients, order):
    return clients["tesoreria"].post(f"/api/v1/becas/ordenes-cobro/{order}/archivo",
        files={"file": ("orden-ficticia.pdf", b"%PDF-1.4\nSolo prueba", "application/pdf")})


def actions(order):
    with SessionLocal() as db:
        return list(db.scalars(select(ScholarshipAuditLog.action).where(
            ScholarshipAuditLog.target_type == "ScholarshipPaymentOrder",
            ScholarshipAuditLog.target_id == str(order))))


def test_no_smtp_upload_is_local_copy_never_claims_email_sent(clients, order):
    response = upload(clients, order)
    assert response.status_code == 200, response.text
    assert response.json()["email_status"] == "local_pending"
    assert "no se enviará correo" in response.json()["message"]
    assert "Correo guardado solo en buzón local" in actions(order)
    assert not any("enviado" in action for action in actions(order))
    assert clients["estudiante"].get(f"/api/v1/becas/ordenes-cobro/{order}/archivo").status_code == 200
    with SessionLocal() as db:
        assert all("envió" not in text for text in db.scalars(select(Notification.message)))


def test_smtp_failure_preserves_pdf_and_records_retry_needed(monkeypatch, clients, order):
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    def fail(*args, **kwargs):
        raise OSError("Detalle del proveedor que no debe persistirse")
    monkeypatch.setattr(email_service, "send_becas_email", fail)
    response = upload(clients, order)
    assert response.status_code == 200, response.text
    assert response.json()["email_status"] == "queued"
    assert "aún no se confirma" in response.json()["message"]
    assert any("Falló el intento" in action for action in actions(order))
    with SessionLocal() as db:
        assert not any("Detalle del proveedor" in note for note in db.scalars(select(ScholarshipAuditLog.details)))
    assert clients["estudiante"].get(f"/api/v1/becas/ordenes-cobro/{order}/archivo").status_code == 200


@pytest.mark.parametrize("refused,expected", [({}, "smtp_accepted"), ({"copia@example.invalid": (550, b"No")}, "smtp_partial")])
def test_smtp_acceptance_is_not_delivery(monkeypatch, tmp_path, refused, expected):
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("SMTP_FROM", "portal@example.invalid")
    monkeypatch.setenv("SMTP_STARTTLS", "false")
    monkeypatch.setenv("SMTP_USER", "")
    sent = []
    class FakeSMTP:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def send_message(self, message):
            sent.append(message)
            return refused
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    pdf = tmp_path / "orden.pdf"
    pdf.write_bytes(b"%PDF-1.4\nFicticio")
    result = email_service.send_becas_email("estudiante@example.invalid", "Prueba", "Contenido ficticio",
        cc_emails=["copia@example.invalid"], attachment_path=pdf, attachment_name="orden.pdf")
    assert result == expected
    assert sent[0]["Cc"] == "copia@example.invalid"
    assert next(sent[0].iter_attachments()).get_payload(decode=True) == pdf.read_bytes()


def test_missing_attachment_does_not_send_incomplete_message(tmp_path):
    with pytest.raises(FileNotFoundError):
        email_service.send_becas_email("estudiante@example.invalid", "Prueba", "Ficticio",
            attachment_path=tmp_path / "ausente.pdf")


def test_unconfigured_production_does_not_queue_fake_email(monkeypatch, clients, order):
    monkeypatch.setattr(email_service, "PRODUCTION", True)
    response = upload(clients, order)
    assert response.status_code == 200, response.text
    assert response.json()["email_status"] == "unavailable"
    assert "no se programó" in response.json()["message"]
    assert "Correo no programado" in actions(order)


def test_order_pdf_limit_and_permissions(clients, order):
    path = f"/api/v1/becas/ordenes-cobro/{order}/archivo"
    assert clients["administrador"].post(path, files={"file": ("p.pdf", b"%PDF-1.4", "application/pdf")}).status_code == 403
    assert clients["tesoreria"].post(path, files={"file": ("p.pdf", b"%PDF-1.4" + b"x" * (10 * 1024 * 1024), "application/pdf")}).status_code == 413
    with SessionLocal() as db:
        assert not db.get(ScholarshipPaymentOrder, order).order_stored_name
