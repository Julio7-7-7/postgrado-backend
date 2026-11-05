"""backfill anclas reglas vigentes en ediciones no historicas

Revision ID: 16ae07b29539
Revises: c8b1ce9fe04e
Create Date: 2026-11-05 15:46:48.826003

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '16ae07b29539'
down_revision: Union[str, Sequence[str], None] = 'c8b1ce9fe04e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Backfill de las 3 reglas vigentes (disposicion_horas/escala_calificacion/
    plazo_calificacion) en ediciones NO historicas que todavia no las tengan
    ancladas - misma logica que routers/academicos/programa_version_edicion.py
    usa al CREAR una edicion (match por tipo_programa + catalogo 'activo').
    Las historicas quedan afuera a proposito (son backfill de datos ya
    dictados, no se les puede exigir retroactivamente una norma nueva - mismo
    criterio que ya aplica el endpoint de creacion)."""
    op.execute("""
        UPDATE programa_version_edicion pve
        SET id_disposicion_horas = dh.id_disposicion_horas
        FROM disposicion_horas dh, programas_version pv, programas p
        WHERE pve.id_programa_version = pv.id_programa_version
          AND pv.id_programa = p.id_programa
          AND dh.id_tipo_programa = p.id_tipo_programa
          AND dh.estado = 'activo'
          AND pve.id_disposicion_horas IS NULL
          AND pve.es_historico = false
    """)
    op.execute("""
        UPDATE programa_version_edicion pve
        SET id_escala_calificacion = ec.id_escala_calificacion
        FROM escala_calificacion ec, programas_version pv, programas p
        WHERE pve.id_programa_version = pv.id_programa_version
          AND pv.id_programa = p.id_programa
          AND ec.id_tipo_programa = p.id_tipo_programa
          AND ec.estado = 'activo'
          AND pve.id_escala_calificacion IS NULL
          AND pve.es_historico = false
    """)
    op.execute("""
        UPDATE programa_version_edicion pve
        SET id_plazo_calificacion = pc.id_plazo_calificacion
        FROM plazo_calificacion pc, programas_version pv, programas p
        WHERE pve.id_programa_version = pv.id_programa_version
          AND pv.id_programa = p.id_programa
          AND pc.id_tipo_programa = p.id_tipo_programa
          AND pc.estado = 'activo'
          AND pve.id_plazo_calificacion IS NULL
          AND pve.es_historico = false
    """)


def downgrade() -> None:
    """Revierte el backfill a NULL en las ediciones no historicas (estado
    original antes de esta migracion)."""
    op.execute("""
        UPDATE programa_version_edicion
        SET id_disposicion_horas = NULL, id_escala_calificacion = NULL, id_plazo_calificacion = NULL
        WHERE es_historico = false
    """)
