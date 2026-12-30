"""Liga a emissão de NF-e e de NFC-e empresa por empresa.

Revision ID: b2n4f6e8c0a1
Revises: a1n2f3e4c5e6
"""
import sqlalchemy as sa
from alembic import op

revision = "b2n4f6e8c0a1"
down_revision = "a1n2f3e4c5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("emissor_nfe") as t:
        t.add_column(sa.Column("emite_nfe", sa.Boolean(), nullable=False, server_default=sa.text("0")))
        t.add_column(sa.Column("emite_nfce", sa.Boolean(), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    with op.batch_alter_table("emissor_nfe") as t:
        t.drop_column("emite_nfce")
        t.drop_column("emite_nfe")
