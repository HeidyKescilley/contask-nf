"""API pública: chaves, registro de chamadas, padrões por empresa, envio mensal dos XMLs e referência na nota

Revision ID: d2f4a6b8c0e2
Revises: c1e3a5b7d9f0
Create Date: 2026-11-30 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d2f4a6b8c0e2"
down_revision: Union[str, Sequence[str], None] = "c1e3a5b7d9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chave_api",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nome", sa.String(80), nullable=False),
        sa.Column("prefixo", sa.String(20), nullable=False),
        sa.Column("hash", sa.String(64), nullable=False, unique=True),
        sa.Column("ambiente", sa.String(12), nullable=False, server_default="producao"),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE")),
        sa.Column("criado_por_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ultimo_uso_em", sa.DateTime(timezone=True)),
        sa.Column("revogada_em", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_chave_api_escritorio_id", "chave_api", ["escritorio_id"])
    op.create_table(
        "api_requisicao",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chave_id", sa.Integer(), sa.ForeignKey("chave_api.id", ondelete="SET NULL")),
        sa.Column("metodo", sa.String(8), nullable=False),
        sa.Column("caminho", sa.String(200), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("duracao_ms", sa.Integer(), nullable=False),
        sa.Column("nota_id", sa.Integer(), sa.ForeignKey("nota_emitida.id", ondelete="SET NULL")),
        sa.Column("erro", sa.Text()),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_api_requisicao_escritorio_criado", "api_requisicao", ["escritorio_id", "criado_em"])
    op.create_table(
        "api_empresa",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("servico_id", sa.Integer(), sa.ForeignKey("servico_emissor.id", ondelete="SET NULL")),
        sa.Column("enviar_email", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "envio_mensal",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("para", sa.Text(), nullable=False),
        sa.Column("ultimo_mes", sa.String(7)),
        sa.Column("tentativas", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tentativa_mes", sa.String(7)),
        sa.Column("ultimo_erro", sa.Text()),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "envio_mensal_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresa.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mes", sa.String(7), nullable=False),
        sa.Column("para", sa.Text(), nullable=False),
        sa.Column("notas", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("situacao", sa.String(10), nullable=False),
        sa.Column("erro", sa.Text()),
        sa.Column("automatico", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="SET NULL")),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_envio_mensal_log_empresa_id", "envio_mensal_log", ["empresa_id"])
    with op.batch_alter_table("nota_emitida") as b:
        b.add_column(sa.Column("chave_api_id", sa.Integer()))
        b.add_column(sa.Column("referencia", sa.String(60)))
        b.create_foreign_key("fk_nota_emitida_chave_api", "chave_api", ["chave_api_id"], ["id"], ondelete="SET NULL")
        b.create_unique_constraint("uq_nota_emitida_empresa_referencia", ["empresa_id", "referencia"])


def downgrade() -> None:
    with op.batch_alter_table("nota_emitida") as b:
        b.drop_constraint("uq_nota_emitida_empresa_referencia", type_="unique")
        b.drop_constraint("fk_nota_emitida_chave_api", type_="foreignkey")
        b.drop_column("referencia")
        b.drop_column("chave_api_id")
    op.drop_table("envio_mensal_log")
    op.drop_table("envio_mensal")
    op.drop_table("api_empresa")
    op.drop_table("api_requisicao")
    op.drop_table("chave_api")
