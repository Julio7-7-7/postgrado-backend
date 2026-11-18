from sqlalchemy import Column, Integer, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class CompromisoPagoVersion(Base):
    """Snapshot completo de un CompromisoPago en el momento del guardado
    (SCRUM-12) — versionado por snapshot, no granular: el "qué cambió" entre
    dos versiones se calcula en el frontend con diff de texto al pedirlo, no
    se guarda aparte (decisión explícita, cubre la trazabilidad legal sin
    construir un sistema de versionado tipo Google Docs)."""

    __tablename__ = "compromiso_pago_version"

    id_compromiso_pago_version = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_compromiso_pago = Column(Integer, ForeignKey("compromiso_pago.id_compromiso_pago", ondelete="CASCADE"), nullable=False)
    numero_version = Column(Integer, nullable=False)
    contenido_html = Column(Text, nullable=False)
    id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    compromiso = relationship("CompromisoPago", back_populates="versiones")
    usuario = relationship("Usuario")
