"""apuração própria do PIS/COFINS na nota emitida (CST e alíquotas)

Revision ID: c6d8e0f2a4b6
Revises: b5c7d9e1f3a5
"""
import sqlalchemy as sa
from alembic import op

revision = "c6d8e0f2a4b6"
down_revision = "b5c7d9e1f3a5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("nota_emitida") as b:
        b.add_column(sa.Column("piscofins", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nota_emitida") as b:
        b.drop_column("piscofins")
