"""notas de entrada (NF-e) pela Distribuição DF-e da SEFAZ

Revision ID: d1e3f5a7b9c2
Revises: c6d8e0f2a4b6
"""
import sqlalchemy as sa
from alembic import op

revision = "d1e3f5a7b9c2"
down_revision = "c6d8e0f2a4b6"
branch_labels = None
depends_on = None

D = sa.DateTime(timezone=True)
V = sa.Numeric(15, 2)


def upgrade() -> None:
    with op.batch_alter_table("empresa") as b:
        b.add_column(sa.Column("captura_nfe", sa.Boolean(), nullable=False, server_default=sa.text("0")))
    op.create_table(
        "nfe_sync",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ultimo_nsu", sa.Integer(), nullable=False),
        sa.Column("situacao", sa.String(20), nullable=False),
        sa.Column("proxima_consulta_em", D), sa.Column("ultima_consulta_em", D), sa.Column("ultimo_erro", sa.Text()),
    )
    op.create_table(
        "nfe_entrada",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chave", sa.String(44), nullable=False),
        sa.Column("completa", sa.Boolean(), nullable=False),
        sa.Column("emitente_doc", sa.String(14), index=True), sa.Column("emitente_nome", sa.String(200)),
        sa.Column("emitente_ie", sa.String(20)), sa.Column("emitente_uf", sa.String(2)),
        sa.Column("destinatario_doc", sa.String(14)), sa.Column("numero", sa.String(9)), sa.Column("serie", sa.String(3)),
        sa.Column("modelo", sa.String(2)), sa.Column("natureza", sa.String(60)), sa.Column("tipo_operacao", sa.String(1)),
        sa.Column("data_emissao", D),
        *[sa.Column(n, V) for n in ("valor_total", "valor_produtos", "valor_icms", "valor_icms_st", "valor_ipi",
                                     "valor_frete", "valor_desconto", "valor_ibs", "valor_cbs")],
        sa.Column("protocolo", sa.String(20)), sa.Column("autorizada_em", D), sa.Column("situacao_resumo", sa.String(1)),
        sa.Column("situacao", sa.String(12), nullable=False), sa.Column("manifestacao", sa.String(6)),
        sa.Column("ciencia_em", D), sa.Column("ciencia_protocolo", sa.String(20)), sa.Column("ciencia_erro", sa.Text()),
        sa.Column("ciencia_tentativas", sa.Integer(), nullable=False),
        sa.Column("resumo_path", sa.String(500)), sa.Column("xml_path", sa.String(500)), sa.Column("nsu", sa.Integer()),
        sa.Column("criado_em", D, nullable=False),
        sa.UniqueConstraint("empresa_id", "chave", name="uq_nfe_entrada_empresa_chave"),
    )
    op.create_index("ix_nfe_entrada_empresa_emissao", "nfe_entrada", ["empresa_id", "data_emissao"])
    op.create_table(
        "nfe_evento",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chave", sa.String(44), nullable=False), sa.Column("codigo", sa.String(6), nullable=False),
        sa.Column("descricao", sa.String(100)), sa.Column("sequencia", sa.Integer(), nullable=False),
        sa.Column("data_evento", D), sa.Column("autor_doc", sa.String(14)), sa.Column("protocolo", sa.String(20)),
        sa.Column("origem", sa.String(10), nullable=False), sa.Column("nsu", sa.Integer()),
        sa.Column("xml_path", sa.String(500)), sa.Column("criado_em", D, nullable=False),
        sa.UniqueConstraint("empresa_id", "chave", "codigo", "sequencia", name="uq_nfe_evento"),
    )
    op.create_index("ix_nfe_evento_empresa_chave", "nfe_evento", ["empresa_id", "chave"])


def downgrade() -> None:
    op.drop_table("nfe_evento")
    op.drop_table("nfe_entrada")
    op.drop_table("nfe_sync")
    with op.batch_alter_table("empresa") as b:
        b.drop_column("captura_nfe")
