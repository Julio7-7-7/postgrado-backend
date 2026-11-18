from sqlalchemy import Column, Integer, String, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy import DateTime
from database import Base

class Alumno(Base):
    __tablename__ = "alumnos"

    id_alumno = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_persona = Column(Integer, ForeignKey("personas.id_persona"), nullable=False, unique=True)
    numero_registro = Column(String(20), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    persona = relationship("Persona", back_populates="alumno")
    detalles_alumno = relationship("DetalleProgramaAlumno", back_populates="alumno")

    # --- Compatibilidad: el resto del código sigue leyendo alumno.ci, .correo, etc.
    # directo (son muchísimos call sites) — se delega transparente a la Persona.
    @property
    def ci(self): return self.persona.ci if self.persona else None
    @property
    def pasaporte(self): return self.persona.pasaporte if self.persona else None
    @property
    def correo(self): return self.persona.correo if self.persona else None
    @property
    def nombre(self): return self.persona.nombre if self.persona else None
    @property
    def apellido(self): return self.persona.apellido if self.persona else None
    @property
    def celular(self): return self.persona.celular if self.persona else None
    @property
    def direccion(self): return self.persona.direccion if self.persona else None
    @property
    def fecha_nacimiento(self): return self.persona.fecha_nacimiento if self.persona else None
    @property
    def genero(self): return self.persona.genero if self.persona else None
    @property
    def expedido(self): return self.persona.expedido if self.persona else None
    @property
    def id_usuario(self): return self.persona.id_usuario if self.persona else None
