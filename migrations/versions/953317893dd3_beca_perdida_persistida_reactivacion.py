"""beca perdida persistida reactivacion

Revision ID: 953317893dd3
Revises: 176d95daa83d
Create Date: 2026-11-09 15:05:35.315079

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '953317893dd3'
down_revision: Union[str, Sequence[str], None] = '176d95daa83d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        ALTER TABLE detalle_programa_alumno
        ADD COLUMN id_tipo_descuento_perdido INTEGER REFERENCES tipos_descuento(id_tipo_descuento)
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE detalle_programa_alumno DROP COLUMN id_tipo_descuento_perdido")
