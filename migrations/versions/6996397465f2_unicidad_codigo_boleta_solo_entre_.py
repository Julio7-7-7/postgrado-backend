"""unicidad codigo_boleta solo entre confirmadas

Revision ID: 6996397465f2
Revises: 50d459e13dc9
Create Date: 2026-11-18 11:33:10.151590

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6996397465f2'
down_revision: Union[str, Sequence[str], None] = '50d459e13dc9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(
        "uq_transaccion_pago_codigo_boleta", "transaccion_pago", type_="unique"
    )
    op.create_index(
        "uq_transaccion_pago_codigo_boleta_confirmado",
        "transaccion_pago",
        ["codigo_boleta"],
        unique=True,
        postgresql_where=sa.text("estado = 'confirmado'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_transaccion_pago_codigo_boleta_confirmado", table_name="transaccion_pago")
    op.create_unique_constraint(
        "uq_transaccion_pago_codigo_boleta", "transaccion_pago", ["codigo_boleta"]
    )
