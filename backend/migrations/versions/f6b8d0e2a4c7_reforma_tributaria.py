"""módulo Reforma tributária: simulador 2027 e check-up de fornecedor

Revision ID: f6b8d0e2a4c7
Revises: e5a7c9d1f3b6
Create Date: 2026-12-16 21:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f6b8d0e2a4c7"
down_revision: Union[str, Sequence[str], None] = "e5a7c9d1f3b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reforma_simulacao",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("ano", sa.Integer(), nullable=False),
        sa.Column("regime", sa.String(12), nullable=False),
        sa.Column("atividade", sa.String(200), nullable=True),
        sa.Column("premissas", sa.JSON(), nullable=True),
        sa.Column("resultado", sa.JSON(), nullable=True),
        sa.Column("situacao", sa.String(12), nullable=False),
        sa.Column("criado_por_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reforma_simulacao_escritorio_id", "reforma_simulacao", ["escritorio_id"])
    op.create_table(
        "reforma_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("simulacao_id", sa.Integer(), sa.ForeignKey("reforma_simulacao.id", ondelete="CASCADE"), nullable=False),
        sa.Column("origem", sa.String(10), nullable=False),
        sa.Column("documento", sa.String(6), nullable=False),
        sa.Column("papel", sa.String(10), nullable=False),
        sa.Column("chave", sa.String(50), nullable=False),
        sa.Column("data", sa.Date(), nullable=False),
        sa.Column("contraparte_doc", sa.String(14), nullable=True),
        sa.Column("contraparte_nome", sa.String(200), nullable=True),
        sa.Column("contraparte_simples", sa.Boolean(), nullable=True),
        sa.Column("codigo", sa.String(12), nullable=True),
        sa.Column("descricao", sa.String(200), nullable=False),
        sa.Column("cfop", sa.String(4), nullable=True),
        sa.Column("cst_pis", sa.String(2), nullable=True),
        sa.Column("cclasstrib", sa.String(6), nullable=True),
        sa.Column("valor", sa.Numeric(15, 2), nullable=False),
        sa.Column("grupo", sa.String(64), nullable=False),
        sa.Column("classe", sa.String(14), nullable=False),
        sa.Column("classe_origem", sa.String(8), nullable=False),
        sa.Column("reducao", sa.Float(), nullable=True),
        sa.Column("reducao_origem", sa.String(8), nullable=True),
    )
    op.create_index("ix_reforma_item_simulacao_id", "reforma_item", ["simulacao_id"])
    op.create_index("ix_reforma_item_sim_grupo", "reforma_item", ["simulacao_id", "grupo"])
    op.create_table(
        "fornecedor_checkup",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("nome", sa.String(200), nullable=True),
        sa.Column("nota", sa.Integer(), nullable=True),
        sa.Column("faixa", sa.String(1), nullable=True),
        sa.Column("parcial", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("fatores", sa.JSON(), nullable=True),
        sa.Column("dados", sa.JSON(), nullable=True),
        sa.Column("cnd", sa.JSON(), nullable=True),
        sa.Column("historico", sa.JSON(), nullable=True),
        sa.Column("vigiar", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("consultado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_por_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("escritorio_id", "cnpj", name="uq_fornecedor_checkup"),
    )
    op.create_index("ix_fornecedor_checkup_escritorio_id", "fornecedor_checkup", ["escritorio_id"])


def downgrade() -> None:
    op.drop_table("fornecedor_checkup")
    op.drop_table("reforma_item")
    op.drop_table("reforma_simulacao")
