"""historial precio cuota

Revision ID: 81f811c561da
Revises: 953317893dd3
Create Date: 2026-11-09 21:45:53.278403

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '81f811c561da'
down_revision: Union[str, Sequence[str], None] = '953317893dd3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        CREATE TABLE historial_precio_cuota (
            id_historial_precio_cuota SERIAL PRIMARY KEY,
            id_detalle_programa_alumno INTEGER NOT NULL REFERENCES detalle_programa_alumno(id_detalle_programa_alumno),
            id_detalle_programa_modulo INTEGER NOT NULL REFERENCES detalle_programa_modulo(id_detalle_programa_modulo),
            precio_base NUMERIC(10, 2) NOT NULL,
            descuento_aplicado NUMERIC(5, 2) NOT NULL DEFAULT 0.0,
            monto_esperado NUMERIC(10, 2) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            CONSTRAINT uq_historial_precio_cuota_dpa_dpm UNIQUE (id_detalle_programa_alumno, id_detalle_programa_modulo)
        )
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TABLE historial_precio_cuota")
