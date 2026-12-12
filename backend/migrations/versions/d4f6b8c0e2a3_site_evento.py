"""Cliques importantes do site de vendas (planos, teste grátis e WhatsApp), sem cookie e sem dado pessoal.

Revision ID: d4f6b8c0e2a3
Revises: c3e5a7b9d1f2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4f6b8c0e2a3"
down_revision: Union[str, Sequence[str], None] = "c3e5a7b9d1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "site_evento",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dia", sa.Date(), nullable=False),
        sa.Column("nome", sa.String(30), nullable=False),
        sa.Column("detalhe", sa.String(60), nullable=True),
        sa.Column("pagina", sa.String(120), nullable=False),
        sa.Column("visitante", sa.String(16), nullable=False),
    )
    op.create_index("ix_site_evento_dia", "site_evento", ["dia"])


def downgrade() -> None:
    op.drop_index("ix_site_evento_dia", "site_evento")
    op.drop_table("site_evento")
