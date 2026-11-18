from sqlalchemy import Column, Integer, SmallInteger, String, DateTime, ForeignKey, Index, CheckConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class PlazoCalificacion(Base):
    """Versión vigente del plazo (en días hábiles) para subir notas tras el
    cierre de un módulo, por tipo de programa.

    Nunca se edita una fila existente: un cambio de plazo siempre crea una
    fila nueva, que pasa a ser la única 'activo' para ese tipo de programa
    (mismo patrón que disposicion_horas/escala_calificacion). Una edición
    ancla el plazo vigente al momento de crearse
    (ProgramaVersionEdicion.id_plazo_calificacion) y nunca lo recalcula: si
    el plazo cambia mientras la edición sigue corriendo, sus módulos se
    siguen rigiendo por el plazo que tenían al nacer.

    dias_habiles_plazo cuenta días hábiles de lunes a viernes (ver
    routers/_utils.py: es_dia_habil) — NO contempla feriados."""

    __tablename__ = "plazo_calificacion"
    __table_args__ = (
        Index(
            "uq_plazo_calificacion_vigente",
            "id_tipo_programa",
            unique=True,
            postgresql_where=text("estado = 'activo'"),
        ),
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plazo_calificacion_estado"),
        CheckConstraint("dias_habiles_plazo > 0", name="ck_plazo_calificacion_dias_positivo"),
    )

    id_plazo_calificacion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    dias_habiles_plazo = Column(SmallInteger, nullable=False)
    motivo = Column(String(200), nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    desactivado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    vigencia_fin = Column(DateTime, nullable=True)

    tipo_programa = relationship("TipoPrograma")
