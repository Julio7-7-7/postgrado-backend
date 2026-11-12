"""redistribucion de deuda SCRUM-10

Revision ID: 0270f0d1a589
Revises: 8cb2a6675dca
Create Date: 2026-11-12 14:15:42.380511

Redistribución de deuda a nivel de edición: si uno o más alumnos se retiran,
su deuda pendiente desde un módulo de corte (elegido a mano por el admin) se
reparte entre los alumnos activos de esa edición. 3 tablas: el evento
(redistribucion_deuda), qué retirados cubre (redistribucion_deuda_origen,
puente para poder hacer JOIN) y el monto adicional por alumno/módulo
(redistribucion_deuda_ajuste, lo que routers/pagos/matriz.py:_estado_financiero
suma al "esperado"). Nunca se edita/borra una fila — anular un evento solo
pone estado='anulada', que apaga el efecto sin tocar lo ya escrito.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0270f0d1a589'
down_revision: Union[str, Sequence[str], None] = '8cb2a6675dca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "redistribucion_deuda",
        sa.Column("id_redistribucion", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_programa_version_edicion", sa.Integer(), sa.ForeignKey("programa_version_edicion.id_programa_version_edicion"), nullable=False),
        sa.Column("id_detalle_programa_modulo_corte", sa.Integer(), sa.ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False),
        sa.Column("participantes", sa.String(20), nullable=False),
        sa.Column("metodo", sa.String(20), nullable=False),
        sa.Column("monto_total", sa.Numeric(10, 2), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("ruta_respaldo", sa.String(255), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False, server_default="activa"),
        sa.Column("motivo_anulacion", sa.Text(), nullable=True),
        sa.Column("anulado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("anulado_fecha", sa.DateTime(), nullable=True),
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("estado IN ('activa', 'anulada')", name="ck_redistribucion_deuda_estado"),
        sa.CheckConstraint("participantes IN ('todos', 'sin_beca')", name="ck_redistribucion_deuda_participantes"),
        sa.CheckConstraint("metodo IN ('igualitario', 'proporcional')", name="ck_redistribucion_deuda_metodo"),
    )

    op.create_table(
        "redistribucion_deuda_origen",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_redistribucion", sa.Integer(), sa.ForeignKey("redistribucion_deuda.id_redistribucion", ondelete="CASCADE"), nullable=False),
        sa.Column("id_detalle_programa_alumno", sa.Integer(), sa.ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False),
        sa.Column("monto_deuda_cubierta", sa.Numeric(10, 2), nullable=False),
    )

    op.create_table(
        "redistribucion_deuda_ajuste",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_redistribucion", sa.Integer(), sa.ForeignKey("redistribucion_deuda.id_redistribucion", ondelete="CASCADE"), nullable=False),
        sa.Column("id_detalle_programa_alumno", sa.Integer(), sa.ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False),
        sa.Column("id_detalle_programa_modulo", sa.Integer(), sa.ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False),
        sa.Column("monto_adicional", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("redistribucion_deuda_ajuste")
    op.drop_table("redistribucion_deuda_origen")
    op.drop_table("redistribucion_deuda")
