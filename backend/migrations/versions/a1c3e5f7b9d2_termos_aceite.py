"""termos de uso e contrato: versões e aceites

Revision ID: a1c3e5f7b9d2
Revises: f3a5b7c9d1e4
Create Date: 2026-12-11 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a1c3e5f7b9d2"
down_revision: Union[str, Sequence[str], None] = "f3a5b7c9d1e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "termo_versao",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("numero", sa.Integer(), nullable=False, unique=True),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("resumo", sa.Text(), nullable=True),
        sa.Column("termos", sa.Text(), nullable=False),
        sa.Column("contrato", sa.Text(), nullable=False),
        sa.Column("hash", sa.String(64), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("publicado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publicado_por_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_termo_versao_publicado_em", "termo_versao", ["publicado_em"])
    op.create_table(
        "aceite_termo",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("versao_id", sa.Integer(), sa.ForeignKey("termo_versao.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="SET NULL"), nullable=True),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("hash", sa.String(64), nullable=False),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("navegador", sa.String(300), nullable=True),
        sa.Column("origem", sa.String(10), nullable=False),
        sa.Column("aceito_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("versao_id", "usuario_id", name="uq_aceite_versao_usuario"),
    )
    for c in ("versao_id", "usuario_id", "escritorio_id"):
        op.create_index(f"ix_aceite_termo_{c}", "aceite_termo", [c])


def downgrade() -> None:
    op.drop_table("aceite_termo")
    op.drop_table("termo_versao")
