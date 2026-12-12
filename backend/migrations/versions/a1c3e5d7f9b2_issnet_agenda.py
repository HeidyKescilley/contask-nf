"""Agenda própria da busca no ISSNet e números que faltaram na sequência.

Revision ID: a1c3e5d7f9b2
Revises: e5a7c9d1f3b4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1c3e5d7f9b2"
down_revision: Union[str, Sequence[str], None] = "e5a7c9d1f3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("issnet_sync") as t:
        t.add_column(sa.Column("proxima_em", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("tentativas", sa.Integer(), nullable=False, server_default="0"))
        t.add_column(sa.Column("numeros_faltando", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("issnet_sync") as t:
        t.drop_column("numeros_faltando")
        t.drop_column("tentativas")
        t.drop_column("proxima_em")
