"""ISSNet: desde quando a consulta das notas recebidas não responde (E232)

Revision ID: e1a3c5b7d9f2
Revises: d8f0a2c4e6b9
"""
import sqlalchemy as sa
from alembic import op

revision = "e1a3c5b7d9f2"
down_revision = "d8f0a2c4e6b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("issnet_sync") as b:
        b.add_column(sa.Column("recebidas_falha_desde", sa.Date()))


def downgrade() -> None:
    with op.batch_alter_table("issnet_sync") as b:
        b.drop_column("recebidas_falha_desde")
