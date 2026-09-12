"""revisado_por_in_control_documentacion_contratacion_solicitud_y_cobrado_por_en_transaccion_pago

Revision ID: 6c666ac881bd
Revises: eeae623f7b37
Create Date: 2026-09-12 07:12:47.842056

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6c666ac881bd'
down_revision: Union[str, Sequence[str], None] = 'eeae623f7b37'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    conn = op.get_bind()

    # control_documentacion
    conn.execute(sa.text(
        "ALTER TABLE control_documentacion "
        "ADD COLUMN IF NOT EXISTS revisado_por_id_usuario INTEGER "
        "REFERENCES usuarios(id_usuario)"
    ))

    # solicitud
    conn.execute(sa.text(
        "ALTER TABLE solicitud "
        "ADD COLUMN IF NOT EXISTS revisado_por_id_usuario INTEGER "
        "REFERENCES usuarios(id_usuario)"
    ))
    conn.execute(sa.text(
        "ALTER TABLE solicitud "
        "ADD COLUMN IF NOT EXISTS fecha_revision TIMESTAMP"
    ))

    # control_documentacion_contratacion
    conn.execute(sa.text(
        "ALTER TABLE control_documentacion_contratacion "
        "ADD COLUMN IF NOT EXISTS revisado_por_id_usuario INTEGER "
        "REFERENCES usuarios(id_usuario)"
    ))
    conn.execute(sa.text(
        "ALTER TABLE control_documentacion_contratacion "
        "ADD COLUMN IF NOT EXISTS fecha_revision DATE NOT NULL DEFAULT CURRENT_DATE"
    ))

    # transaccion_pago
    conn.execute(sa.text(
        "ALTER TABLE transaccion_pago "
        "ADD COLUMN IF NOT EXISTS cobrado_por_id_usuario INTEGER "
        "REFERENCES usuarios(id_usuario)"
    ))


def downgrade() -> None:
    """Downgrade schema."""
    conn = op.get_bind()
    conn.execute(sa.text(
        "ALTER TABLE transaccion_pago DROP COLUMN IF EXISTS cobrado_por_id_usuario"
    ))
    conn.execute(sa.text(
        "ALTER TABLE control_documentacion_contratacion DROP COLUMN IF EXISTS fecha_revision"
    ))
    conn.execute(sa.text(
        "ALTER TABLE control_documentacion_contratacion DROP COLUMN IF EXISTS revisado_por_id_usuario"
    ))
    conn.execute(sa.text(
        "ALTER TABLE solicitud DROP COLUMN IF EXISTS fecha_revision"
    ))
    conn.execute(sa.text(
        "ALTER TABLE solicitud DROP COLUMN IF EXISTS revisado_por_id_usuario"
    ))
    conn.execute(sa.text(
        "ALTER TABLE control_documentacion DROP COLUMN IF EXISTS revisado_por_id_usuario"
    ))
