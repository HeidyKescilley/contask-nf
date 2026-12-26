"""Uso livre: conta gratuita e sem limites (criadores e sócios do Contask), escolhida na administração.

Revision ID: e4a6c8b0d2f3
Revises: d3f5a7c9e1b2
"""
import sqlalchemy as sa
from alembic import op

revision = "e4a6c8b0d2f3"
down_revision = "d3f5a7c9e1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("escritorio") as t:
        t.add_column(sa.Column("uso_livre", sa.Boolean(), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    with op.batch_alter_table("escritorio") as t:
        t.drop_column("uso_livre")
