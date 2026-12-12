"""restore evaluation assignment group name"""
from alembic import op
import sqlalchemy as sa
revision = '4fd1fbdfb643'
down_revision = 'c7efe46543bb'
branch_labels = None
depends_on = None
def upgrade():
    columns = {
        column['name']: column
        for column in sa.inspect(op.get_bind()).get_columns('evaluation_assignments')
    }
    if 'group_name' not in columns:
        # Supports installations that already ran the former c7efe upgrade.
        op.add_column('evaluation_assignments', sa.Column('group_name', sa.String(length=80), nullable=True))
    elif not columns['group_name']['nullable']:
        op.alter_column('evaluation_assignments', 'group_name', existing_type=sa.String(length=80), nullable=True)

def downgrade():
    # The label may contain historical data; a downgrade must not erase it.
    pass
