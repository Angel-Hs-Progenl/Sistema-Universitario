"""Unificar acceso, Becas y Evaluación docente sin modificar sus datos."""

revision = "0014_merge_modules"
down_revision = (
    "0013_google_access_review",
    "5ba1ee821547",
    "e50dac3e6d4a",
)
branch_labels = None
depends_on = None


def upgrade():
    # Alembic aplica las ramas pendientes antes de alcanzar esta unión.
    pass


def downgrade():
    pass
