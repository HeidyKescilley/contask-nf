"""NF-e de saída importadas (nfe_saida)

Revision ID: e5p7g9f1b3d4
Revises: d4n6f8e0a2c3
"""
import sqlalchemy as sa
from alembic import op

revision = "e5p7g9f1b3d4"
down_revision = "d4n6f8e0a2c3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "nfe_saida",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chave", sa.String(44), nullable=False),
        sa.Column("destinatario_doc", sa.String(14)),
        sa.Column("destinatario_nome", sa.String(200)),
        sa.Column("destinatario_uf", sa.String(2)),
        sa.Column("numero", sa.String(9)),
        sa.Column("serie", sa.String(3)),
        sa.Column("modelo", sa.String(2)),
        sa.Column("natureza", sa.String(60)),
        sa.Column("tipo_operacao", sa.String(1)),
        sa.Column("finalidade", sa.String(1)),
        sa.Column("data_emissao", sa.DateTime(timezone=True)),
        *[sa.Column(c, sa.Numeric(15, 2)) for c in ("valor_total", "valor_produtos", "valor_icms", "valor_icms_st",
                                                    "valor_ipi", "valor_frete", "valor_desconto")],
        sa.Column("protocolo", sa.String(20)),
        sa.Column("autorizada_em", sa.DateTime(timezone=True)),
        sa.Column("situacao", sa.String(12), nullable=False, server_default="autorizada"),
        sa.Column("xml_path", sa.String(500)),
        sa.Column("xml_cancelamento_path", sa.String(500)),
        sa.Column("origem", sa.String(12)),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("empresa_id", "chave", name="uq_nfe_saida_empresa_chave"),
    )
    op.create_index("ix_nfe_saida_empresa_emissao", "nfe_saida", ["empresa_id", "data_emissao"])
    op.create_index("ix_nfe_saida_destinatario_doc", "nfe_saida", ["destinatario_doc"])


def downgrade() -> None:
    op.drop_table("nfe_saida")
