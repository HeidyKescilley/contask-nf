"""Busca das NFS-e direto no ISSNet do DF.

Revision ID: e5a7c9d1f3b4
Revises: d4f6b8c0e2a3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5a7c9d1f3b4"
down_revision: Union[str, Sequence[str], None] = "d4f6b8c0e2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "issnet_sync",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pendente", sa.Boolean(), nullable=False),
        sa.Column("prioridade", sa.Integer(), nullable=False),
        sa.Column("situacao", sa.String(20), nullable=False),
        sa.Column("inscricao", sa.String(15), nullable=True),
        sa.Column("falta_inscricao", sa.Boolean(), nullable=False),
        sa.Column("ultimo_numero", sa.Integer(), nullable=True),
        sa.Column("ultima_busca_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("conferida_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completa_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notas_novas", sa.Integer(), nullable=False),
        sa.Column("ultimo_erro", sa.Text(), nullable=True),
    )
    op.create_index("ix_issnet_sync_pendente", "issnet_sync", ["pendente"])


def downgrade() -> None:
    op.drop_index("ix_issnet_sync_pendente", "issnet_sync")
    op.drop_table("issnet_sync")
