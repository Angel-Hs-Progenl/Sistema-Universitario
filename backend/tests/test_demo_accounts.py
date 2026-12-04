import json
import pytest
from sqlalchemy import select, func
from app.core.database import Base, SessionLocal
from app.core.demo import create_demo_accounts
from app.core.models import User
from app.core.security import verify_password


def test_only_fictional_accounts_are_created_without_business_records():
    with SessionLocal.begin() as db:
        create_demo_accounts(db)
        users = list(db.scalars(select(User)))
        assert len(users) == 9
        assert {u.role for u in users} == {
            "estudiante", "docente", "escolares", "tesoreria", "vinculacion",
            "evaluador", "auditor", "administrador",
        }
        assert all(u.email.endswith("@demo.uto.local") for u in users)
        assert all(u.access_status == "approved" and json.loads(u.profile) == {} for u in users)
        assert all(u.google_sub is None for u in users)
        assert len({u.password for u in users}) == 1
        assert verify_password("Demo-UTO-2026!", users[0].password)
        assert [u.login_phone for u in users if u.login_phone] == ["+12025550100"]
        for table in Base.metadata.sorted_tables:
            if table.name != "users":
                assert db.scalar(select(func.count()).select_from(table)) == 0, table.name


def test_existing_accounts_are_preserved_and_prevent_seeding():
    with SessionLocal.begin() as db:
        db.add(User(email="existente@test.local", name="Cuenta de prueba",
                    role="docente", password="sin-acceso-en-prueba"))
        db.flush()
        with pytest.raises(RuntimeError, match="ya tiene usuarios"):
            create_demo_accounts(db)
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(User)).email == "existente@test.local"


@pytest.mark.parametrize("environment", ["production", "staging", ""])
def test_demo_accounts_are_rejected_outside_development_or_tests(monkeypatch, environment):
    monkeypatch.setenv("APP_ENV", environment)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="solo se permiten"):
            create_demo_accounts(db)
        assert db.scalar(select(func.count()).select_from(User)) == 0
