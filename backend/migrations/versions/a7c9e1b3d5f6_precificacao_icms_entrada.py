"""Precificação para a reforma e ICMS na entrada (ST, DIFAL e antecipação, com o manifesto das notas)

Revision ID: a7c9e1b3d5f6
Revises: e4a6c8b0d2f3
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c9e1b3d5f6"
down_revision = "e4a6c8b0d2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preco_config",
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("regime", sa.String(10)),
        sa.Column("atividade", sa.String(12)),
        sa.Column("aproveita_icms", sa.Boolean, nullable=False, server_default=sa.text("1")),
        sa.Column("aliquota_padrao", sa.Numeric(7, 4)),
        sa.Column("cclasstrib_padrao", sa.String(6)),
        sa.Column("reducao_fornecedor", sa.Numeric(7, 4)),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "preco_item",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("chave", sa.String(44), nullable=False),
        sa.Column("numero", sa.String(9)),
        sa.Column("n_item", sa.Integer, nullable=False),
        sa.Column("data", sa.Date, nullable=False),
        sa.Column("parceiro", sa.String(200)),
        sa.Column("codigo", sa.String(60)),
        sa.Column("ean", sa.String(14)),
        sa.Column("descricao", sa.String(200), nullable=False),
        sa.Column("ncm", sa.String(8)),
        sa.Column("unidade", sa.String(6)),
        sa.Column("preco", sa.Numeric(18, 6), nullable=False),
        sa.Column("aliquota", sa.Numeric(9, 6), nullable=False),
        sa.Column("sem_pis_cofins", sa.Boolean, nullable=False),
        sa.Column("cclasstrib", sa.String(6)),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("empresa_id", "chave", "n_item", name="uq_preco_item"),
    )
    op.create_table(
        "preco_vinculo",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("produto_venda", sa.String(300), nullable=False),
        sa.Column("produto_compra", sa.String(300), nullable=False),
        sa.Column("fator", sa.Numeric(12, 4), nullable=False),
        sa.UniqueConstraint("empresa_id", "produto_venda", name="uq_preco_vinculo"),
    )
    op.create_table(
        "preco_calculo",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("escritorio_id", sa.Integer, sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("produto", sa.String(200), nullable=False),
        sa.Column("entrada", sa.JSON, nullable=False),
        sa.Column("resultado", sa.JSON, nullable=False),
        sa.Column("versao", sa.String(20), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "icms_config",
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("contribuinte", sa.Boolean),
        sa.Column("simples", sa.Boolean),
        sa.Column("antecipacao", sa.Boolean, nullable=False, server_default=sa.text("0")),
        sa.Column("credenciada", sa.Boolean, nullable=False, server_default=sa.text("0")),
        sa.Column("destinacao_padrao", sa.String(20)),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "icms_manifesto",
        sa.Column("nfe_entrada_id", sa.Integer, sa.ForeignKey("nfe_entrada.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("destinacao", sa.String(20), nullable=False),
        sa.Column("data_chegada", sa.Date, nullable=False, index=True),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "icms_ajuste",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("nfe_entrada_id", sa.Integer, sa.ForeignKey("nfe_entrada.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("n_item", sa.Integer, nullable=False),
        sa.Column("destinacao", sa.String(20)),
        sa.Column("tratamento", sa.String(12), nullable=False),
        sa.Column("regra_id", sa.String(40)),
        sa.Column("aliquota_interna", sa.Numeric(7, 4)),
        sa.Column("mva", sa.Numeric(9, 4)),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("nfe_entrada_id", "n_item", name="uq_icms_ajuste"),
    )
    op.create_table(
        "icms_guia",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("tipo", sa.String(12), nullable=False),
        sa.Column("mes", sa.String(7), nullable=False),
        sa.Column("valor", sa.Numeric(15, 2), nullable=False),
        sa.Column("itens", sa.JSON, nullable=False),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for t in ("icms_guia", "icms_ajuste", "icms_manifesto", "icms_config", "preco_calculo", "preco_vinculo",
              "preco_item", "preco_config"):
        op.drop_table(t)
