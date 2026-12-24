"""Administração > Resultados: custos lançados, metas, preços, saldo da IA e tokens em cache.

Revision ID: b1d3f5a7c9e2
Revises: a9c1e3f5b7d2
"""
import sqlalchemy as sa
from alembic import op

revision = "b1d3f5a7c9e2"
down_revision = "a9c1e3f5b7d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "custo_lancamento",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("categoria", sa.String(12), nullable=False),
        sa.Column("descricao", sa.String(200), nullable=False),
        sa.Column("valor", sa.Numeric(10, 2), nullable=False),
        sa.Column("inicio", sa.Date(), nullable=False),
        sa.Column("fim", sa.Date(), nullable=True),
        sa.Column("recorrente", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "meta_mensal",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mes", sa.Date(), nullable=False),
        sa.Column("indicador", sa.String(20), nullable=False),
        sa.Column("valor", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("mes", "indicador", name="uq_meta_mensal_mes_indicador"),
    )
    op.create_index("ix_meta_mensal_mes", "meta_mensal", ["mes"])
    op.create_table(
        "resultado_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dolar", sa.Numeric(6, 2), nullable=False, server_default="5.50"),
        sa.Column("cnd", sa.Numeric(10, 2), nullable=True),
        sa.Column("taxa_cobranca", sa.Numeric(10, 2), nullable=True),
        sa.Column("churn_estimado", sa.Numeric(5, 2), nullable=False, server_default="5"),
        sa.Column("chaves_ia", sa.JSON(), nullable=True),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ia_saldo",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provedor", sa.String(20), nullable=False),
        sa.Column("chave", sa.String(16), nullable=False),
        sa.Column("usos", sa.String(40), nullable=False),
        sa.Column("moeda", sa.String(3), nullable=False),
        sa.Column("total", sa.Numeric(12, 4), nullable=False),
        sa.Column("bonus", sa.Numeric(12, 4), nullable=False, server_default="0"),
        sa.Column("recarga", sa.Numeric(12, 4), nullable=False, server_default="0"),
        sa.Column("disponivel", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("lido_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ia_saldo_chave_lido", "ia_saldo", ["chave", "lido_em"])
    op.create_table(
        "ia_gasto_dia",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dia", sa.Date(), nullable=False),
        sa.Column("provedor", sa.String(20), nullable=False),
        sa.Column("chave_nome", sa.String(80), nullable=False),
        sa.Column("modelo", sa.String(80), nullable=False),
        sa.Column("cache", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("entrada", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("saida", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("requisicoes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("custo_usd", sa.Numeric(12, 6), nullable=False),
        sa.UniqueConstraint("dia", "chave_nome", "modelo", name="uq_ia_gasto_dia"),
    )
    op.create_index("ix_ia_gasto_dia_dia", "ia_gasto_dia", ["dia"])
    op.create_table(
        "ia_importacao",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provedor", sa.String(20), nullable=False),
        sa.Column("inicio", sa.Date(), nullable=False),
        sa.Column("fim", sa.Date(), nullable=False),
        sa.Column("custo_usd", sa.Numeric(12, 6), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    with op.batch_alter_table("ia_uso") as b:
        b.add_column(sa.Column("tokens_cache", sa.Integer(), nullable=True))
    with op.batch_alter_table("at_uso") as b:
        b.add_column(sa.Column("tokens_cache", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("at_uso") as b:
        b.drop_column("tokens_cache")
    with op.batch_alter_table("ia_uso") as b:
        b.drop_column("tokens_cache")
    op.drop_table("ia_importacao")
    op.drop_index("ix_ia_gasto_dia_dia", "ia_gasto_dia")
    op.drop_table("ia_gasto_dia")
    op.drop_index("ix_ia_saldo_chave_lido", "ia_saldo")
    op.drop_table("ia_saldo")
    op.drop_table("resultado_config")
    op.drop_index("ix_meta_mensal_mes", "meta_mensal")
    op.drop_table("meta_mensal")
    op.drop_table("custo_lancamento")
