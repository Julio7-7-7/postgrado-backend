"""origen control_documentacion + confirmacion inscripcion/beca

Revision ID: a3920f1be9fc
Revises: e3a4dcd26f4e
Create Date: 2026-11-03 11:53:20.388620

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3920f1be9fc'
down_revision: Union[str, Sequence[str], None] = 'e3a4dcd26f4e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TABLE control_documentacion ADD COLUMN origen VARCHAR(20) NOT NULL DEFAULT 'inscripcion'")

    op.execute("ALTER TABLE control_documentacion DROP CONSTRAINT IF EXISTS uq_control_documentacion_dpa_requisito")
    op.execute("""
        ALTER TABLE control_documentacion
        ADD CONSTRAINT uq_control_documentacion_dpa_requisito
        UNIQUE (id_detalle_programa_alumno, id_requisito, origen)
    """)

    # Backfill explícito: duplicar como origen='beca' las filas que correspondan a un
    # requisito exigido por el tipo_descuento del alumno, respetando la misma regla
    # "no retroactiva" que ya usa _docs_beca_pendientes en ordenes.py (un requisito
    # vinculado a la beca después de la fecha_inscripcion del alumno no le aplicaba).
    op.execute("""
        INSERT INTO control_documentacion (
            id_detalle_programa_alumno, id_requisito, url_documento, obligatorio,
            estado, fecha_entrega, fecha_revision, observaciones,
            revisado_por_id_usuario, origen, created_at, updated_at
        )
        SELECT
            cd.id_detalle_programa_alumno, cd.id_requisito, cd.url_documento, cd.obligatorio,
            cd.estado, cd.fecha_entrega, cd.fecha_revision, cd.observaciones,
            cd.revisado_por_id_usuario, 'beca', now(), now()
        FROM control_documentacion cd
        JOIN detalle_programa_alumno dpa
            ON dpa.id_detalle_programa_alumno = cd.id_detalle_programa_alumno
        JOIN tipo_descuento_requisito tdr
            ON tdr.id_tipo_descuento = dpa.id_tipo_descuento
            AND tdr.id_requisito = cd.id_requisito
        WHERE dpa.id_tipo_descuento IS NOT NULL
          AND cd.origen = 'inscripcion'
          AND (dpa.fecha_inscripcion IS NULL OR tdr.created_at::date <= dpa.fecha_inscripcion)
    """)

    op.execute("""
        ALTER TABLE detalle_programa_alumno
        ADD COLUMN inscripcion_confirmada BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN beca_confirmada BOOLEAN NOT NULL DEFAULT false
    """)

    # Sin este backfill, todos los alumnos ya inscritos bajo el auto-pase viejo
    # quedarían con inscripcion_confirmada=False para siempre (el endpoint /confirmar
    # solo acepta estado='postulante'), bloqueando el cobro de toda la base activa.
    op.execute("UPDATE detalle_programa_alumno SET inscripcion_confirmada = true WHERE estado != 'postulante'")
    op.execute("""
        UPDATE detalle_programa_alumno
        SET beca_confirmada = true
        WHERE estado != 'postulante' AND id_tipo_descuento IS NOT NULL
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE detalle_programa_alumno DROP COLUMN beca_confirmada")
    op.execute("ALTER TABLE detalle_programa_alumno DROP COLUMN inscripcion_confirmada")
    op.execute("DELETE FROM control_documentacion WHERE origen = 'beca'")
    op.execute("ALTER TABLE control_documentacion DROP CONSTRAINT IF EXISTS uq_control_documentacion_dpa_requisito")
    op.execute("""
        ALTER TABLE control_documentacion
        ADD CONSTRAINT uq_control_documentacion_dpa_requisito
        UNIQUE (id_detalle_programa_alumno, id_requisito)
    """)
    op.execute("ALTER TABLE control_documentacion DROP COLUMN origen")
