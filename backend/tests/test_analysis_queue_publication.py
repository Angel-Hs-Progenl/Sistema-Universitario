"""Pruebas de registro automático al publicar, sin acceso a la IA."""

import importlib
from unittest.mock import Mock

import pytest
from app.core.database import SessionLocal, engine
from app.modules.evaluacion_docente.models import EvaluationAIJob, Period
from sqlalchemy import select
from test_integration_modules import EVD, setup_evaluation


@pytest.fixture
def periodo_cerrado(clients, monkeypatch):
    if engine.dialect.name != "postgresql":
        pytest.skip("La cola requiere PostgreSQL.")
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "false")
    monkeypatch.setenv("AI_COMMENT_ENGINE", "structured")
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.setenv("AI_ALLOW_EXTERNAL_EVALUATIONS", "false")
    modulo = importlib.import_module("app.modules.evaluacion_docente.router")
    ia = Mock(side_effect=AssertionError("Publicar no debe ejecutar la IA."))
    monkeypatch.setattr(modulo, "analizar_comentarios", ia)
    monkeypatch.setattr(modulo, "redactar_informe", ia)
    periodo, docente, ids = setup_evaluation(clients)
    admin = clients["administrador"]
    for role, assignment in zip(("estudiante", "otro"), ids):
        response = clients[role].post(
            f"{EVD}/asignaciones/{assignment}/respuesta",
            json={
                "answers": {"q1": 3, "q2": 2, "q3": 3},
                "comment": "Explica claramente.",
            },
        )
        assert response.status_code == 201, response.text
    response = admin.post(
        f"{EVD}/periodos/{periodo}/estado",
        json={"status": "cerrado", "version": 3},
    )
    assert response.status_code == 200, response.text
    for item in admin.get(f"{EVD}/comentarios?period_id={periodo}").json():
        response = admin.post(
            f"{EVD}/comentarios/{item['id']}/revision",
            json={"public_comment": "Explica claramente."},
        )
        assert response.status_code == 200, response.text
    yield admin, periodo, docente
    ia.assert_not_called()


@pytest.mark.parametrize(
    ("habilitado", "motor", "minimo", "esperadas"),
    [
        ("true", "structured", 2, 1),
        ("false", "structured", 2, 0),
        ("true", "legacy", 2, 0),
        ("true", "structured", 3, 0),
    ],
)
def test_publicar_registra_tareas(
    periodo_cerrado, monkeypatch, habilitado, motor, minimo, esperadas,
):
    admin, periodo, docente = periodo_cerrado
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", habilitado)
    monkeypatch.setenv("AI_COMMENT_ENGINE", motor)
    # Solo en la base desechable: comprueba el umbral de privacidad.
    with SessionLocal.begin() as db:
        db.get(Period, periodo).minimum_responses = minimo
    response = admin.post(
        f"{EVD}/periodos/{periodo}/estado",
        json={"status": "publicado", "version": 4},
    )
    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        tareas = db.scalars(
            select(EvaluationAIJob).where(EvaluationAIJob.period_id == periodo)
        ).all()
        assert len(tareas) == esperadas
        if tareas:
            assert tareas[0].teacher_id == docente
            assert tareas[0].status == "pendiente"
            assert tareas[0].provider == "ollama"
            assert tareas[0].attempts == 0


def test_encolar_periodo_publicado_sin_duplicados(
    periodo_cerrado, clients, monkeypatch,
):
    admin, periodo, _ = periodo_cerrado
    url = f"{EVD}/analisis-ia/cola?period_id={periodo}"
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    assert admin.post(url).status_code == 409
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "false")
    response = admin.post(
        f"{EVD}/periodos/{periodo}/estado",
        json={"status": "publicado", "version": 4},
    )
    assert response.status_code == 200, response.text
    assert admin.post(url).status_code == 409
    monkeypatch.setenv("AI_AUTO_ANALYSIS_ENABLED", "true")
    assert clients["docente"].post(url).status_code == 403
    assert clients["estudiante"].post(url).status_code == 403
    response = admin.post(url)
    assert response.status_code == 200, response.text
    assert response.json()["tareas_nuevas"] == 1
    response = admin.post(url)
    assert response.status_code == 200, response.text
    assert response.json()["tareas_nuevas"] == 0
