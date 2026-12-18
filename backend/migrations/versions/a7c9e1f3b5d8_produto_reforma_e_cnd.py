"""produto só da reforma (escritorio.produto) e consultas de CND; check-ups antigos voltam a ficar sem nota

Revision ID: a7c9e1f3b5d8
Revises: f6b8d0e2a4c7
Create Date: 2026-12-18 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7c9e1f3b5d8"
down_revision: Union[str, Sequence[str], None] = "f6b8d0e2a4c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("escritorio", sa.Column("produto", sa.String(10), nullable=False, server_default="completo"))
    op.create_table(
        "cnd_consulta",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("origem", sa.String(12), nullable=False),
        sa.Column("situacao", sa.String(12), nullable=False),
        sa.Column("teste", sa.Boolean(), nullable=False),
        sa.Column("resultado", sa.String(30), nullable=True),
        sa.Column("emissao", sa.Date(), nullable=True),
        sa.Column("validade", sa.Date(), nullable=True),
        sa.Column("protocolo", sa.String(40), nullable=True),
        sa.Column("tem_pdf", sa.Boolean(), nullable=False),
        sa.Column("erro", sa.String(300), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("concluido_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_cnd_consulta_escritorio_id", "cnd_consulta", ["escritorio_id"])
    op.create_index("ix_cnd_consulta_cnpj", "cnd_consulta", ["cnpj"])
    # A regra da nota mudou e a certidão informada à mão deixou de valer: recomeçam sem nota
    op.execute("UPDATE fornecedor_checkup SET nota = NULL, faixa = NULL, parcial = 1, cnd = NULL, historico = '[]'")


def downgrade() -> None:
    op.drop_table("cnd_consulta")
    op.drop_column("escritorio", "produto")
