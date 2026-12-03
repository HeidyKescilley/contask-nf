"""origem da nota (ADN ou XML importado pelo usuário)

Revision ID: b5c7d9e1f3a5
Revises: a4b6c8d0e2f4
"""
import sqlalchemy as sa
from alembic import op

revision = "b5c7d9e1f3a5"
down_revision = "a4b6c8d0e2f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("nota") as b:
        b.add_column(sa.Column("origem", sa.String(20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nota") as b:
        b.drop_column("origem")
