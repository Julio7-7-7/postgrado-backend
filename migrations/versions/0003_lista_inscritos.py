"""lista de inscritos: columnas extension global, numero titulo y form descuento

Revision ID: 0003_lista_inscritos
Revises: d3f7a1b2c4e5
Create Date: 2026-09-14

Para la nueva lista de inscritos generada por matriculación se agregan:
- `alumnos.extension` y `administrativos.extension`: lugar de expedición del CI
  (exp edición global para cualquier persona, misma semántica de docentes).
- `detalle_programa_alumno.numero_titulo_provision`: número de título de
  provisión nacional, solo para inscripciones de profesionales.
- `detalle_programa_alumno.numero_formulario_descuento`: número de formulario
  de descuento, capturado en control de documentación (opcional, cualquier
  beneficio o modalidad).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0003_lista_inscritos"
down_revision: Union[str, Sequence[str], None] = "d3f7a1b2c4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("alumnos", sa.Column("extension", sa.String(length=5), nullable=True))
    op.add_column("administrativos", sa.Column("extension", sa.String(length=5), nullable=True))
    op.add_column(
        "detalle_programa_alumno",
        sa.Column("numero_titulo_provision", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "detalle_programa_alumno",
        sa.Column("numero_formulario_descuento", sa.String(length=50), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("detalle_programa_alumno", "numero_formulario_descuento")
    op.drop_column("detalle_programa_alumno", "numero_titulo_provision")
    op.drop_column("administrativos", "extension")
    op.drop_column("alumnos", "extension")