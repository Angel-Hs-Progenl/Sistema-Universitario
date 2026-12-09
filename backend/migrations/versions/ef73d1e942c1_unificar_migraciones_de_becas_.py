"""unificar migraciones de becas evaluacion docente y acceso google"""
from alembic import op
import sqlalchemy as sa
revision = 'ef73d1e942c1'
down_revision = ('0013_google_access_review', '5ba1ee821547', 'e50dac3e6d4a')
branch_labels = None
depends_on = None
def upgrade():
    pass
def downgrade():
    pass
