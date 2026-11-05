from sqlalchemy import Column, Integer, Boolean, ForeignKey, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class ListaModuloGenerada(Base):
    """Auditoría de cada vez que CPD genera la lista de programación de un
    módulo para enviarla a terreno (SCRUM-20). Append-only, mismo patrón que
    historial_inscripcion/nota_historial — nunca se edita ni se borra."""
    __tablename__ = "lista_modulo_generada"

    id_lista_modulo = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_detalle_programa_modulo = Column(Integer, ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False)
    id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    incluyo_no_pagados = Column(Boolean, nullable=False, default=False)
    alumnos = Column(JSONB, nullable=False)
    cantidad_alumnos = Column(Integer, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    detalle_programa_modulo = relationship("DetalleProgramaModulo")
    usuario = relationship("Usuario")
