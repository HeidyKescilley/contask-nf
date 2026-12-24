"""atendimento: playbook comercial (qualificação, etapas, agenda .ics, escritório grande); recorrente pelo WhatsApp

Revision ID: d5e7f9a1b3c2
Revises: c4d6e8f0a2b1
"""
from alembic import op
import sqlalchemy as sa

revision = "d5e7f9a1b3c2"
down_revision = "c4d6e8f0a2b1"
branch_labels = None
depends_on = None

CAMPOS = [("perfil", sa.String(12)), ("porte", sa.String(120)), ("rotina", sa.String(300)), ("volume_mes", sa.Integer()),
          ("dor", sa.String(300)), ("municipio", sa.String(120)), ("como_conheceu", sa.String(120)),
          ("motivo_perda", sa.String(200))]


def upgrade() -> None:
    with op.batch_alter_table("at_contato") as b:
        for nome, tipo in CAMPOS:
            b.add_column(sa.Column(nome, tipo, nullable=True))
    with op.batch_alter_table("at_config") as b:
        b.add_column(sa.Column("agenda_token_cifrado", sa.Text(), nullable=True))
        b.add_column(sa.Column("escritorio_grande", sa.Integer(), nullable=False, server_default="50"))
    with op.batch_alter_table("nota_recorrente") as b:
        b.add_column(sa.Column("whatsapp_enviar", sa.Boolean(), nullable=False, server_default="0"))
        b.add_column(sa.Column("whatsapp_para", sa.String(30), nullable=True))
    # etapas antigas para as do playbook; retomada D+1, D+3, D+7
    op.execute("UPDATE at_contato SET etapa = 'qualificado' WHERE etapa = 'interessado'")
    op.execute("UPDATE at_contato SET etapa = 'convidado' WHERE etapa = 'negociando'")
    op.execute("UPDATE at_config SET followup_dias = 1 WHERE followup_dias = 2")


def downgrade() -> None:
    op.execute("UPDATE at_contato SET etapa = 'interessado' WHERE etapa = 'qualificado'")
    op.execute("UPDATE at_contato SET etapa = 'negociando' WHERE etapa IN ('convidado', 'ativado')")
    op.execute("UPDATE at_contato SET etapa = 'perdido' WHERE etapa = 'frio'")
    with op.batch_alter_table("nota_recorrente") as b:
        b.drop_column("whatsapp_para")
        b.drop_column("whatsapp_enviar")
    with op.batch_alter_table("at_config") as b:
        b.drop_column("escritorio_grande")
        b.drop_column("agenda_token_cifrado")
    with op.batch_alter_table("at_contato") as b:
        for nome, _ in reversed(CAMPOS):
            b.drop_column(nome)
