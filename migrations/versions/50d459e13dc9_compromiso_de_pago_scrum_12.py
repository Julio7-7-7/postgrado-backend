"""compromiso de pago SCRUM-12

Revision ID: 50d459e13dc9
Revises: 0270f0d1a589
Create Date: 2026-11-13 11:36:06.997145

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '50d459e13dc9'
down_revision: Union[str, Sequence[str], None] = '0270f0d1a589'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "plantilla_compromiso_pago",
        sa.Column("id_plantilla_compromiso_pago", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("id_tipo_descuento", sa.Integer(), sa.ForeignKey("tipos_descuento.id_tipo_descuento"), nullable=True),
        sa.Column("nombre", sa.String(150), nullable=False),
        sa.Column("contenido_html", sa.Text(), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False, server_default="activo"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plantilla_compromiso_pago_estado"),
    )

    op.create_table(
        "compromiso_pago",
        sa.Column("id_compromiso_pago", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_detalle_programa_alumno", sa.Integer(), sa.ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False, unique=True),
        sa.Column("id_plantilla_origen", sa.Integer(), sa.ForeignKey("plantilla_compromiso_pago.id_plantilla_compromiso_pago"), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="vigente"),
        sa.Column("motivo_anulacion", sa.Text(), nullable=True),
        sa.Column("anulado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("anulado_fecha", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("estado IN ('vigente', 'anulado')", name="ck_compromiso_pago_estado"),
    )

    op.create_table(
        "compromiso_pago_version",
        sa.Column("id_compromiso_pago_version", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_compromiso_pago", sa.Integer(), sa.ForeignKey("compromiso_pago.id_compromiso_pago", ondelete="CASCADE"), nullable=False),
        sa.Column("numero_version", sa.Integer(), nullable=False),
        sa.Column("contenido_html", sa.Text(), nullable=False),
        sa.Column("id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("compromiso_pago_version")
    op.drop_table("compromiso_pago")
    op.drop_table("plantilla_compromiso_pago")
