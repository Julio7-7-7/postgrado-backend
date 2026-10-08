"""disposicion horas: creditos_minimos y dias_minimos_modulo obligatorios

Los parámetros de disposición de horas son un conjunto que depende entre sí
(créditos salen de horas, calendario depende de créditos y horas) — dejan de
ser opcionales, solo `motivo` sigue siéndolo. Se agrega `dias_minimos_modulo`
(piso de días corridos de calendario de un módulo, antes un
DURACION_MINIMA_DIAS=30 global hardcodeado en detalle_programa_modulo.py,
ahora configurable por tipo de programa). Las filas existentes se completan
con valores de respaldo (1 crédito / 30 días, el mismo piso global que regía
antes) — no hay módulos reales cargados todavía en producción, así que esto
no reinterpreta datos de negocio, solo habilita el NOT NULL.

Revision ID: c2ea272b8a08
Revises: b9f5a5fff4e7
Create Date: 2026-10-08 15:13:14.034307

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c2ea272b8a08'
down_revision: Union[str, Sequence[str], None] = 'b9f5a5fff4e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("disposicion_horas", sa.Column("dias_minimos_modulo", sa.Integer(), nullable=True))
    op.execute("UPDATE disposicion_horas SET dias_minimos_modulo = 30 WHERE dias_minimos_modulo IS NULL")
    op.execute("UPDATE disposicion_horas SET creditos_minimos = 1 WHERE creditos_minimos IS NULL")

    op.alter_column("disposicion_horas", "dias_minimos_modulo", nullable=False)
    op.alter_column("disposicion_horas", "creditos_minimos", nullable=False)

    op.drop_constraint("ck_disposicion_horas_creditos_minimos_positivo", "disposicion_horas", type_="check")
    op.create_check_constraint(
        "ck_disposicion_horas_creditos_minimos_positivo",
        "disposicion_horas",
        "creditos_minimos > 0",
    )
    op.create_check_constraint(
        "ck_disposicion_horas_dias_minimos_positivo",
        "disposicion_horas",
        "dias_minimos_modulo > 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_disposicion_horas_dias_minimos_positivo", "disposicion_horas", type_="check")
    op.drop_constraint("ck_disposicion_horas_creditos_minimos_positivo", "disposicion_horas", type_="check")
    op.create_check_constraint(
        "ck_disposicion_horas_creditos_minimos_positivo",
        "disposicion_horas",
        "creditos_minimos IS NULL OR creditos_minimos > 0",
    )

    op.alter_column("disposicion_horas", "creditos_minimos", nullable=True)
    op.drop_column("disposicion_horas", "dias_minimos_modulo")
