"""plazo pago modulo y tipo concepto en pagos

Revision ID: 8cb2a6675dca
Revises: 81f811c561da
Create Date: 2026-11-11 17:08:46.035230

SCRUM-11: nueva tabla `plazo_pago_modulo` (plazo en días hábiles, contado
desde fecha_inicio del módulo, para pagar la cuota antes de perder la beca
por impago) — mismo patrón que `plazo_calificacion`: nunca se edita una
fila, un cambio crea una fila nueva que queda como la única "activo" (índice
único parcial). `programa_version_edicion` gana `id_plazo_pago_modulo`,
anclado al crear la edición (no histórica), sin fallback por defecto (a
diferencia de plazo_calificacion) — una edición sin este plazo anclado no
aplica ninguna consecuencia por impago.

`pagos` gana `tipo_concepto` (cuota|matricula|tutoria|otros) para poder
distinguir un cargo de tutoría (precio completo del módulo, activado a mano)
de la cuota normal del mismo módulo — hoy `id_detalle_programa_modulo`
presente por sí solo se interpretaba siempre como "esta es la cuota de ese
módulo" (routers/pagos/matriz.py:_estado_financiero).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8cb2a6675dca'
down_revision: Union[str, Sequence[str], None] = '81f811c561da'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "plazo_pago_modulo",
        sa.Column("id_plazo_pago_modulo", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("dias_habiles_plazo", sa.SmallInteger(), nullable=False),
        sa.Column("motivo", sa.String(300), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="activo"),
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("desactivado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("vigencia_fin", sa.DateTime(), nullable=True),
        sa.CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plazo_pago_modulo_estado"),
        sa.CheckConstraint("dias_habiles_plazo > 0", name="ck_plazo_pago_modulo_dias_positivo"),
    )
    op.create_index(
        "uq_plazo_pago_modulo_vigente",
        "plazo_pago_modulo",
        ["id_tipo_programa"],
        unique=True,
        postgresql_where=sa.text("estado = 'activo'"),
    )

    op.add_column(
        "programa_version_edicion",
        sa.Column("id_plazo_pago_modulo", sa.Integer(), sa.ForeignKey("plazo_pago_modulo.id_plazo_pago_modulo"), nullable=True),
    )

    op.add_column(
        "pagos",
        sa.Column("tipo_concepto", sa.String(20), nullable=False, server_default="cuota"),
    )
    op.execute("UPDATE pagos SET tipo_concepto = 'matricula' WHERE id_detalle_programa_modulo IS NULL")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("pagos", "tipo_concepto")
    op.drop_column("programa_version_edicion", "id_plazo_pago_modulo")
    op.drop_index("uq_plazo_pago_modulo_vigente", table_name="plazo_pago_modulo")
    op.drop_table("plazo_pago_modulo")
