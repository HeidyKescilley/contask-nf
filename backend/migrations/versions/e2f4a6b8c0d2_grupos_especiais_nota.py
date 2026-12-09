"""grupos especiais da DPS na nota emitida (obra, evento e imóvel)

Revision ID: e2f4a6b8c0d2
Revises: d1e3f5a7b9c2
"""
import sqlalchemy as sa
from alembic import op

revision = "e2f4a6b8c0d2"
down_revision = "d1e3f5a7b9c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("nota_emitida") as b:
        b.add_column(sa.Column("especiais", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nota_emitida") as b:
        b.drop_column("especiais")
