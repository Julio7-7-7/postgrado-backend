from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, CheckConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class CompromisoPago(Base):
    """Documento de compromiso de pago generado para una inscripción concreta
    (SCRUM-12) — uno por id_detalle_programa_alumno. El contenido vigente
    nunca vive acá: siempre es la última fila de CompromisoPagoVersion
    (snapshot completo por guardado, ver ese modelo). Nunca se borra: se
    anula con motivo, mismo patrón que transaccion_pago."""

    __tablename__ = "compromiso_pago"
    __table_args__ = (
        CheckConstraint("estado IN ('vigente', 'anulado')", name="ck_compromiso_pago_estado"),
    )

    id_compromiso_pago = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_detalle_programa_alumno = Column(
        Integer, ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"),
        nullable=False, unique=True,
    )
    id_plantilla_origen = Column(Integer, ForeignKey("plantilla_compromiso_pago.id_plantilla_compromiso_pago"), nullable=True)
    estado = Column(String(20), nullable=False, default="vigente")
    motivo_anulacion = Column(Text, nullable=True)
    anulado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    anulado_fecha = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    detalle_programa_alumno = relationship("DetalleProgramaAlumno")
    plantilla_origen = relationship("PlantillaCompromisoPago")
    versiones = relationship(
        "CompromisoPagoVersion", back_populates="compromiso",
        cascade="all, delete-orphan", order_by="CompromisoPagoVersion.numero_version",
    )
