from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, Index, CheckConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class DisposicionHoras(Base):
    """Configuración de conversión horas -> créditos, vigente para un tipo de
    programa. Nunca se edita ni se reactiva una fila existente: un cambio de
    norma — incluso volver a una norma anterior — siempre se registra
    creando una fila nueva (ver POST /disposicion-horas/), que queda como la
    única 'activo' para ese tipo de programa y cierra el `vigencia_fin` de
    la anterior. Así cada fila tiene una sola ventana de vigencia, sin
    ambigüedad de auditoría.

    horas_totales_por_credito: cuántas horas (académicas + prácticas, sin
    conversión de minutos — toda hora cargada ya es "académica") hacen 1
    crédito. creditos_minimos: suma mínima de créditos que debe tener una
    versión completa para poder lanzar una edición. dias_minimos_modulo:
    piso de días corridos de calendario (fecha_fin - fecha_inicio) de un
    módulo — NO es cantidad de sesiones, es la ventana mínima en el
    calendario, reemplaza al viejo DURACION_MINIMA_DIAS global hardcodeado.

    Todos los parámetros numéricos son obligatorios: son un conjunto de
    reglas que dependen entre sí (créditos salen de horas, calendario
    depende de créditos y horas), así que se configuran juntos — solo
    `motivo` (el comentario del cambio de norma) es opcional."""

    __tablename__ = "disposicion_horas"
    __table_args__ = (
        Index(
            "uq_disposicion_horas_vigente",
            "id_tipo_programa",
            unique=True,
            postgresql_where=text("estado = 'activo'"),
        ),
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_disposicion_horas_estado"),
        CheckConstraint("horas_totales_por_credito > 0", name="ck_disposicion_horas_credito_positivo"),
        CheckConstraint("creditos_minimos > 0", name="ck_disposicion_horas_creditos_minimos_positivo"),
        CheckConstraint("dias_minimos_modulo > 0", name="ck_disposicion_horas_dias_minimos_positivo"),
    )

    id_disposicion_horas = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    horas_totales_por_credito = Column(Numeric(5, 2), nullable=False)
    creditos_minimos = Column(Integer, nullable=False)
    dias_minimos_modulo = Column(Integer, nullable=False)
    motivo = Column(String(300), nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    desactivado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    vigencia_fin = Column(DateTime, nullable=True)

    tipo_programa = relationship("TipoPrograma")
