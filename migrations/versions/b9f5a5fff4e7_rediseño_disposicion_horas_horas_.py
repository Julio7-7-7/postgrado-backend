"""rediseño disposicion horas: horas totales por credito, creditos minimos

Elimina la conversión horas-reloj -> horas-académicas (minutos_por_hora_academica):
toda hora cargada ya es "académica" directamente, según cómo lo maneja la
escuela de postgrado en su propia planilla. horas_academicas_por_credito pasa
a horas_totales_por_credito (créditos = horas_academicas + horas_practicas,
división entera, nunca se redondea para arriba). Se elimina el piso por
módulo (horas_academicas_minimas) — el piso emergente de no alcanzar ni 1
crédito completo ya lo garantiza la propia fórmula. Se agrega creditos_minimos
(opcional): suma mínima de créditos que debe tener una versión completa para
poder lanzar una edición.

En modulos: horas_academicas (la columna vieja, calculada desde horas reloj)
se elimina; horas_teoricas se renombra a horas_academicas (ahora es el input
directo del usuario). horas_practicas no cambia.

Revision ID: b9f5a5fff4e7
Revises: 26a66e4a8108
Create Date: 2026-10-08 13:52:34.888310

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b9f5a5fff4e7'
down_revision: Union[str, Sequence[str], None] = '26a66e4a8108'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # disposicion_horas
    op.drop_constraint("ck_disposicion_horas_minutos_positivo", "disposicion_horas", type_="check")
    op.drop_constraint("ck_disposicion_horas_credito_positivo", "disposicion_horas", type_="check")
    op.drop_column("disposicion_horas", "minutos_por_hora_academica")
    op.drop_column("disposicion_horas", "horas_academicas_minimas")
    op.alter_column(
        "disposicion_horas",
        "horas_academicas_por_credito",
        new_column_name="horas_totales_por_credito",
    )
    op.add_column("disposicion_horas", sa.Column("creditos_minimos", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_disposicion_horas_credito_positivo",
        "disposicion_horas",
        "horas_totales_por_credito > 0",
    )
    op.create_check_constraint(
        "ck_disposicion_horas_creditos_minimos_positivo",
        "disposicion_horas",
        "creditos_minimos IS NULL OR creditos_minimos > 0",
    )

    # modulos
    op.drop_column("modulos", "horas_academicas")
    op.alter_column(
        "modulos",
        "horas_teoricas",
        new_column_name="horas_academicas",
    )


def downgrade() -> None:
    # modulos
    op.alter_column(
        "modulos",
        "horas_academicas",
        new_column_name="horas_teoricas",
    )
    op.add_column("modulos", sa.Column("horas_academicas", sa.Integer(), nullable=True))
    op.execute("UPDATE modulos SET horas_academicas = horas_teoricas")
    op.alter_column("modulos", "horas_academicas", nullable=False)

    # disposicion_horas
    op.drop_constraint("ck_disposicion_horas_creditos_minimos_positivo", "disposicion_horas", type_="check")
    op.drop_constraint("ck_disposicion_horas_credito_positivo", "disposicion_horas", type_="check")
    op.drop_column("disposicion_horas", "creditos_minimos")
    op.alter_column(
        "disposicion_horas",
        "horas_totales_por_credito",
        new_column_name="horas_academicas_por_credito",
    )
    op.add_column("disposicion_horas", sa.Column("horas_academicas_minimas", sa.Integer(), nullable=True))
    op.add_column("disposicion_horas", sa.Column("minutos_por_hora_academica", sa.Integer(), nullable=True))
    op.execute("UPDATE disposicion_horas SET minutos_por_hora_academica = 45")
    op.alter_column("disposicion_horas", "minutos_por_hora_academica", nullable=False)
    op.create_check_constraint(
        "ck_disposicion_horas_minutos_positivo",
        "disposicion_horas",
        "minutos_por_hora_academica > 0",
    )
    op.create_check_constraint(
        "ck_disposicion_horas_credito_positivo",
        "disposicion_horas",
        "horas_academicas_por_credito > 0",
    )
