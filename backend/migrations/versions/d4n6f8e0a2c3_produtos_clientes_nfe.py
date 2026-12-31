"""Produtos da NF-e, situação no ICMS dos clientes e logo do DANFE

Revision ID: d4n6f8e0a2c3
Revises: c3n5f7e9d1b2
"""
import sqlalchemy as sa
from alembic import op

revision = "d4n6f8e0a2c3"
down_revision = "c3n5f7e9d1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("tomador") as t:
        t.add_column(sa.Column("indicador_ie", sa.String(1)))
        t.add_column(sa.Column("inscricao_estadual", sa.String(20)))
    with op.batch_alter_table("emissor_nfe") as t:
        t.add_column(sa.Column("logo_path", sa.String(300)))
    op.create_table(
        "produto_nfe",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("escritorio_id", sa.Integer, sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("codigo", sa.String(60), nullable=False),
        sa.Column("descricao", sa.String(120), nullable=False),
        sa.Column("ncm", sa.String(8), nullable=False),
        sa.Column("cest", sa.String(7)),
        sa.Column("gtin", sa.String(14)),
        sa.Column("unidade", sa.String(6), nullable=False),
        sa.Column("valor_unitario", sa.Numeric(15, 4)),
        sa.Column("csosn", sa.String(3), nullable=False),
        sa.Column("cfop", sa.String(4)),
        sa.Column("origem", sa.String(1), nullable=False),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default=sa.text("1")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("empresa_id", "codigo", name="uq_produto_nfe_empresa_codigo"),
    )


def downgrade() -> None:
    op.drop_table("produto_nfe")
    with op.batch_alter_table("emissor_nfe") as t:
        t.drop_column("logo_path")
    with op.batch_alter_table("tomador") as t:
        t.drop_column("inscricao_estadual")
        t.drop_column("indicador_ie")
