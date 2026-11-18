from sqlalchemy import Column, Integer, String, Date, DateTime, Numeric, ForeignKey, Text, Index, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class TransaccionPago(Base):
    __tablename__ = "transaccion_pago"
    __table_args__ = (
        Index(
            "uq_transaccion_pago_codigo_boleta_confirmado",
            "codigo_boleta",
            unique=True,
            postgresql_where=text("estado = 'confirmado'"),
        ),
    )

    id_transaccion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_detalle_programa_alumno = Column(Integer, ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False)
    id_orden_pago = Column(Integer, ForeignKey("orden_pago.id_orden_pago"), nullable=True)
    monto_total = Column(Numeric(10, 2), nullable=False)
    fecha_pago = Column(Date, nullable=False)
    comprobante = Column(String(150), nullable=True)
    codigo_boleta = Column(String(30), nullable=True)
    estado = Column(String(20), nullable=False, default="confirmado")
    motivo_anulacion = Column(Text, nullable=True)
    anulado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    anulado_fecha = Column(DateTime, nullable=True)
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    cobrado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    detalle_programa_alumno = relationship("DetalleProgramaAlumno", back_populates="transacciones_pago")
    orden_pago = relationship("OrdenPago", back_populates="transaccion")
    pagos = relationship("Pago", back_populates="transaccion")
