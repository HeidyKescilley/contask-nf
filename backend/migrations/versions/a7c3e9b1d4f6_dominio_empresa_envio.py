"""domínio: ligação da empresa e envio de cada nota

Revision ID: a7c3e9b1d4f6
Revises: f6a2b4c8d1e3
Create Date: 2026-12-03 19:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7c3e9b1d4f6"
down_revision: Union[str, Sequence[str], None] = "f6a2b4c8d1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dominio_empresa",
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("chave_contador_cifrada", sa.Text(), nullable=True),
        sa.Column("integration_key_cifrada", sa.Text(), nullable=True),
        sa.Column("boxe", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("ativada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("nome_contabilidade", sa.String(200), nullable=True),
        sa.Column("nome_cliente", sa.String(200), nullable=True),
        sa.Column("cnpj_confirmado", sa.String(14), nullable=True),
        sa.ForeignKeyConstraint(["empresa_id"], ["empresa.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("empresa_id"),
    )
    op.create_table(
        "dominio_envio",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("nota_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(15), nullable=False, server_default="pendente"),
        sa.Column("status_nota", sa.String(15), nullable=True),
        sa.Column("mensagem", sa.Text(), nullable=True),
        sa.Column("tentativas", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["empresa_id"], ["empresa.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["nota_id"], ["nota.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nota_id", name="uq_dominio_envio_nota"),
    )
    op.create_index("ix_dominio_envio_empresa_id", "dominio_envio", ["empresa_id"])
    op.create_index("ix_dominio_envio_status", "dominio_envio", ["status"])


def downgrade() -> None:
    op.drop_index("ix_dominio_envio_status", table_name="dominio_envio")
    op.drop_index("ix_dominio_envio_empresa_id", table_name="dominio_envio")
    op.drop_table("dominio_envio")
    op.drop_table("dominio_empresa")
