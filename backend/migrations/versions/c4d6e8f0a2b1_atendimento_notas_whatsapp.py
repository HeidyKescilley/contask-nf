"""atendimento: usuário verificado e conversa de notas no contato (emissão pelo WhatsApp)

Revision ID: c4d6e8f0a2b1
Revises: b7e9a1c3d5f8
"""
from alembic import op
import sqlalchemy as sa

revision = "c4d6e8f0a2b1"
down_revision = "b7e9a1c3d5f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("at_contato") as b:
        b.add_column(sa.Column("usuario_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("ia_conversa_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_at_contato_usuario", "usuario", ["usuario_id"], ["id"], ondelete="SET NULL")
        b.create_foreign_key("fk_at_contato_ia_conversa", "ia_conversa", ["ia_conversa_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("at_contato") as b:
        b.drop_constraint("fk_at_contato_ia_conversa", type_="foreignkey")
        b.drop_constraint("fk_at_contato_usuario", type_="foreignkey")
        b.drop_column("ia_conversa_id")
        b.drop_column("usuario_id")
