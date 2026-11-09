from sqlalchemy import Column, Integer, SmallInteger, String, DateTime, ForeignKey, Index, CheckConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class PlazoEntregaFisica(Base):
    """Versión vigente del plazo (en días hábiles) que tiene un alumno para
    hacer llegar su carpeta física a la facultad tras confirmarse su
    inscripción, por tipo de programa (SCRUM-19).

    Mismo patrón que plazo_calificacion/disposicion_horas/escala_calificacion:
    nunca se edita una fila existente, un cambio siempre crea una fila nueva
    que pasa a ser la única 'activo' para ese tipo de programa. Una edición
    ancla el plazo vigente al momento de crearse
    (ProgramaVersionEdicion.id_plazo_entrega_fisica) y nunca lo recalcula.

    El "día 0" del plazo es por ALUMNO (DetalleProgramaAlumno.
    fecha_confirmacion_inscripcion), no por edición — la regla (cuántos días)
    se ancla a nivel edición igual que las otras tres, pero el vencimiento
    real se calcula por alumno con su propia fecha de confirmación.

    dias_habiles_plazo cuenta días hábiles de lunes a viernes (ver
    routers/_utils.py: es_dia_habil) — NO contempla feriados."""

    __tablename__ = "plazo_entrega_fisica"
    __table_args__ = (
        Index(
            "uq_plazo_entrega_fisica_vigente",
            "id_tipo_programa",
            unique=True,
            postgresql_where=text("estado = 'activo'"),
        ),
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plazo_entrega_fisica_estado"),
        CheckConstraint("dias_habiles_plazo > 0", name="ck_plazo_entrega_fisica_dias_positivo"),
    )

    id_plazo_entrega_fisica = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    dias_habiles_plazo = Column(SmallInteger, nullable=False)
    motivo = Column(String(300), nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    desactivado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    vigencia_fin = Column(DateTime, nullable=True)

    tipo_programa = relationship("TipoPrograma")
