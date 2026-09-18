from sqlalchemy import Column, Integer, String, Date, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class Persona(Base):
    __tablename__ = "personas"

    id_persona = Column(Integer, primary_key=True, index=True, autoincrement=True)
    ci = Column(String(20), nullable=True, unique=True)
    pasaporte = Column(String(30), nullable=True, unique=True)
    correo = Column(String(100), nullable=False, unique=True)
    nombre = Column(String(100), nullable=False)
    apellido = Column(String(100), nullable=False)
    celular = Column(String(20), nullable=True)
    direccion = Column(String(300), nullable=True)
    fecha_nacimiento = Column(Date, nullable=True)
    genero = Column(String(20), nullable=True)
    expedido = Column(String(5), nullable=True)
    id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True, unique=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    usuario = relationship("Usuario", back_populates="persona", uselist=False)
    alumno = relationship("Alumno", back_populates="persona", uselist=False)
    docente = relationship("Docente", back_populates="persona", uselist=False)
    administrativo = relationship("Administrativo", back_populates="persona", uselist=False)
