from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func
from database import Base


class JustificanteRecuperatorio(Base):
    """Comprobante del override de Director sobre un módulo vencido.
    Un justificante puede quedar enlazado a varias filas de nota_historial
    (carga para todo el módulo) o a una sola (carga para un alumno puntual)."""
    __tablename__ = "justificante_recuperatorio"

    id_justificante = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_detalle_programa_modulo = Column(Integer, ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False)
    motivo = Column(Text, nullable=False)
    ruta_archivo = Column(String(150), nullable=False)
    id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
