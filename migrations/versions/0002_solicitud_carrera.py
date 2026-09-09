"""solicitud_incorporacion.id_carrera (carrera de origen del estudiante)

Revision ID: 0002_solicitud_carrera
Revises: 0001_schema_base
Create Date: 2026-09-09

La carrera de origen que elige el estudiante al solicitar incorporación
(obligatoria en Educación Continua) se guarda en la solicitud para que el
Director la vea prefijada al revisar. La incorporación es un movimiento del
alumno: el DPA destino se crea al aprobar (con `id_carrera`), y esta columna
conserva la elección del estudiante hasta entonces.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002_solicitud_carrera"
down_revision: Union[str, Sequence[str], None] = "0001_schema_base"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "solicitud_incorporacion",
        sa.Column("id_carrera", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_solicitud_incorporacion_carrera",
        "solicitud_incorporacion",
        "carreras",
        ["id_carrera"],
        ["id_carrera"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "fk_solicitud_incorporacion_carrera",
        "solicitud_incorporacion",
        type_="foreignkey",
    )
    op.drop_column("solicitud_incorporacion", "id_carrera")