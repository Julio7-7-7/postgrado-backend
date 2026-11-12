from sqlalchemy import Column, Integer, SmallInteger, String, DateTime, ForeignKey, Index, CheckConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class PlazoPagoModulo(Base):
    """Versión vigente del plazo (en días hábiles, contados desde
    fecha_inicio del módulo) para pagar la cuota de un módulo antes de
    perder la beca por impago (SCRUM-11), por tipo de programa.

    Nunca se edita una fila existente: un cambio de plazo siempre crea una
    fila nueva, que pasa a ser la única 'activo' para ese tipo de programa
    (mismo patrón que plazo_calificacion/disposicion_horas/escala_calificacion).
    Una edición ancla el plazo vigente al momento de crearse
    (ProgramaVersionEdicion.id_plazo_pago_modulo) y nunca lo recalcula. A
    diferencia de plazo_calificacion, no hay fallback por defecto: una
    edición sin este plazo anclado simplemente no aplica ninguna
    consecuencia por impago.

    dias_habiles_plazo cuenta días hábiles de lunes a viernes (ver
    routers/_utils.py: es_dia_habil) — NO contempla feriados."""

    __tablename__ = "plazo_pago_modulo"
    __table_args__ = (
        Index(
            "uq_plazo_pago_modulo_vigente",
            "id_tipo_programa",
            unique=True,
            postgresql_where=text("estado = 'activo'"),
        ),
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plazo_pago_modulo_estado"),
        CheckConstraint("dias_habiles_plazo > 0", name="ck_plazo_pago_modulo_dias_positivo"),
    )

    id_plazo_pago_modulo = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    dias_habiles_plazo = Column(SmallInteger, nullable=False)
    motivo = Column(String(300), nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    desactivado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    vigencia_fin = Column(DateTime, nullable=True)

    tipo_programa = relationship("TipoPrograma")
