"""unificar migraciones SIACA e IA"""
from alembic import op
import sqlalchemy as sa
revision = '9c961f9957f2'
down_revision = ('0014_merge_modules', '3da6ece10065')
branch_labels = None
depends_on = None
def upgrade():
    pass
def downgrade():
    pass
