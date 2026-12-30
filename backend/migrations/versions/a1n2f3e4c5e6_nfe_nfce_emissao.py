"""Emissão de NF-e e NFC-e: cadastro da empresa e notas emitidas

Revision ID: a1n2f3e4c5e6
Revises: f2b4d6e8a0c1
"""
import sqlalchemy as sa
from alembic import op

revision = "a1n2f3e4c5e6"
down_revision = "f2b4d6e8a0c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "emissor_nfe",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("inscricao_estadual", sa.String(20)),
        sa.Column("crt", sa.String(1)),
        sa.Column("logradouro", sa.String(60)),
        sa.Column("numero", sa.String(60)),
        sa.Column("complemento", sa.String(60)),
        sa.Column("bairro", sa.String(60)),
        sa.Column("cep", sa.String(8)),
        sa.Column("cod_municipio", sa.String(7)),
        sa.Column("municipio", sa.String(60)),
        sa.Column("uf", sa.String(2)),
        sa.Column("serie_nfe", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("serie_nfce", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("proximo_nfe", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("proximo_nfce", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("p_cred_sn", sa.Numeric(5, 2)),
        sa.Column("producao_liberada", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "nota_mercadoria",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("modelo", sa.Integer(), nullable=False),
        sa.Column("ambiente", sa.Integer(), nullable=False),
        sa.Column("serie", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("cnf", sa.String(8), nullable=False),
        sa.Column("chave", sa.String(44), index=True),
        sa.Column("situacao", sa.String(12), nullable=False, index=True),
        sa.Column("referencia", sa.String(60)),
        sa.Column("natureza", sa.String(60)),
        sa.Column("destinatario", sa.JSON()),
        sa.Column("itens", sa.JSON(), nullable=False),
        sa.Column("pagamento", sa.JSON()),
        sa.Column("valor", sa.Numeric(15, 2), nullable=False),
        sa.Column("protocolo", sa.String(20)),
        sa.Column("c_stat", sa.String(4)),
        sa.Column("mensagem", sa.Text()),
        sa.Column("qr_code", sa.Text()),
        sa.Column("xml_path", sa.String(300)),
        sa.Column("xml_cancelamento_path", sa.String(300)),
        sa.Column("chave_api_id", sa.Integer(), sa.ForeignKey("chave_api.id", ondelete="SET NULL")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("autorizada_em", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("empresa_id", "referencia", name="uq_nota_mercadoria_empresa_referencia"),
        sa.UniqueConstraint("ambiente", "chave", name="uq_nota_mercadoria_ambiente_chave"),
    )
    op.create_index("ix_nota_mercadoria_escritorio_id", "nota_mercadoria", ["escritorio_id"])
    op.create_index("ix_nota_mercadoria_empresa_id", "nota_mercadoria", ["empresa_id"])


def downgrade() -> None:
    op.drop_index("ix_nota_mercadoria_empresa_id", table_name="nota_mercadoria")
    op.drop_index("ix_nota_mercadoria_escritorio_id", table_name="nota_mercadoria")
    op.drop_table("nota_mercadoria")
    op.drop_table("emissor_nfe")
