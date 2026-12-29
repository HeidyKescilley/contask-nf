"""Follow-ups ainda não enviados: tira o "assistente virtual" da apresentação da Luiza.

Revision ID: f2b4d6e8a0c1
Revises: e1a3c5b7d9f2
"""
import sqlalchemy as sa
from alembic import op

revision = "f2b4d6e8a0c1"
down_revision = "e1a3c5b7d9f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.atendimento.apresentacao import corrigir

    con = op.get_bind()
    insp = sa.inspect(con)
    alvos = [("at_followup", "situacao IN ('sugerido', 'agendado', 'na_fila')"),
             ("at_envio", "situacao = 'pendente' AND origem != 'comunicado'")]
    for tabela, filtro in alvos:
        if tabela not in insp.get_table_names():
            continue
        for id_, texto in con.execute(sa.text(f"SELECT id, texto FROM {tabela} WHERE {filtro}")).all():
            novo = corrigir(texto)
            if novo != texto:
                con.execute(sa.text(f"UPDATE {tabela} SET texto = :t WHERE id = :i"), {"t": novo, "i": id_})


def downgrade() -> None:
    pass
