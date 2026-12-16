"""links rastreados (link curto com UTM e contagem de cliques) e utm_content nas visitas

Revision ID: e5a7c9d1f3b6
Revises: d4f6b8c0e2a5
Create Date: 2026-12-16 19:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e5a7c9d1f3b6"
down_revision: Union[str, Sequence[str], None] = "d4f6b8c0e2a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "link_rastreado",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("codigo", sa.String(40), nullable=False, unique=True),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("destino", sa.String(300), nullable=False),
        sa.Column("origem", sa.String(40), nullable=False),
        sa.Column("meio", sa.String(40), nullable=False),
        sa.Column("campanha", sa.String(60), nullable=False),
        sa.Column("observacao", sa.String(300), nullable=True),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("criado_por_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_table(
        "link_clique",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("link_id", sa.Integer(), sa.ForeignKey("link_rastreado.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dia", sa.Date(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dispositivo", sa.String(12), nullable=False),
        sa.Column("referencia", sa.String(120), nullable=True),
        sa.Column("visitante", sa.String(16), nullable=False),
    )
    op.create_index("ix_link_clique_link_id", "link_clique", ["link_id"])
    op.create_index("ix_link_clique_dia", "link_clique", ["dia"])
    with op.batch_alter_table("visita") as t:
        t.add_column(sa.Column("conteudo", sa.String(60), nullable=True))
    op.create_index("ix_visita_conteudo", "visita", ["conteudo"])


def downgrade() -> None:
    op.drop_index("ix_visita_conteudo", "visita")
    with op.batch_alter_table("visita") as t:
        t.drop_column("conteudo")
    op.drop_index("ix_link_clique_dia", "link_clique")
    op.drop_index("ix_link_clique_link_id", "link_clique")
    op.drop_table("link_clique")
    op.drop_table("link_rastreado")
