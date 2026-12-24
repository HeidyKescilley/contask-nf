"""WhatsApp conectado pelo sistema: código de uso único (at_vinculo) e data da conexão no contato.

Revision ID: e8f0a2b4c6d3
Revises: d5e7f9a1b3c2
"""
import sqlalchemy as sa
from alembic import op

revision = "e8f0a2b4c6d3"
down_revision = "d5e7f9a1b3c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "at_vinculo",
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("hash", sa.String(64), nullable=False),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_at_vinculo_expira_em", "at_vinculo", ["expira_em"])
    with op.batch_alter_table("at_contato") as b:
        b.add_column(sa.Column("vinculado_em", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("at_contato") as b:
        b.drop_column("vinculado_em")
    op.drop_index("ix_at_vinculo_expira_em", "at_vinculo")
    op.drop_table("at_vinculo")
