"""renombrar codigo de expedido Tarija TRJ a TJ

Revision ID: 0f4e05c92136
Revises: 8193f828f454
Create Date: 2026-10-14 08:48:25.435615

El código de `ExpedidoEnum` para Tarija era `TRJ` (no es el código real de
placa ni el uso común) — se renombra a `TJ`. Actualiza las filas existentes
de `personas.expedido` (30 al momento de esta migración).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0f4e05c92136'
down_revision: Union[str, Sequence[str], None] = '8193f828f454'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("UPDATE personas SET expedido = 'TJ' WHERE expedido = 'TRJ'")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE personas SET expedido = 'TRJ' WHERE expedido = 'TJ'")
