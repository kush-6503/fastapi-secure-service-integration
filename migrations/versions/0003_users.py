from alembic import op
import sqlalchemy as sa
revision='0003';down_revision='0002';branch_labels=None;depends_on=None
def upgrade():
    op.create_table('app_users',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('username',sa.String(120),unique=True,nullable=False),sa.Column('password_hash',sa.String(255),nullable=False),sa.Column('role',sa.String(30),nullable=False))
def downgrade():op.drop_table('app_users')
