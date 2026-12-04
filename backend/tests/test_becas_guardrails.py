"""Regresiones de acceso, cupo y documentos del módulo de Becas."""

from datetime import timedelta

from sqlalchemy import select

from app.core.database import DATA_DIR, SessionLocal
from app.core.models import now
from app.modules.becas.models import (
    ScholarshipAuditLog,
    ScholarshipDocument,
)


BASE = "/api/v1/becas"


def create_call(client, *, slots=2, min_gpa=8.5, period="septiembre - diciembre 2026"):
    response = client.post(f"{BASE}/convocatorias", json={
        "title": "Convocatoria ficticia de prueba",
        "modalidad": "alimenticia",
        "description": "Convocatoria aislada para validar las reglas del portal.",
        "min_gpa": min_gpa,
        "amount": 1000,
        "slots": slots,
        "periodo_actual": period,
        "start_date": (now() - timedelta(days=1)).isoformat(),
        "end_date": (now() + timedelta(days=10)).isoformat(),
    })
    assert response.status_code == 200, response.text
    return response.json()["id"]


def create_application(client, call_id, *, gpa=9.0):
    response = client.post(f"{BASE}/solicitudes", json={
        "call_id": call_id,
        "gpa": gpa,
        "academic_term": "3°",
        "major": "Desarrollo de Software Multiplataforma",
    })
    assert response.status_code == 200, response.text
    return response.json()["id"]


def validate_required_document(student, reviewer, app_id):
    uploaded = student.post(
        f"{BASE}/solicitudes/{app_id}/documentos",
        data={"kind": "valoracion_medica"},
        files={"file": ("constancia.pdf", b"%PDF-1.4\nEjemplo ficticio", "application/pdf")},
    )
    assert uploaded.status_code == 200, uploaded.text
    detail = reviewer.get(f"{BASE}/solicitudes/{app_id}").json()
    doc = next(item for item in detail["documents"] if item["kind"] == "valoracion_medica")
    reviewed = reviewer.post(
        f"{BASE}/solicitudes/{app_id}/documentos/{doc['id']}/revision",
        json={"status": "validado", "version": detail["version"]},
    )
    assert reviewed.status_code == 200, reviewed.text
    return reviewed.json()["version"]


def test_becas_routes_reject_unrelated_roles(clients):
    admin = clients["administrador"]
    student = clients["estudiante"]
    call_id = create_call(admin)
    app_id = create_application(student, call_id)
    assert clients["docente"].get(f"{BASE}/convocatorias").status_code == 403
    assert clients["vinculacion"].get(f"{BASE}/convocatorias/{call_id}").status_code == 403
    assert clients["docente"].get(f"{BASE}/renovaciones").status_code == 403
    assert clients["tesoreria"].get(f"{BASE}/renovaciones").status_code == 403
    assert clients["auditor"].get(f"{BASE}/renovaciones").status_code == 403
    assert admin.get(f"{BASE}/renovaciones").status_code == 200
    assert student.get(f"{BASE}/renovaciones").status_code == 200
    assert admin.post(f"{BASE}/solicitudes", json={
        "call_id": call_id, "gpa": 9.0, "academic_term": "3°", "major": "Desarrollo de Software Multiplataforma",
    }).status_code == 403
    assert admin.post(f"{BASE}/socioeconomico", json={
        "monthly_income": 0, "monthly_expenses": 0, "dependents_count": 1,
    }).status_code == 403
    assert admin.post(f"{BASE}/renovaciones", json={
        "original_application_id": app_id, "current_gpa": 9.0, "academic_term": "4°",
    }).status_code == 403
    assert admin.put(f"{BASE}/convocatorias/{call_id}", json={"is_active": False}).status_code == 200
    assert all(item["id"] != call_id for item in student.get(f"{BASE}/convocatorias").json())
    assert student.get(f"{BASE}/convocatorias/{call_id}").status_code == 404
    assert admin.get(f"{BASE}/convocatorias/{call_id}").status_code == 200


def test_dictamen_requires_version_status_gpa_and_capacity(clients):
    admin = clients["administrador"]
    reviewer = clients["evaluador"]
    call_id = create_call(admin, slots=1)
    first = create_application(clients["estudiante"], call_id)
    second = create_application(clients["otro"], call_id)
    initial = reviewer.get(f"{BASE}/solicitudes/{first}").json()
    assert reviewer.post(f"{BASE}/solicitudes/{first}/dictamen", json={
        "decision": "aprobada", "committee_notes": "No debe omitir evidencia médica.",
        "version": initial["version"], "verified_kardex": True,
    }).status_code == 409
    version_first = validate_required_document(clients["estudiante"], reviewer, first)
    version_second = validate_required_document(clients["otro"], reviewer, second)
    decision = {"decision": "aprobada", "committee_notes": "Cumple los requisitos de prueba."}
    assert reviewer.post(f"{BASE}/solicitudes/{first}/dictamen", json=decision).status_code == 422
    assert reviewer.post(f"{BASE}/solicitudes/{first}/dictamen", json={
        **decision, "version": version_first - 1,
    }).status_code == 409
    approved = reviewer.post(f"{BASE}/solicitudes/{first}/dictamen", json={
        **decision, "version": version_first,
    })
    assert approved.status_code == 200, approved.text
    assert reviewer.post(f"{BASE}/solicitudes/{first}/dictamen", json={
        "decision": "rechazada", "committee_notes": "Cambio indebido de prueba.",
        "version": approved.json()["version"],
    }).status_code == 409
    assert reviewer.post(f"{BASE}/solicitudes/{second}/dictamen", json={
        **decision, "version": version_second,
    }).status_code == 409
    assert admin.put(f"{BASE}/convocatorias/{call_id}", json={"slots": 0}).status_code == 422
    assert admin.put(f"{BASE}/convocatorias/{call_id}", json={"slots": 1}).status_code == 200

    high_call = create_call(admin, min_gpa=8.5, period="enero - abril 2027")
    low_app = create_application(clients["estudiante"], high_call, gpa=8.5)
    assert admin.put(f"{BASE}/convocatorias/{high_call}", json={"min_gpa": 9.5}).status_code == 200
    assert clients["otro"].post(f"{BASE}/solicitudes", json={
        "call_id": high_call, "gpa": 8.5, "academic_term": "3°",
        "major": "Desarrollo de Software Multiplataforma",
    }).status_code == 400
    low_version = validate_required_document(clients["estudiante"], reviewer, low_app)
    assert reviewer.post(f"{BASE}/solicitudes/{low_app}/dictamen", json={
        **decision, "version": low_version,
    }).status_code == 409


def test_validated_or_resolved_documents_cannot_be_replaced(clients):
    admin = clients["administrador"]
    student = clients["estudiante"]
    reviewer = clients["evaluador"]
    app_id = create_application(student, create_call(admin))
    url = f"{BASE}/solicitudes/{app_id}/documentos"
    upload = lambda content: student.post(url, data={"kind": "valoracion_medica"}, files={
        "file": ("constancia.pdf", content, "application/pdf"),
    })
    assert upload(b"%PDF-1.4\nPrimera prueba").status_code == 200
    with SessionLocal() as db:
        old_name = db.scalar(select(ScholarshipDocument).where(ScholarshipDocument.application_id == app_id)).stored_name
    assert upload(b"%PDF-1.4\nCambio sin permiso").status_code == 403
    detail = reviewer.get(f"{BASE}/solicitudes/{app_id}").json()
    assert reviewer.post(f"{BASE}/solicitudes/{app_id}/documentos/{detail['documents'][0]['id']}/revision", json={
        "status": "rechazado", "note": "Corregir archivo ficticio.",
        "allow_doc_edit": True, "version": detail["version"],
    }).status_code == 200
    assert upload(b"%PDF-1.4\nSegunda prueba").status_code == 200
    assert not (DATA_DIR / "uploads" / old_name).exists()
    with SessionLocal() as db:
        assert db.scalar(select(ScholarshipAuditLog).where(
            ScholarshipAuditLog.target_id == str(app_id),
            ScholarshipAuditLog.action == "Documento recibido",
        )) is not None
    version = validate_required_document_after_replacement(reviewer, app_id)
    assert upload(b"%PDF-1.4\nTercera prueba").status_code == 409
    approved = reviewer.post(f"{BASE}/solicitudes/{app_id}/dictamen", json={
        "decision": "aprobada", "committee_notes": "Documentos cotejados en prueba.", "version": version,
    })
    assert approved.status_code == 200, approved.text
    assert upload(b"%PDF-1.4\nCuarta prueba").status_code == 409


def test_document_size_matches_published_limits(clients):
    student = clients["estudiante"]
    app_id = create_application(student, create_call(clients["administrador"]))
    url = f"{BASE}/solicitudes/{app_id}/documentos"
    medium_pdf = b"%PDF-1.4\n" + b"x" * (7 * 1024 * 1024)
    accepted = student.post(url, data={"kind": "kardex"}, files={
        "file": ("kardex.pdf", medium_pdf, "application/pdf"),
    })
    assert accepted.status_code == 200, accepted.text
    too_large = b"%PDF-1.4\n" + b"x" * (10 * 1024 * 1024)
    # Otro tipo válido, aún no cargado: el límite se comprueba sin el bloqueo
    # independiente que impide reemplazar documentos sin autorización.
    rejected = student.post(url, data={"kind": "constancia_discapacidad"}, files={
        "file": ("kardex.pdf", too_large, "application/pdf"),
    })
    assert rejected.status_code == 413


def validate_required_document_after_replacement(reviewer, app_id):
    detail = reviewer.get(f"{BASE}/solicitudes/{app_id}").json()
    doc = next(item for item in detail["documents"] if item["kind"] == "valoracion_medica")
    reviewed = reviewer.post(
        f"{BASE}/solicitudes/{app_id}/documentos/{doc['id']}/revision",
        json={"status": "validado", "version": detail["version"]},
    )
    assert reviewed.status_code == 200, reviewed.text
    return reviewed.json()["version"]


def test_renewal_checks_average_and_cannot_be_resolved_twice(clients):
    student = clients["estudiante"]
    reviewer = clients["evaluador"]
    app_id = create_application(student, create_call(clients["administrador"], min_gpa=9.0))
    version = validate_required_document(student, reviewer, app_id)
    approved = reviewer.post(f"{BASE}/solicitudes/{app_id}/dictamen", json={
        "decision": "aprobada", "committee_notes": "Expediente validado en prueba.", "version": version,
    })
    assert approved.status_code == 200, approved.text
    renewal_url = f"{BASE}/renovaciones"
    payload = {"original_application_id": app_id, "current_gpa": 8.0, "academic_term": "4°"}
    assert student.post(renewal_url, json=payload).status_code == 409
    payload["current_gpa"] = 9.2
    assert student.post(renewal_url, json=payload).status_code == 200
    assert student.post(renewal_url, json=payload).status_code == 409
    renewal_id = student.get(renewal_url).json()[0]["id"]
    decision_url = f"{renewal_url}/{renewal_id}/resolver"
    decision = {"decision": "aprobada_renovacion", "resolution_notes": "Promedio cotejado en prueba."}
    assert reviewer.post(decision_url, json=decision).status_code == 200
    assert reviewer.post(decision_url, json=decision).status_code == 409


def test_editing_socioeconomic_data_invalidates_previous_review(clients):
    student = clients["estudiante"]
    reviewer = clients["evaluador"]
    payload = {"monthly_income": 3000, "monthly_expenses": 2500, "dependents_count": 2}
    assert student.post(f"{BASE}/socioeconomico", json=payload).status_code == 200
    app_id = create_application(student, create_call(clients["administrador"]))
    previous = student.get(f"{BASE}/solicitudes/{app_id}").json()
    # El identificador se obtiene de la sesión del estudiante, sin datos personales reales.
    user_id = student.get("/api/v1/auth/me").json()["user"]["id"]
    reviewed = reviewer.post(f"{BASE}/socioeconomico/validar", json={
        "user_id": user_id,
        "validation_status": "validado",
        "validation_notes": "Comprobantes ficticios revisados.",
        "verified_score": 80,
        "updated_at": student.get(f"{BASE}/socioeconomico").json()["updated_at"],
    })
    assert reviewed.status_code == 200, reviewed.text
    old_updated_at = student.get(f"{BASE}/socioeconomico").json()["updated_at"]
    payload["monthly_income"] = 4000
    assert student.post(f"{BASE}/socioeconomico", json=payload).status_code == 200
    stale_review = reviewer.post(f"{BASE}/socioeconomico/validar", json={
        "user_id": user_id,
        "validation_status": "validado",
        "updated_at": old_updated_at,
    })
    assert stale_review.status_code == 409
    current = reviewer.get(f"{BASE}/socioeconomico?user_id={user_id}").json()
    assert current["validation_status"] == "pendiente"
    assert current["verified_score"] is None
    application = student.get(f"{BASE}/solicitudes/{app_id}").json()
    assert application["version"] == previous["version"] + 1
    assert application["socioeconomic_score"] == current["vulnerability_score"]
