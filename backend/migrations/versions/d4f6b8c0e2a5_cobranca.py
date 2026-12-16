"""cobranças do Asaas (mensalidade e avulsa) para a gestão na administração

Revision ID: d4f6b8c0e2a5
Revises: c3e5a7b9d2f4
Create Date: 2026-12-16 16:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4f6b8c0e2a5"
down_revision: Union[str, Sequence[str], None] = "c3e5a7b9d2f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("assinatura") as t:
        t.add_column(sa.Column("nome_cobranca", sa.String(200), nullable=True))
        t.add_column(sa.Column("email_cobranca", sa.String(200), nullable=True))
    op.create_table(
        "cobranca",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cliente_asaas", sa.String(40), nullable=True),
        sa.Column("tipo", sa.String(12), nullable=False),
        sa.Column("descricao", sa.String(300), nullable=True),
        sa.Column("valor", sa.Numeric(10, 2), nullable=False),
        sa.Column("vencimento", sa.Date(), nullable=False),
        sa.Column("forma", sa.String(12), nullable=True),
        sa.Column("situacao", sa.String(30), nullable=False),
        sa.Column("link", sa.String(300), nullable=True),
        sa.Column("boleto", sa.String(300), nullable=True),
        sa.Column("pago_em", sa.Date(), nullable=True),
        sa.Column("email_enviado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cobranca_escritorio_id", "cobranca", ["escritorio_id"])
    op.create_index("ix_cobranca_vencimento", "cobranca", ["vencimento"])


def downgrade() -> None:
    op.drop_index("ix_cobranca_vencimento", "cobranca")
    op.drop_index("ix_cobranca_escritorio_id", "cobranca")
    op.drop_table("cobranca")
    with op.batch_alter_table("assinatura") as t:
        t.drop_column("email_cobranca")
        t.drop_column("nome_cobranca")
