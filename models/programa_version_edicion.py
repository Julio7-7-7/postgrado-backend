from sqlalchemy import Column, Integer, String, Boolean, Float, Date, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base

class ProgramaVersionEdicion(Base):
    __tablename__ = "programa_version_edicion"

    id_programa_version_edicion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_programa_version = Column(Integer, ForeignKey("programas_version.id_programa_version"), nullable=False)
    modalidad = Column(String(20), nullable=False, default="presencial")
    edicion = Column(Integer, nullable=False)
    semestre = Column(Integer, nullable=False)
    anio = Column(Integer, nullable=False)
    estado = Column(String(20), nullable=False, default="programado")
    fecha_inicio = Column(Date, nullable=True)
    fecha_fin = Column(Date, nullable=True)
    cupo_maximo = Column(Integer, nullable=True)
    descripcion = Column(String(200), nullable=True)
    precio = Column(Float, nullable=True)
    matricula = Column(Float, nullable=True, default=0)
    es_historico = Column(Boolean, default=False, nullable=False)
    id_escala_calificacion = Column(Integer, ForeignKey("escala_calificacion.id_escala_calificacion"), nullable=True)
    id_disposicion_horas = Column(Integer, ForeignKey("disposicion_horas.id_disposicion_horas"), nullable=True)
    id_plazo_calificacion = Column(Integer, ForeignKey("plazo_calificacion.id_plazo_calificacion"), nullable=True)
    id_plazo_entrega_fisica = Column(Integer, ForeignKey("plazo_entrega_fisica.id_plazo_entrega_fisica"), nullable=True)
    id_plazo_pago_modulo = Column(Integer, ForeignKey("plazo_pago_modulo.id_plazo_pago_modulo"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    programa_version = relationship("ProgramaVersion", back_populates="ediciones")
    detalles_modulo = relationship("DetalleProgramaModulo", back_populates="programa_version_edicion")
    detalles_alumno = relationship("DetalleProgramaAlumno", back_populates="programa_version_edicion")
    escala_calificacion = relationship("EscalaCalificacion")
    disposicion_horas = relationship("DisposicionHoras")
    plazo_calificacion = relationship("PlazoCalificacion")
    plazo_entrega_fisica = relationship("PlazoEntregaFisica")
    plazo_pago_modulo = relationship("PlazoPagoModulo")

    @property
    def gestion(self):
        return f"{self.semestre}-{self.anio}"