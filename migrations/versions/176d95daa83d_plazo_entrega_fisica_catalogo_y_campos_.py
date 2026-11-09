"""plazo entrega fisica catalogo y campos de carpeta fisica

Revision ID: 176d95daa83d
Revises: 16ae07b29539
Create Date: 2026-11-05 20:17:34.991215

Nueva tabla `plazo_entrega_fisica`: plazo (en días hábiles) que tiene un
alumno para hacer llegar su carpeta física tras confirmarse su inscripción,
configurable por tipo de programa (SCRUM-19) — mismo patrón que
`plazo_calificacion`: nunca se edita una fila existente, un cambio crea una
fila nueva que queda como la única "activo" (índice único parcial).

`programa_version_edicion` gana `id_plazo_entrega_fisica`, anclado al crear
la edición (no histórica) al plazo vigente del tipo de programa — igual que
disposición de horas/escala/plazo de calificación.

`detalle_programa_alumno` gana 3 campos: `fecha_confirmacion_inscripcion`
(el "día 0" del plazo, por alumno — se backfillea desde
`historial_inscripcion` para quienes ya estaban confirmados antes de esta
migración), `carpeta_fisica_recibida` y `fecha_recepcion_carpeta` (para que
el admin pueda marcar el plazo como resuelto — sin esto el aviso nunca se
apaga).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '176d95daa83d'
down_revision: Union[str, Sequence[str], None] = '16ae07b29539'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "plazo_entrega_fisica",
        sa.Column("id_plazo_entrega_fisica", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("dias_habiles_plazo", sa.SmallInteger(), nullable=False),
        sa.Column("motivo", sa.String(300), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="activo"),
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("desactivado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("vigencia_fin", sa.DateTime(), nullable=True),
        sa.CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plazo_entrega_fisica_estado"),
        sa.CheckConstraint("dias_habiles_plazo > 0", name="ck_plazo_entrega_fisica_dias_positivo"),
    )
    op.create_index(
        "uq_plazo_entrega_fisica_vigente",
        "plazo_entrega_fisica",
        ["id_tipo_programa"],
        unique=True,
        postgresql_where=sa.text("estado = 'activo'"),
    )

    op.add_column(
        "programa_version_edicion",
        sa.Column("id_plazo_entrega_fisica", sa.Integer(), sa.ForeignKey("plazo_entrega_fisica.id_plazo_entrega_fisica"), nullable=True),
    )

    op.add_column("detalle_programa_alumno", sa.Column("fecha_confirmacion_inscripcion", sa.DateTime(), nullable=True))
    op.add_column("detalle_programa_alumno", sa.Column("carpeta_fisica_recibida", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("detalle_programa_alumno", sa.Column("fecha_recepcion_carpeta", sa.DateTime(), nullable=True))

    op.execute("""
        UPDATE detalle_programa_alumno dpa
        SET fecha_confirmacion_inscripcion = h.primera_confirmacion
        FROM (
            SELECT id_detalle_destino, MIN(created_at) AS primera_confirmacion
            FROM historial_inscripcion
            WHERE tipo_movimiento = 'res_inscripcion'
            GROUP BY id_detalle_destino
        ) h
        WHERE dpa.id_detalle_programa_alumno = h.id_detalle_destino
          AND dpa.fecha_confirmacion_inscripcion IS NULL
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("detalle_programa_alumno", "fecha_recepcion_carpeta")
    op.drop_column("detalle_programa_alumno", "carpeta_fisica_recibida")
    op.drop_column("detalle_programa_alumno", "fecha_confirmacion_inscripcion")
    op.drop_column("programa_version_edicion", "id_plazo_entrega_fisica")
    op.drop_index("uq_plazo_entrega_fisica_vigente", table_name="plazo_entrega_fisica")
    op.drop_table("plazo_entrega_fisica")
