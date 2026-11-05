"""eliminar obligatorio de control_documentacion

Revision ID: 15887af3022a
Revises: a3920f1be9fc
Create Date: 2026-11-04 08:36:51.637611

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '15887af3022a'
down_revision: Union[str, Sequence[str], None] = 'a3920f1be9fc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Todo requisito configurado es obligatorio por definición — no existe el
    concepto de requisito opcional. El flag ya no tiene ningún efecto (ver
    detalle_alumno.py: _reconciliar_requisitos/limpiar_control_descuento ahora
    eliminan la fila en vez de marcarla no-obligatoria)."""
    op.execute("ALTER TABLE control_documentacion DROP COLUMN obligatorio")


def downgrade() -> None:
    op.execute("ALTER TABLE control_documentacion ADD COLUMN obligatorio BOOLEAN NOT NULL DEFAULT true")
