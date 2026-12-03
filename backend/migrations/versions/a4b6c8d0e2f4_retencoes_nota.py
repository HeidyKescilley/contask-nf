"""retenções da nota (PIS, COFINS, CSLL, IRRF, INSS e ISS retidos)

Revision ID: a4b6c8d0e2f4
Revises: e3a5c7e9f1b3
"""
import sqlalchemy as sa
from alembic import op

revision = "a4b6c8d0e2f4"
down_revision = "e3a5c7e9f1b3"
branch_labels = None
depends_on = None

COLUNAS = ("ret_pis", "ret_cofins", "ret_csll", "ret_irrf", "ret_cp", "ret_iss")


def upgrade() -> None:
    # As notas já gravadas ficam nulas e são relidas do XML em segundo plano (app/fiscal/retencoes_antigas.py).
    with op.batch_alter_table("nota") as b:
        for c in COLUNAS:
            b.add_column(sa.Column(c, sa.Numeric(15, 2), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nota") as b:
        for c in COLUNAS:
            b.drop_column(c)
