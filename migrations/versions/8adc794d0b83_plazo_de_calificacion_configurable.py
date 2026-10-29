"""plazo de calificacion configurable

Revision ID: 8adc794d0b83
Revises: 8bea3ba34881
Create Date: 2026-10-27 09:39:38.770753

Nueva tabla `plazo_calificacion`: plazo (en días hábiles) para subir notas
tras el cierre de un módulo, configurable por tipo de programa. Reemplaza el
`5` hardcodeado en `routers/academicos/detalle_programa_modulo.py` —
mismo patrón que `disposicion_horas`/`escala_calificacion`: nunca se edita
una fila existente, un cambio de plazo crea una fila nueva que queda como la
única "activo" (índice único parcial `uq_plazo_calificacion_vigente`).

`programa_version_edicion` gana `id_plazo_calificacion`, anclado al crear la
edición (no histórica) al plazo vigente del tipo de programa en ese momento
— igual que ya se hace con disposición de horas y escala de calificación,
para que un cambio de norma no afecte retroactivamente a ediciones en curso.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8adc794d0b83'
down_revision: Union[str, Sequence[str], None] = '8bea3ba34881'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "plazo_calificacion",
        sa.Column("id_plazo_calificacion", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("dias_habiles_plazo", sa.SmallInteger(), nullable=False),
        sa.Column("motivo", sa.String(300), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="activo"),
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("desactivado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("vigencia_fin", sa.DateTime(), nullable=True),
        sa.CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plazo_calificacion_estado"),
        sa.CheckConstraint("dias_habiles_plazo > 0", name="ck_plazo_calificacion_dias_positivo"),
    )
    op.create_index(
        "uq_plazo_calificacion_vigente",
        "plazo_calificacion",
        ["id_tipo_programa"],
        unique=True,
        postgresql_where=sa.text("estado = 'activo'"),
    )

    op.add_column(
        "programa_version_edicion",
        sa.Column("id_plazo_calificacion", sa.Integer(), sa.ForeignKey("plazo_calificacion.id_plazo_calificacion"), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("programa_version_edicion", "id_plazo_calificacion")
    op.drop_index("uq_plazo_calificacion_vigente", table_name="plazo_calificacion")
    op.drop_table("plazo_calificacion")
