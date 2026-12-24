"""Plano anual: ciclo da assinatura (mensal ou anual).

Revision ID: c2e4a6b8d0f1
Revises: b1d3f5a7c9e2
"""
import sqlalchemy as sa
from alembic import op

revision = "c2e4a6b8d0f1"
down_revision = "b1d3f5a7c9e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("assinatura") as t:
        t.add_column(sa.Column("ciclo", sa.String(6), nullable=False, server_default="mensal"))


def downgrade() -> None:
    with op.batch_alter_table("assinatura") as t:
        t.drop_column("ciclo")
