"""Bonificação deixa de ser destinação (vira "outros") e a exportação guarda o resumo (NF-e por destinação)

Revision ID: a3c5e7f9b1d4
Revises: d4f6a8c0e2b5
"""
import sqlalchemy as sa
from alembic import op

revision = "a3c5e7f9b1d4"
down_revision = "d4f6a8c0e2b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE icms_manifesto SET destinacao = 'outros' WHERE destinacao = 'bonificacao'")
    op.execute("UPDATE icms_ajuste SET destinacao = 'outros' WHERE destinacao = 'bonificacao'")
    op.execute("UPDATE icms_config SET destinacao_padrao = NULL WHERE destinacao_padrao = 'bonificacao'")
    with op.batch_alter_table("exportacao") as t:
        t.add_column(sa.Column("resumo", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("exportacao") as t:
        t.drop_column("resumo")
