"""Calculadora de preços do site: o cálculo feito fica no lead

Revision ID: b8d0f2a4c6e7
Revises: a7c9e1b3d5f6
"""
import sqlalchemy as sa
from alembic import op

revision = "b8d0f2a4c6e7"
down_revision = "a7c9e1b3d5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("lead") as t:
        t.add_column(sa.Column("calculo", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("lead") as t:
        t.drop_column("calculo")
