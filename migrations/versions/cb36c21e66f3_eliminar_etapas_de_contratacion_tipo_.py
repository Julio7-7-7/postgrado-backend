"""eliminar etapas de contratacion, tipo_programa_requisito, numero_cite

Revision ID: cb36c21e66f3
Revises: bf752f8ff4c2
Create Date: 2026-09-19 11:47:00.000000

Refactor de Contratación de Docentes: se elimina el sistema de etapas
configurables (`etapa_contratacion`/`etapa_requisito`) — contratar a un
docente pasa a exigir una lista PLANA de requisitos por tipo de programa
(mismo patrón que `modalidad_requisito` para estudiantes), sin secuencia
forzada. Antes de dropear las tablas de etapas, se preserva la
configuración ya cargada: cada par (tipo_programa, requisito) que estaba
asociado a través de alguna etapa se copia a la nueva tabla plana
`tipo_programa_requisito` (se pierde el agrupamiento por etapa y el
orden, no los requisitos elegidos).

También se elimina `documentos_contratacion` (tabla legada, ya
desconectada de `ContratacionDocente.documentos` desde antes de esta
migración — confirmado sin referencias activas en el código).

`control_documentacion_contratacion` pierde `id_etapa` (ya no aplica) y
gana `numero_cite` (referencia manual al documento físico, ej. "CITE UPG
238/2026") y `fecha_entrega` (paridad con `control_documentacion` de
estudiantes). `contratacion_docente` pierde `id_etapa_actual`.

Nota: el downgrade recrea la estructura de las tablas eliminadas, pero
NO restaura los datos que tenían (etapas/requisitos-por-etapa/documentos
legados) — quedan en el backup tomado antes de aplicar esta migración.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cb36c21e66f3'
down_revision: Union[str, Sequence[str], None] = 'bf752f8ff4c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. Tabla nueva: requisitos exigidos por tipo de programa (lista plana).
    op.create_table(
        "tipo_programa_requisito",
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), primary_key=True),
        sa.Column("id_requisito", sa.Integer(), sa.ForeignKey("requisitos.id_requisito"), primary_key=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )

    # 2. Preservar la configuración ya cargada (etapa_requisito -> tipo_programa_requisito)
    #    antes de dropear las tablas de etapas.
    op.execute("""
        INSERT INTO tipo_programa_requisito (id_tipo_programa, id_requisito)
        SELECT DISTINCT ec.id_tipo_programa, er.id_requisito
        FROM etapa_requisito er
        JOIN etapa_contratacion ec ON er.id_etapa = ec.id_etapa
        ON CONFLICT DO NOTHING
    """)

    # 3. Tabla legada, confirmada sin referencias activas en el código.
    op.drop_table("documentos_contratacion")

    # 4. Quitar id_etapa de control_documentacion_contratacion, agregar numero_cite/fecha_entrega.
    op.drop_constraint(
        "control_documentacion_contratacion_id_etapa_fkey",
        "control_documentacion_contratacion",
        type_="foreignkey",
    )
    op.drop_column("control_documentacion_contratacion", "id_etapa")
    op.add_column("control_documentacion_contratacion", sa.Column("numero_cite", sa.String(100), nullable=True))
    op.add_column("control_documentacion_contratacion", sa.Column("fecha_entrega", sa.Date(), nullable=True))

    # 5. Quitar id_etapa_actual de contratacion_docente.
    op.drop_constraint(
        "contratacion_docente_id_etapa_actual_fkey",
        "contratacion_docente",
        type_="foreignkey",
    )
    op.drop_column("contratacion_docente", "id_etapa_actual")

    # 6. Dropear las tablas de etapas.
    op.drop_table("etapa_requisito")
    op.drop_table("etapa_contratacion")


def downgrade() -> None:
    """Downgrade schema. Recrea la estructura; NO restaura los datos
    eliminados (ver backup pre-migración)."""
    op.create_table(
        "etapa_contratacion",
        sa.Column("id_etapa", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_tipo_programa", sa.Integer(), sa.ForeignKey("tipos_programa.id_tipo_programa"), nullable=False),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "etapa_requisito",
        sa.Column("id_etapa", sa.Integer(), sa.ForeignKey("etapa_contratacion.id_etapa"), primary_key=True),
        sa.Column("id_requisito", sa.Integer(), sa.ForeignKey("requisitos.id_requisito"), primary_key=True),
        sa.Column("orden", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )

    op.add_column("contratacion_docente", sa.Column("id_etapa_actual", sa.Integer(), sa.ForeignKey("etapa_contratacion.id_etapa"), nullable=True))

    op.drop_column("control_documentacion_contratacion", "fecha_entrega")
    op.drop_column("control_documentacion_contratacion", "numero_cite")
    op.add_column("control_documentacion_contratacion", sa.Column("id_etapa", sa.Integer(), nullable=True))

    op.create_table(
        "documentos_contratacion",
        sa.Column("id_documento", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_contratacion", sa.Integer(), sa.ForeignKey("contratacion_docente.id_contratacion"), nullable=False),
        sa.Column("tipo", sa.String(80), nullable=False),
        sa.Column("archivo_pdf", sa.String(500), nullable=True),
        sa.Column("fecha_subida", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )

    op.drop_table("tipo_programa_requisito")
