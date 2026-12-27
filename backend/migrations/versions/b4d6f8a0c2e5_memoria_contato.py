"""Memória resumida das conversas por contato do atendimento

Revision ID: b4d6f8a0c2e5
Revises: a3c5e7f9b1d4
"""
import sqlalchemy as sa
from alembic import op

revision = "b4d6f8a0c2e5"
down_revision = "a3c5e7f9b1d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("at_contato") as t:
        t.add_column(sa.Column("memoria", sa.Text(), nullable=True))
        t.add_column(sa.Column("memoria_ate_id", sa.Integer(), nullable=True))
        t.add_column(sa.Column("memoria_em", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("at_contato") as t:
        t.drop_column("memoria_em")
        t.drop_column("memoria_ate_id")
        t.drop_column("memoria")
