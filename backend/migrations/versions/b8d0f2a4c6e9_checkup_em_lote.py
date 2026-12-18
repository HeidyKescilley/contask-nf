"""check-up de fornecedor em lote: fila e fornecedores importados por XML

Revision ID: b8d0f2a4c6e9
Revises: a7c9e1f3b5d8
Create Date: 2026-12-18 18:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b8d0f2a4c6e9"
down_revision: Union[str, Sequence[str], None] = "a7c9e1f3b5d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "fornecedor_nota",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chave", sa.String(50), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("nome", sa.String(200), nullable=True),
        sa.Column("comprador", sa.String(14), nullable=False),
        sa.Column("comprador_nome", sa.String(200), nullable=True),
        sa.Column("data", sa.Date(), nullable=False),
        sa.Column("valor", sa.Numeric(15, 2), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("escritorio_id", "chave", name="uq_fornecedor_nota"),
    )
    op.create_index("ix_fornecedor_nota_escritorio_id", "fornecedor_nota", ["escritorio_id"])
    op.create_table(
        "checkup_fila",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("nome", sa.String(200), nullable=True),
        sa.Column("empresa", sa.String(14), nullable=True),
        sa.Column("situacao", sa.String(10), nullable=False),
        sa.Column("erro", sa.String(300), nullable=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("escritorio_id", "cnpj", name="uq_checkup_fila"),
    )
    op.create_index("ix_checkup_fila_escritorio_id", "checkup_fila", ["escritorio_id"])
    op.create_index("ix_checkup_fila_situacao", "checkup_fila", ["situacao"])
    op.add_column("fornecedor_checkup", sa.Column("empresas", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("fornecedor_checkup", "empresas")
    op.drop_table("checkup_fila")
    op.drop_table("fornecedor_nota")
