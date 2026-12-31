"""Dados completos da NF-e (frete, informações, operação) para editar o rascunho e a nota rejeitada.

Revision ID: c3n5f7e9d1b2
Revises: b2n4f6e8c0a1
"""
import sqlalchemy as sa
from alembic import op

revision = "c3n5f7e9d1b2"
down_revision = "b2n4f6e8c0a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("nota_mercadoria") as t:
        t.add_column(sa.Column("extras", sa.JSON()))


def downgrade() -> None:
    with op.batch_alter_table("nota_mercadoria") as t:
        t.drop_column("extras")
