"""Checagem diária da documentação técnica da NFS-e (vigia_leiaute).

Revision ID: a9c1e3f5b7d2
Revises: e8f0a2b4c6d3
"""
import sqlalchemy as sa
from alembic import op

revision = "a9c1e3f5b7d2"
down_revision = "e8f0a2b4c6d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vigia_leiaute",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("verificado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("situacao", sa.String(12), nullable=False),
        sa.Column("resumo", sa.String(600), nullable=False),
        sa.Column("mudancas", sa.JSON(), nullable=True),
        sa.Column("assinatura", sa.JSON(), nullable=True),
        sa.Column("avisados", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_vigia_leiaute_verificado_em", "vigia_leiaute", ["verificado_em"])


def downgrade() -> None:
    op.drop_index("ix_vigia_leiaute_verificado_em", "vigia_leiaute")
    op.drop_table("vigia_leiaute")
