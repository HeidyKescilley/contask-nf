"""Desconto na mensalidade por cliente (percentual ou valor, por um número de meses)

Revision ID: e5b7d9f1a3c4
Revises: d2f4a6b8c0e1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5b7d9f1a3c4"
down_revision: Union[str, Sequence[str], None] = "d2f4a6b8c0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "desconto_assinatura",
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("valor", sa.Numeric(10, 2), nullable=False),
        sa.Column("meses", sa.Integer(), nullable=False),
        sa.Column("primeiro_vencimento", sa.Date(), nullable=True),
        sa.Column("motivo", sa.String(200), nullable=True),
        sa.Column("criado_por", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    with op.batch_alter_table("assinatura") as b:
        b.add_column(sa.Column("valor_asaas", sa.Numeric(10, 2), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assinatura") as b:
        b.drop_column("valor_asaas")
    op.drop_table("desconto_assinatura")
