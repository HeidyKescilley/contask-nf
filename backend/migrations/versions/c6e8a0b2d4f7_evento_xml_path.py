"""Arquivo do evento que não veio pelo ADN (ISSNet, emissor, consulta à Sefin) e origem da NF-e de entrada.

Revision ID: c6e8a0b2d4f7
Revises: b4d6f8a0c2e5
"""
import sqlalchemy as sa
from alembic import op

revision = "c6e8a0b2d4f7"
down_revision = "b4d6f8a0c2e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("evento_nota") as b:
        b.add_column(sa.Column("xml_path", sa.String(500), nullable=True))
    with op.batch_alter_table("nfe_entrada") as b:
        b.add_column(sa.Column("origem", sa.String(12), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nfe_entrada") as b:
        b.drop_column("origem")
    with op.batch_alter_table("evento_nota") as b:
        b.drop_column("xml_path")
