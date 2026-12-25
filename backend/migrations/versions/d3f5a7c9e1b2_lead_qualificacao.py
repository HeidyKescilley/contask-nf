"""Pesquisa do teste grátis (tabela pesquisa_teste) e, no lead, o identificador do clique do anúncio (gclid/fbclid) e respostas da segunda etapa do formulário do teste.

Também passa os links rastreados do endereço antigo do teste (/30-dias-gratis/) para o novo (/teste-gratis/).

Revision ID: d3f5a7c9e1b2
Revises: c2e4a6b8d0f1
"""
import sqlalchemy as sa
from alembic import op

revision = "d3f5a7c9e1b2"
down_revision = "c2e4a6b8d0f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("lead") as t:
        t.add_column(sa.Column("clique", sa.String(300), nullable=True))
        t.add_column(sa.Column("qualificacao", sa.JSON(), nullable=True))
        t.add_column(sa.Column("qualificacao_chave", sa.String(64), nullable=True))
    with op.batch_alter_table("at_config") as t:
        t.add_column(sa.Column("base_extra", sa.Text()))
    with op.batch_alter_table("at_comunicado") as t:
        t.add_column(sa.Column("midia_nome", sa.String(160)))
        t.add_column(sa.Column("midia_tipo", sa.String(80)))
    op.create_table(
        "pesquisa_teste",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("escritorio_id", sa.Integer(), sa.ForeignKey("escritorio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False),
        sa.Column("momento", sa.DateTime(timezone=True), nullable=False),
        sa.Column("adiada", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("nps", sa.Integer()), sa.Column("facilidade", sa.Integer()), sa.Column("gostou", sa.JSON()),
        sa.Column("dificuldade", sa.Text()), sa.Column("melhorias", sa.Text()), sa.Column("nova_funcao", sa.Text()),
        sa.Column("pretende", sa.String(10)), sa.Column("motivo", sa.String(20)), sa.Column("desconto", sa.String(12)),
    )
    op.create_index("ix_pesquisa_teste_escritorio_id", "pesquisa_teste", ["escritorio_id"])
    op.create_index("ix_pesquisa_teste_usuario_id", "pesquisa_teste", ["usuario_id"])
    op.execute("UPDATE link_rastreado SET destino = REPLACE(destino, '/30-dias-gratis/', '/teste-gratis/') "
               "WHERE destino LIKE '%/30-dias-gratis/%'")


def downgrade() -> None:
    op.drop_table("pesquisa_teste")
    with op.batch_alter_table("at_config") as t:
        t.drop_column("base_extra")
    with op.batch_alter_table("at_comunicado") as t:
        t.drop_column("midia_tipo")
        t.drop_column("midia_nome")
    with op.batch_alter_table("lead") as t:
        t.drop_column("qualificacao_chave")
        t.drop_column("qualificacao")
        t.drop_column("clique")
