from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.sql import func
from database import Base


class RespaldoRetiro(Base):
    """Documento de respaldo del retiro administrativo.
    Motivo y usuario ya viven en historial_inscripcion — esta tabla solo
    guarda el archivo adjunto, 1:1 con la fila de historial."""
    __tablename__ = "respaldo_retiro"

    id_respaldo = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_historial = Column(Integer, ForeignKey("historial_inscripcion.id_historial"), nullable=False, unique=True)
    ruta_archivo = Column(String(150), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
