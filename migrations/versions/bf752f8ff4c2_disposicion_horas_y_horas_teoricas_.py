"""disposicion horas y horas teoricas practicas en modulo

Revision ID: bf752f8ff4c2
Revises: b2c4d6e8f0a1
Create Date: 2026-09-19 03:38:23.563872

Nueva tabla `disposicion_horas`: configuración de conversión horas -> créditos
vigente para un tipo de programa (minutos por hora académica, horas
académicas por crédito, mínimo de horas académicas exigido). Nunca se edita
una fila existente — un cambio de norma se registra creando una fila nueva,
que queda como la única "activo" para ese tipo de programa (índice único
parcial `uq_disposicion_horas_vigente`, mismo mecanismo que ya usa
`uq_contratacion_vigente` en `contratacion_docente`).

`modulos` gana `horas_teoricas`/`horas_practicas` (las horas reloj que carga
el usuario); `horas_academicas`/`creditos` pasan a calcularse en el backend a
partir de ellas y de la disposición de horas activa, en vez de tipearse a
mano. Los módulos ya existentes no tienen esa separación teórica/práctica
real, así que se backfillean con `horas_teoricas = horas_academicas` y
`horas_practicas = 0` solo para poder dejar las columnas NOT NULL — son
valores de arranque, no datos reales, y no se recalculan los créditos
existentes retroactivamente.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bf752f8ff4c2'
down_revision: Union[str, Sequence[str], None] = 'b2c4d6e8f0a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "disposicion_horas",
        sa.Column("id_disposicion_horas", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("minutos_por_hora_academica", sa.Integer(), nullable=False),
        sa.Column("horas_academicas_por_credito", sa.Numeric(5, 2), nullable=False),
        sa.Column("horas_academicas_minimas", sa.Integer(), nullable=True),
        sa.Column("motivo", sa.String(300), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="activo"),
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_disposicion_horas_estado"),
        sa.CheckConstraint("minutos_por_hora_academica > 0", name="ck_disposicion_horas_minutos_positivo"),
        sa.CheckConstraint("horas_academicas_por_credito > 0", name="ck_disposicion_horas_credito_positivo"),
    )
    op.create_index(
        "uq_disposicion_horas_vigente",
        "disposicion_horas",
        ["id_tipo_programa"],
        unique=True,
        postgresql_where=sa.text("estado = 'activo'"),
    )

    op.add_column("modulos", sa.Column("horas_teoricas", sa.Integer(), nullable=True))
    op.add_column("modulos", sa.Column("horas_practicas", sa.Integer(), nullable=True))
    op.execute("UPDATE modulos SET horas_teoricas = horas_academicas, horas_practicas = 0 WHERE horas_teoricas IS NULL")
    op.alter_column("modulos", "horas_teoricas", nullable=False)
    op.alter_column("modulos", "horas_practicas", nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("modulos", "horas_practicas")
    op.drop_column("modulos", "horas_teoricas")
    op.drop_index("uq_disposicion_horas_vigente", table_name="disposicion_horas")
    op.drop_table("disposicion_horas")
