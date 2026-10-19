"""reconciliar postulantes con documentacion 100% aceptada a inscrito

Revision ID: d1b214cb937b
Revises: ac2a4be7de0c
Create Date: 2026-10-19 03:18:56.201348

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd1b214cb937b'
down_revision: Union[str, Sequence[str], None] = 'ac2a4be7de0c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Promueve a 'inscrito' los postulantes cuyos documentos obligatorios
    ya están 100% aceptados. En el flujo normal esto lo hace
    verificar_inscripcion_automatica() (routers/inscripciones/documentos.py)
    apenas se aprueba el último documento pendiente — pero 3 registros
    reales quedaron con control_documentacion en estado 'aceptado' sin
    revisado_por_id_usuario, es decir, cargados directo por SQL (seed/demo)
    sin pasar por la API, así que esa función nunca se disparó para ellos."""
    op.execute("""
        UPDATE detalle_programa_alumno dpa
        SET estado = 'inscrito'
        WHERE dpa.estado = 'postulante'
          AND EXISTS (
              SELECT 1 FROM control_documentacion cd
              WHERE cd.id_detalle_programa_alumno = dpa.id_detalle_programa_alumno
                AND cd.obligatorio = true
          )
          AND NOT EXISTS (
              SELECT 1 FROM control_documentacion cd
              WHERE cd.id_detalle_programa_alumno = dpa.id_detalle_programa_alumno
                AND cd.obligatorio = true
                AND cd.estado != 'aceptado'
          )
    """)


def downgrade() -> None:
    """No reversible: tras el upgrade no se puede distinguir una fila que ya
    era 'inscrito' legítimamente de una que este fix promovió."""
    pass
