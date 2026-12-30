"""Initial demo vendor, order and outbox schemas."""
from alembic import op
import sqlalchemy as sa
revision='0001'
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('vendors',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('name',sa.String(120),nullable=False),sa.Column('contact',sa.String(120),nullable=False))
    op.create_table('orders',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('vendor_id',sa.Integer(),nullable=False),sa.Column('sku',sa.String(100),nullable=False),sa.Column('status',sa.String(30),nullable=False),sa.Column('idempotency_key',sa.String(120),nullable=False,unique=True),sa.Column('webhook_url',sa.Text(),nullable=False))
    op.create_table('deliveries',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('order_id',sa.Integer(),nullable=False),sa.Column('endpoint',sa.Text(),nullable=False),sa.Column('status',sa.String(30),nullable=False),sa.Column('attempts',sa.Integer(),nullable=False),sa.Column('error',sa.Text(),nullable=False))

def downgrade():
    for name in ('deliveries','orders','vendors'):op.drop_table(name)
