"""Número da empresa no escritório (código do cliente), único quando preenchido

Revision ID: d4f6a8c0e2b5
Revises: b8d0f2a4c6e7
"""
import sqlalchemy as sa
from alembic import op

revision = "d4f6a8c0e2b5"
down_revision = "b8d0f2a4c6e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("empresa") as t:
        t.add_column(sa.Column("numero", sa.String(20), nullable=True))
    op.create_index("ux_empresa_numero", "empresa", ["escritorio_id", "numero"], unique=True,
                    sqlite_where=sa.text("numero IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ux_empresa_numero", table_name="empresa")
    with op.batch_alter_table("empresa") as t:
        t.drop_column("numero")
