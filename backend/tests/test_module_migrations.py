
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import pytest

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

from app.core.database import SessionLocal
from app.core.models import User

from app.modules.becas.models import (
    ScholarshipPaymentOrder,
    ScholarshipApplication,
    ScholarshipDocument,
)

from app.modules.becas.domain import DOCUMENTOS

from app.modules.evaluacion_docente.models import (
    Assignment,
    Submission,
)


@pytest.mark.parametrize("starting_revision", [
    None, "0013_google_access_review", "5ba1ee821547", "e50dac3e6d4a",
])
def test_migrations_register_all_modules_without_importing_main(tmp_path, starting_revision):
    """Un proceso de Alembic nuevo no depende de que Uvicorn importe los modelos."""

    root = Path(__file__).resolve().parents[2]
    test_url = os.getenv("TEST_DATABASE_URL")

    if test_url:
        url = make_url(test_url)

        assert url.database and url.database.endswith("_test"), (
            "Se requiere una base desechable de pruebas."
        )

        assert url.get_backend_name() == "postgresql", (
            "Esta ruta requiere PostgreSQL."
        )

        # Base independiente para verificar las migraciones desde cero.
        temporary_name = f"uto_migrations_{uuid4().hex}_test"

        maintenance = create_engine(
            url.set(database="postgres"),
            isolation_level="AUTOCOMMIT",
        )

        created = False

        try:
            with maintenance.connect() as conn:
                conn.execute(
                    text(f'CREATE DATABASE "{temporary_name}"')
                )

            created = True

            temporary_url = url.set(
                database=temporary_name
            ).render_as_string(hide_password=False)

            run_migration_check(
                root,
                tmp_path,
                temporary_url,
                starting_revision,
            )

        finally:
            try:
                # Eliminar exclusivamente la base creada por esta prueba.
                if created:
                    with maintenance.connect() as conn:
                        conn.execute(
                            text(f'DROP DATABASE "{temporary_name}"')
                        )
            finally:
                maintenance.dispose()

    else:
        raise RuntimeError("La integración de migraciones requiere TEST_DATABASE_URL PostgreSQL desechable.")


def run_migration_check(root, tmp_path, database_url, starting_revision=None):
    """Ejecuta las migraciones en un proceso independiente."""

    env = dict(
        os.environ,
        DATABASE_URL=database_url,
        DATA_DIR=str(tmp_path / "files"),
        APP_ENV="test",
        GOOGLE_CLIENT_ID="",
        GOOGLE_CLIENT_SECRET="",
        SMTP_HOST="",
        SMTP_PASSWORD="",
        MIGRATION_START=starting_revision or "",
    )

    env.pop("TEST_DATABASE_URL", None)

    source = """
import os
from datetime import datetime, timezone
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
c = Config('backend/alembic.ini')
engine = create_engine(os.environ['DATABASE_URL'], hide_parameters=True)
start = os.environ['MIGRATION_START']
if start:
    command.upgrade(c, start)
    with engine.begin() as conn:
        conn.execute(text('''INSERT INTO users
            (id, email, name, role, password, profile, display_name, created_at)
            VALUES (:id, :email, :name, :role, :password, :profile, :display, :created)'''),
            dict(id='migration-fixture', email='migration@example.invalid',
                 name='Cuenta ficticia de migración', role='estudiante',
                 password='!no-login', profile='{}', display='',
                 created=datetime.now(timezone.utc)))
        if start == '0013_google_access_review':
            # The group label existed before the academic-group link. It must
            # survive every pending migration without mapping it by guesswork.
            conn.execute(text('''INSERT INTO evaluation_questionnaires
                (id, title, version, definition, created_at)
                VALUES (9001, 'Cuestionario ficticio', 1, '{}', :created)'''),
                dict(created=datetime.now(timezone.utc)))
            conn.execute(text('''INSERT INTO evaluation_periods
                (id, title, questionnaire_id, start_date, end_date,
                 status, minimum_responses, version, created_at)
                VALUES (9001, 'Periodo ficticio', 9001, :created, :created,
                        'borrador', 2, 1, :created)'''),
                dict(created=datetime.now(timezone.utc)))
            conn.execute(text('''INSERT INTO evaluation_assignments
                (id, period_id, student_id, teacher_id, subject, group_name)
                VALUES (9001, 9001, 'migration-fixture', 'migration-fixture',
                        'Materia ficticia', 'Grupo ficticio A')'''))
command.upgrade(c, 'head')
command.check(c)
if start:
    with engine.connect() as conn:
        row = conn.execute(text("SELECT email, role, access_status FROM users WHERE id='migration-fixture'")).one()
        assert tuple(row) == ('migration@example.invalid', 'estudiante', 'approved')
        if start == '0013_google_access_review':
            group = conn.execute(text('''SELECT group_name, group_id
                FROM evaluation_assignments WHERE id=9001''')).one()
            assert tuple(group) == ('Grupo ficticio A', None)
engine.dispose()
"""

    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, (
        result.stdout + result.stderr
    )


def test_development_seed_is_idempotent_and_has_no_fake_bank_reference():

    import manage

    manage.seed()

    with SessionLocal() as db:
        first = [
            db.scalar(select(func.count()).select_from(table))
            for table in (User, Assignment, Submission)
        ]

        assert db.scalar(
            select(User).where(User.role == "docente")
        )

    manage.seed()

    with SessionLocal() as db:
        assert first == [
            db.scalar(select(func.count()).select_from(table))
            for table in (User, Assignment, Submission)
        ]

        assert all(
            not order.reference
            for order in db.scalars(
                select(ScholarshipPaymentOrder)
            )
        )

        approved = db.scalar(
            select(ScholarshipApplication).where(
                ScholarshipApplication.status == "aprobada"
            )
        )

        validated = set(
            db.scalars(
                select(ScholarshipDocument.kind).where(
                    ScholarshipDocument.application_id == approved.id,
                    ScholarshipDocument.status == "validado",
                )
            )
        )

        assert {
            d["id"]
            for d in DOCUMENTOS
            if d["required"]
        } <= validated
