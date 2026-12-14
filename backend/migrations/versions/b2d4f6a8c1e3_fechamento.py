"""Fechamento do mês, resumo por e-mail e avisos já enviados.

Revision ID: b2d4f6a8c1e3
Revises: a1c3e5d7f9b2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2d4f6a8c1e3"
down_revision: Union[str, Sequence[str], None] = "a1c3e5d7f9b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "fechamento",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("mes", sa.String(7), primary_key=True),
        sa.Column("foto", sa.JSON(), nullable=False),
        sa.Column("observacao", sa.Text(), nullable=True),
        sa.Column("concluido_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_table(
        "aviso_enviado",
        sa.Column("chave", sa.String(80), primary_key=True),
        sa.Column("enviado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column("usuario", sa.Column("resumo_email", sa.String(8), nullable=True))


def downgrade() -> None:
    op.drop_column("usuario", "resumo_email")
    op.drop_table("aviso_enviado")
    op.drop_table("fechamento")
