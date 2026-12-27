"""ICMS na entrada: análise da nota (valores guardados) e opção escolhida no item

Revision ID: d8f0a2c4e6b9
Revises: c6e8a0b2d4f7
"""
import sqlalchemy as sa
from alembic import op

revision = "d8f0a2c4e6b9"
down_revision = "c6e8a0b2d4f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "icms_analise",
        sa.Column("nfe_entrada_id", sa.Integer(), sa.ForeignKey("nfe_entrada.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sem_incidencia", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("observacao", sa.Text()),
        sa.Column("itens", sa.JSON(), nullable=False),
        sa.Column("total", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("analisado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_icms_analise_empresa_id", "icms_analise", ["empresa_id"])
    with op.batch_alter_table("icms_ajuste") as b:
        b.add_column(sa.Column("opcao", sa.String(80)))


def downgrade() -> None:
    with op.batch_alter_table("icms_ajuste") as b:
        b.drop_column("opcao")
    op.drop_index("ix_icms_analise_empresa_id", table_name="icms_analise")
    op.drop_table("icms_analise")
