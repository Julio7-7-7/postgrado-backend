"""codigo_boleta unico en transaccion_pago

Revision ID: 8bea3ba34881
Revises: a7ad0fb3acc6
Create Date: 2026-10-23 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '8bea3ba34881'
down_revision: Union[str, Sequence[str], None] = 'a7ad0fb3acc6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_unique_constraint(
        "uq_transaccion_pago_codigo_boleta", "transaccion_pago", ["codigo_boleta"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "uq_transaccion_pago_codigo_boleta", "transaccion_pago", type_="unique"
    )
