"""escala de calificacion configurable por tipo de programa

Revision ID: 46e4c317ec6f
Revises: d1b214cb937b
Create Date: 2026-10-22 14:30:42.760381

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '46e4c317ec6f'
down_revision: Union[str, Sequence[str], None] = 'd1b214cb937b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "escala_calificacion",
        sa.Column("id_escala_calificacion", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("vigencia_inicio", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("vigencia_fin", sa.DateTime(), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="activo"),
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_escala_calificacion_estado"),
    )
    op.create_index(
        "uq_escala_calificacion_vigente",
        "escala_calificacion",
        ["id_tipo_programa"],
        unique=True,
        postgresql_where=sa.text("estado = 'activo'"),
    )

    op.create_table(
        "escala_calificacion_tramo",
        sa.Column("id_tramo", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_escala_calificacion", sa.Integer(), sa.ForeignKey("escala_calificacion.id_escala_calificacion", ondelete="CASCADE"), nullable=False),
        sa.Column("nombre", sa.String(length=50), nullable=False),
        sa.Column("nota_tope", sa.Integer(), nullable=True),
        sa.Column("color_token", sa.String(length=20), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "color_token IN ('danger', 'warning', 'info', 'primary', 'success', 'neutral')",
            name="ck_escala_calificacion_tramo_color",
        ),
    )

    op.add_column(
        "programa_version_edicion",
        sa.Column("id_escala_calificacion", sa.Integer(), sa.ForeignKey("escala_calificacion.id_escala_calificacion"), nullable=True),
    )
    op.add_column(
        "programa_version_edicion",
        sa.Column("id_disposicion_horas", sa.Integer(), sa.ForeignKey("disposicion_horas.id_disposicion_horas"), nullable=True),
    )

    op.add_column("disposicion_horas", sa.Column("vigencia_fin", sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("disposicion_horas", "vigencia_fin")
    op.drop_column("programa_version_edicion", "id_disposicion_horas")
    op.drop_column("programa_version_edicion", "id_escala_calificacion")
    op.drop_table("escala_calificacion_tramo")
    op.drop_index("uq_escala_calificacion_vigente", table_name="escala_calificacion")
    op.drop_table("escala_calificacion")
