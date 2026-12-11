"""Nome curto do serviço cadastrado (para escolher numa lista, na API e no assistente).

Revision ID: c3e5a7b9d1f2
Revises: b2d4f6a8c0e1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3e5a7b9d1f2"
down_revision: Union[str, Sequence[str], None] = "b2d4f6a8c0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("servico_emissor") as t:
        t.add_column(sa.Column("nome", sa.String(80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("servico_emissor") as t:
        t.drop_column("nome")
