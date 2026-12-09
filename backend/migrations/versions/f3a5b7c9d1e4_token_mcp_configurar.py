"""escopo "configurar" do token MCP (cadastrar e configurar empresas emissoras)

Revision ID: f3a5b7c9d1e4
Revises: e2f4a6b8c0d2
"""
import sqlalchemy as sa
from alembic import op

revision = "f3a5b7c9d1e4"
down_revision = "e2f4a6b8c0d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("token_mcp") as b:
        b.add_column(sa.Column("configurar", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("token_mcp") as b:
        b.drop_column("configurar")
