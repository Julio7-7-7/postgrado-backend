"""ajustar longitudes de VARCHAR a un minimo realista

Revision ID: b83bda7fb865
Revises: 0d90d3314ab9
Create Date: 2026-11-18 14:47:49.416959

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b83bda7fb865'
down_revision: Union[str, Sequence[str], None] = '0d90d3314ab9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Auditoria SCRUM-16: ajusta cada VARCHAR sobredimensionado a un limite
    realista segun el dato que guarda (ver criterio por categoria en el
    informe de la historia), mas 3 columnas que no tenian limite alguno
    (detalle_programa_alumno.estado, detalle_programa_modulo.estado,
    control_documentacion.observaciones). Ningun limite nuevo queda por
    debajo del largo real maximo ya guardado (verificado antes de generar
    esta migracion). password_hash/email no se tocan: su longitud depende
    del algoritmo/formato, no de "que tan largo se ve" el dato hoy.
    """
    op.alter_column("alumnos", "numero_registro", existing_type=sa.String(length=30), type_=sa.String(length=20))
    op.alter_column("backups", "nombre", existing_type=sa.String(length=250), type_=sa.String(length=100))
    op.alter_column("carreras", "nombre", existing_type=sa.String(length=200), type_=sa.String(length=100))
    op.alter_column("contratacion_docente", "codigo_oferta", existing_type=sa.String(length=50), type_=sa.String(length=20))
    op.alter_column("contratacion_docente", "estado", existing_type=sa.String(length=30), type_=sa.String(length=20))
    op.alter_column("control_documentacion", "observaciones", existing_type=sa.String(), type_=sa.String(length=200))
    op.alter_column("control_documentacion", "url_documento", existing_type=sa.String(length=500), type_=sa.String(length=150))
    op.alter_column("control_documentacion_contratacion", "notas", existing_type=sa.String(length=500), type_=sa.String(length=200))
    op.alter_column("control_documentacion_contratacion", "numero_cite", existing_type=sa.String(length=100), type_=sa.String(length=20))
    op.alter_column("control_documentacion_contratacion", "url_documento", existing_type=sa.String(length=500), type_=sa.String(length=150))
    op.alter_column("detalle_programa_alumno", "estado", existing_type=sa.String(), type_=sa.String(length=20))
    op.alter_column("detalle_programa_alumno", "numero_formulario_descuento", existing_type=sa.String(length=50), type_=sa.String(length=20))
    op.alter_column("detalle_programa_alumno", "numero_titulo_provision", existing_type=sa.String(length=50), type_=sa.String(length=20))
    op.alter_column("detalle_programa_modulo", "estado", existing_type=sa.String(), type_=sa.String(length=20))
    op.alter_column("detalle_programa_modulo", "modalidad", existing_type=sa.String(length=50), type_=sa.String(length=20))
    op.alter_column("disposicion_horas", "motivo", existing_type=sa.String(length=300), type_=sa.String(length=200))
    op.alter_column("documento_solicitud", "url_documento", existing_type=sa.String(length=500), type_=sa.String(length=150))
    op.alter_column("historial_modulo", "motivo", existing_type=sa.String(length=500), type_=sa.String(length=200))
    op.alter_column("horarios", "aula", existing_type=sa.String(length=200), type_=sa.String(length=100))
    op.alter_column("informes_notas", "emitido_por_nombre", existing_type=sa.String(length=120), type_=sa.String(length=100))
    op.alter_column("justificante_recuperatorio", "ruta_archivo", existing_type=sa.String(length=255), type_=sa.String(length=150))
    op.alter_column("modalidades_academicas", "descripcion", existing_type=sa.String(length=500), type_=sa.String(length=300))
    op.alter_column("modalidades_academicas", "nombre_modalidad", existing_type=sa.String(length=100), type_=sa.String(length=60))
    op.alter_column("modulos", "descripcion", existing_type=sa.String(length=500), type_=sa.String(length=200))
    op.alter_column("modulos", "nombre_modulo", existing_type=sa.String(length=200), type_=sa.String(length=150))
    op.alter_column("permisos", "codigo", existing_type=sa.String(length=100), type_=sa.String(length=80))
    op.alter_column("personas", "apellido", existing_type=sa.String(length=100), type_=sa.String(length=60))
    op.alter_column("personas", "direccion", existing_type=sa.String(length=300), type_=sa.String(length=200))
    op.alter_column("personas", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=80))
    op.alter_column("plantilla_compromiso_pago", "nombre", existing_type=sa.String(length=150), type_=sa.String(length=100))
    op.alter_column("plazo_calificacion", "motivo", existing_type=sa.String(length=300), type_=sa.String(length=200))
    op.alter_column("plazo_entrega_fisica", "motivo", existing_type=sa.String(length=300), type_=sa.String(length=200))
    op.alter_column("plazo_pago_modulo", "motivo", existing_type=sa.String(length=300), type_=sa.String(length=200))
    op.alter_column("programas", "foto", existing_type=sa.String(length=500), type_=sa.String(length=150))
    op.alter_column("programas", "nombre_programa", existing_type=sa.String(length=200), type_=sa.String(length=150))
    op.alter_column("programas_version", "descripcion", existing_type=sa.String(length=500), type_=sa.String(length=200))
    op.alter_column("programas_version", "foto", existing_type=sa.String(length=500), type_=sa.String(length=150))
    op.alter_column("programa_version_edicion", "descripcion", existing_type=sa.String(length=500), type_=sa.String(length=200))
    op.alter_column("programa_version_edicion", "modalidad", existing_type=sa.String(length=50), type_=sa.String(length=20))
    op.alter_column("redistribucion_deuda", "ruta_respaldo", existing_type=sa.String(length=255), type_=sa.String(length=150))
    op.alter_column("requisitos", "descripcion", existing_type=sa.String(length=500), type_=sa.String(length=255))
    op.alter_column("requisitos", "imagen_url", existing_type=sa.String(length=500), type_=sa.String(length=150))
    op.alter_column("requisitos", "nombre", existing_type=sa.String(length=200), type_=sa.String(length=100))
    op.alter_column("respaldo_retiro", "ruta_archivo", existing_type=sa.String(length=255), type_=sa.String(length=150))
    op.alter_column("tipos_descuento", "descripcion", existing_type=sa.String(length=500), type_=sa.String(length=200))
    op.alter_column("tipos_descuento", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=80))
    op.alter_column("tipo_solicitud", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=60))
    op.alter_column("tipos_programa", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=60))
    op.alter_column("transaccion_pago", "codigo_boleta", existing_type=sa.String(length=50), type_=sa.String(length=30))
    op.alter_column("transaccion_pago", "comprobante", existing_type=sa.String(length=500), type_=sa.String(length=150))


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("transaccion_pago", "comprobante", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("transaccion_pago", "codigo_boleta", existing_type=sa.String(length=30), type_=sa.String(length=50))
    op.alter_column("tipos_programa", "nombre", existing_type=sa.String(length=60), type_=sa.String(length=100))
    op.alter_column("tipo_solicitud", "nombre", existing_type=sa.String(length=60), type_=sa.String(length=100))
    op.alter_column("tipos_descuento", "nombre", existing_type=sa.String(length=80), type_=sa.String(length=100))
    op.alter_column("tipos_descuento", "descripcion", existing_type=sa.String(length=200), type_=sa.String(length=500))
    op.alter_column("respaldo_retiro", "ruta_archivo", existing_type=sa.String(length=150), type_=sa.String(length=255))
    op.alter_column("requisitos", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=200))
    op.alter_column("requisitos", "imagen_url", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("requisitos", "descripcion", existing_type=sa.String(length=255), type_=sa.String(length=500))
    op.alter_column("redistribucion_deuda", "ruta_respaldo", existing_type=sa.String(length=150), type_=sa.String(length=255))
    op.alter_column("programa_version_edicion", "modalidad", existing_type=sa.String(length=20), type_=sa.String(length=50))
    op.alter_column("programa_version_edicion", "descripcion", existing_type=sa.String(length=200), type_=sa.String(length=500))
    op.alter_column("programas_version", "foto", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("programas_version", "descripcion", existing_type=sa.String(length=200), type_=sa.String(length=500))
    op.alter_column("programas", "nombre_programa", existing_type=sa.String(length=150), type_=sa.String(length=200))
    op.alter_column("programas", "foto", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("plazo_pago_modulo", "motivo", existing_type=sa.String(length=200), type_=sa.String(length=300))
    op.alter_column("plazo_entrega_fisica", "motivo", existing_type=sa.String(length=200), type_=sa.String(length=300))
    op.alter_column("plazo_calificacion", "motivo", existing_type=sa.String(length=200), type_=sa.String(length=300))
    op.alter_column("plantilla_compromiso_pago", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=150))
    op.alter_column("personas", "nombre", existing_type=sa.String(length=80), type_=sa.String(length=100))
    op.alter_column("personas", "direccion", existing_type=sa.String(length=200), type_=sa.String(length=300))
    op.alter_column("personas", "apellido", existing_type=sa.String(length=60), type_=sa.String(length=100))
    op.alter_column("permisos", "codigo", existing_type=sa.String(length=80), type_=sa.String(length=100))
    op.alter_column("modulos", "nombre_modulo", existing_type=sa.String(length=150), type_=sa.String(length=200))
    op.alter_column("modulos", "descripcion", existing_type=sa.String(length=200), type_=sa.String(length=500))
    op.alter_column("modalidades_academicas", "nombre_modalidad", existing_type=sa.String(length=60), type_=sa.String(length=100))
    op.alter_column("modalidades_academicas", "descripcion", existing_type=sa.String(length=300), type_=sa.String(length=500))
    op.alter_column("justificante_recuperatorio", "ruta_archivo", existing_type=sa.String(length=150), type_=sa.String(length=255))
    op.alter_column("informes_notas", "emitido_por_nombre", existing_type=sa.String(length=100), type_=sa.String(length=120))
    op.alter_column("horarios", "aula", existing_type=sa.String(length=100), type_=sa.String(length=200))
    op.alter_column("historial_modulo", "motivo", existing_type=sa.String(length=200), type_=sa.String(length=500))
    op.alter_column("documento_solicitud", "url_documento", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("disposicion_horas", "motivo", existing_type=sa.String(length=200), type_=sa.String(length=300))
    op.alter_column("detalle_programa_modulo", "modalidad", existing_type=sa.String(length=20), type_=sa.String(length=50))
    op.alter_column("detalle_programa_modulo", "estado", existing_type=sa.String(length=20), type_=sa.String())
    op.alter_column("detalle_programa_alumno", "numero_titulo_provision", existing_type=sa.String(length=20), type_=sa.String(length=50))
    op.alter_column("detalle_programa_alumno", "numero_formulario_descuento", existing_type=sa.String(length=20), type_=sa.String(length=50))
    op.alter_column("detalle_programa_alumno", "estado", existing_type=sa.String(length=20), type_=sa.String())
    op.alter_column("control_documentacion_contratacion", "url_documento", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("control_documentacion_contratacion", "numero_cite", existing_type=sa.String(length=20), type_=sa.String(length=100))
    op.alter_column("control_documentacion_contratacion", "notas", existing_type=sa.String(length=200), type_=sa.String(length=500))
    op.alter_column("control_documentacion", "url_documento", existing_type=sa.String(length=150), type_=sa.String(length=500))
    op.alter_column("control_documentacion", "observaciones", existing_type=sa.String(length=200), type_=sa.String())
    op.alter_column("contratacion_docente", "estado", existing_type=sa.String(length=20), type_=sa.String(length=30))
    op.alter_column("contratacion_docente", "codigo_oferta", existing_type=sa.String(length=20), type_=sa.String(length=50))
    op.alter_column("carreras", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=200))
    op.alter_column("backups", "nombre", existing_type=sa.String(length=100), type_=sa.String(length=250))
    op.alter_column("alumnos", "numero_registro", existing_type=sa.String(length=20), type_=sa.String(length=30))

