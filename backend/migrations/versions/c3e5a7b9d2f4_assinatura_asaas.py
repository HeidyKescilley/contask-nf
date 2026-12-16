"""mensalidade pelo Asaas: assinatura e registro de pagamentos

Revision ID: c3e5a7b9d2f4
Revises: b2d4f6a8c1e3
Create Date: 2026-12-16 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c3e5a7b9d2f4"
down_revision: Union[str, Sequence[str], None] = "b2d4f6a8c1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assinatura",
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("plano", sa.String(30), nullable=False),
        sa.Column("valor", sa.Numeric(10, 2), nullable=False),
        sa.Column("forma", sa.String(12), nullable=False),
        sa.Column("cpf_cnpj", sa.String(14), nullable=False),
        sa.Column("cliente_asaas", sa.String(40), nullable=False),
        sa.Column("assinatura_asaas", sa.String(40), nullable=True),
        sa.Column("situacao", sa.String(12), nullable=False),
        sa.Column("cobranca_id", sa.String(40), nullable=True),
        sa.Column("link_pagamento", sa.String(300), nullable=True),
        sa.Column("vencimento", sa.Date(), nullable=True),
        sa.Column("ultimo_pagamento_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_assinatura_assinatura_asaas", "assinatura", ["assinatura_asaas"])
    op.create_table(
        "pagamento_registro",
        sa.Column("chave", sa.String(80), primary_key=True),
        sa.Column("momento", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("pagamento_registro")
    op.drop_index("ix_assinatura_assinatura_asaas", "assinatura")
    op.drop_table("assinatura")
