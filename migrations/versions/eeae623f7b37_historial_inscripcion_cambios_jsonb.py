"""historial_inscripcion cambios jsonb

Revision ID: eeae623f7b37
Revises: 0002_solicitud_carrera
Create Date: 2026-09-11 21:14:43.606083

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision: str = 'eeae623f7b37'
down_revision: Union[str, Sequence[str], None] = '0002_solicitud_carrera'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    conn = op.get_bind()
    conn.execute(sa.text(
        "ALTER TABLE historial_inscripcion "
        "ADD COLUMN IF NOT EXISTS cambios JSONB"
    ))
    conn.execute(sa.text(
        "ALTER TABLE historial_inscripcion "
        "ADD COLUMN IF NOT EXISTS id_usuario INT REFERENCES usuarios(id_usuario)"
    ))


def downgrade() -> None:
    """Downgrade schema."""
    conn = op.get_bind()
    conn.execute(sa.text(
        "ALTER TABLE historial_inscripcion DROP COLUMN IF EXISTS id_usuario"
    ))
    conn.execute(sa.text(
        "ALTER TABLE historial_inscripcion DROP COLUMN IF EXISTS cambios"
    ))
