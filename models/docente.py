from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base

class Docente(Base):
    __tablename__ = "docentes"

    id_docente = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_persona = Column(Integer, ForeignKey("personas.id_persona"), nullable=False, unique=True)
    grado = Column(String(50), nullable=True)
    titulo = Column(String(100), nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    persona = relationship("Persona", back_populates="docente")
    contrataciones = relationship("ContratacionDocente", back_populates="docente")

    # --- Compatibilidad: ver models/alumno.py para la razón de estas properties.
    @property
    def ci(self): return self.persona.ci if self.persona else None
    @property
    def nombre(self): return self.persona.nombre if self.persona else None
    @property
    def apellido(self): return self.persona.apellido if self.persona else None
    @property
    def genero(self): return self.persona.genero if self.persona else None
    @property
    def expedido(self): return self.persona.expedido if self.persona else None
    @property
    def celular(self): return self.persona.celular if self.persona else None
    @property
    def correo(self): return self.persona.correo if self.persona else None
    @property
    def id_usuario(self): return self.persona.id_usuario if self.persona else None
