from sqlalchemy import Column, Integer, String, Date, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base

class ControlDocumentacion(Base):
    """Todo requisito configurado (vía modalidad_requisito/tipo_descuento_requisito)
    es obligatorio por definición — no existe el concepto de requisito opcional.
    Si un requisito deja de aplicarle a un alumno (por una corrección de modalidad/
    beca), la fila se elimina, no se marca como "no obligatoria"."""
    __tablename__ = "control_documentacion"

    id_control_documentacion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_detalle_programa_alumno = Column(Integer, ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False)
    id_requisito = Column(Integer, ForeignKey("requisitos.id_requisito"), nullable=False)
    url_documento = Column(String(500), nullable=True)
    origen = Column(String(20), nullable=False, default="inscripcion")
    estado = Column(String(20), nullable=False, default="pendiente")
    fecha_entrega = Column(Date, nullable=True)
    fecha_revision = Column(Date, nullable=True)
    observaciones = Column(String(500), nullable=True)
    revisado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    detalle_programa_alumno = relationship("DetalleProgramaAlumno", back_populates="control_documentacion")
    requisito = relationship("Requisito", back_populates="control_documentacion")