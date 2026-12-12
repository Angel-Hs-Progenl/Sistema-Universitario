"""link evaluation assignments to academic groups"""
from alembic import op
import sqlalchemy as sa
revision = 'c7efe46543bb'
down_revision = '0e38301be981'
branch_labels = None
depends_on = None
def upgrade():
    # group_name contains historical assignment labels. Keep it until every
    # existing row has an authorized mapping to an academic group.
    op.add_column('evaluation_assignments', sa.Column('group_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_evaluation_assignments_group_id'), 'evaluation_assignments', ['group_id'], unique=False)
    op.create_foreign_key(None, 'evaluation_assignments', 'academic_groups', ['group_id'], ['id'])

def downgrade():
    # Older installations may have applied the former upgrade, which removed
    # group_name. Recreate it only if absent; never replace retained values.
    columns = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('evaluation_assignments')}
    if 'group_name' not in columns:
        op.add_column('evaluation_assignments', sa.Column('group_name', sa.String(length=80), nullable=True))
    op.drop_constraint(None, 'evaluation_assignments', type_='foreignkey')
    op.drop_index(op.f('ix_evaluation_assignments_group_id'), table_name='evaluation_assignments')
    op.drop_column('evaluation_assignments', 'group_id')
