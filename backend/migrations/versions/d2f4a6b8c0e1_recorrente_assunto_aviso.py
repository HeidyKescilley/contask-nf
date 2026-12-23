"""Recorrente: assunto do e-mail e aviso de nota emitida (e-mail ou WhatsApp)

Revision ID: d2f4a6b8c0e1
Revises: c1e3a5b7d9f2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d2f4a6b8c0e1"
down_revision: Union[str, Sequence[str], None] = "c1e3a5b7d9f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("nota_recorrente") as b:
        b.add_column(sa.Column("email_assunto", sa.Text(), nullable=True))
        b.add_column(sa.Column("aviso", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nota_recorrente") as b:
        b.drop_column("aviso")
        b.drop_column("email_assunto")
