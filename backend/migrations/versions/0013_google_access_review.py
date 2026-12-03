"""Solicitudes de acceso verificadas por Google y revisión de roles."""

from alembic import op
import sqlalchemy as sa

revision = "0013_google_access_review"
down_revision = "e19736e50c1b"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.alter_column("role", existing_type=sa.String(25), nullable=True)
        batch.add_column(sa.Column("access_status", sa.String(20), nullable=False, server_default="approved"))
        batch.add_column(sa.Column("access_version", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("access_name", sa.String(150), nullable=False, server_default=""))
        batch.add_column(sa.Column("access_affiliation", sa.String(150), nullable=False, server_default=""))
        batch.add_column(sa.Column("access_identifier", sa.String(40), nullable=False, server_default=""))
        batch.add_column(sa.Column("access_reason", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("requested_role", sa.String(25), nullable=True))
        batch.add_column(sa.Column("google_domain", sa.String(254), nullable=False, server_default=""))
        batch.add_column(sa.Column("google_verified_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("review_note", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint("valid_access_status", "access_status IN ('pending','approved','rejected')")
        batch.create_check_constraint("valid_access_role", "(access_status = 'approved' AND role IS NOT NULL) OR (access_status <> 'approved' AND role IS NULL)")


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("valid_access_status", type_="check")
        batch.drop_constraint("valid_access_role", type_="check")
        batch.drop_column("reviewed_at")
        batch.drop_column("review_note")
        batch.drop_column("google_verified_at")
        batch.drop_column("google_domain")
        batch.drop_column("requested_role")
        batch.drop_column("access_reason")
        batch.drop_column("access_identifier")
        batch.drop_column("access_affiliation")
        batch.drop_column("access_name")
        batch.drop_column("access_version")
        batch.drop_column("access_status")
        batch.alter_column("role", existing_type=sa.String(25), nullable=False)
