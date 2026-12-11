"""Plano do escritório (número de CNPJs e IA).

Revision ID: b2d4f6a8c0e1
Revises: a1c3e5f7b9d2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2d4f6a8c0e1"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f7b9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("escritorio") as t:
        t.add_column(sa.Column("plano", sa.String(30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("escritorio") as t:
        t.drop_column("plano")
