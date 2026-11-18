"""codigo_boleta unico en transaccion_pago

Revision ID: 8bea3ba34881
Revises: a7ad0fb3acc6
Create Date: 2026-10-23 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8bea3ba34881'
down_revision: Union[str, Sequence[str], None] = 'a7ad0fb3acc6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Indice unico parcial (solo entre transacciones 'confirmado'), no una UNIQUE
    # constraint plana: una transaccion anulada no debe reservar el numero de
    # boleta para siempre (se corrigio un error de digitacion, no un cobro real
    # duplicado).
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
