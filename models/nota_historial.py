from sqlalchemy import Column, Integer, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class NotaHistorial(Base):
    """Auditoría de notas: una fila por creación/edición. `nota_anterior` NULL marca la fila de creación."""
    __tablename__ = "nota_historial"

    id_historial = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_nota = Column(Integer, ForeignKey("notas.id_nota"), nullable=False, index=True)
    nota_anterior = Column(Numeric(5, 2), nullable=True)
    nota_nueva = Column(Numeric(5, 2), nullable=False)
    id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    id_justificante = Column(Integer, ForeignKey("justificante_recuperatorio.id_justificante"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    nota = relationship("Nota", backref="historial")
    justificante = relationship("JustificanteRecuperatorio")
