from sqlalchemy import Column, Integer, Numeric, String, Boolean, Date, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base

class DetalleProgramaAlumno(Base):
    __tablename__ = "detalle_programa_alumno"

    id_detalle_programa_alumno = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_programa_version_edicion = Column(Integer, ForeignKey("programa_version_edicion.id_programa_version_edicion"), nullable=False)
    id_alumno = Column(Integer, ForeignKey("alumnos.id_alumno"), nullable=False)
    id_modalidad_academica = Column(Integer, ForeignKey("modalidades_academicas.id_modalidad_academica"), nullable=False)
    id_carrera = Column(Integer, ForeignKey("carreras.id_carrera"), nullable=True)
    id_tipo_descuento = Column(Integer, ForeignKey("tipos_descuento.id_tipo_descuento"), nullable=True)
    id_tipo_descuento_perdido = Column(Integer, ForeignKey("tipos_descuento.id_tipo_descuento"), nullable=True)
    descuento_aplicado = Column(Numeric(5, 2), nullable=False, default=0.0)
    id_modulo_inicio = Column(
        Integer,
        ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"),
        nullable=True,
    )
    modulo_inicio = Column(Integer, nullable=False, default=1)
    estado = Column(String(20), nullable=False, default="postulante")
    es_incorporacion = Column(Boolean, nullable=False, default=False)
    numero_titulo_provision = Column(String(20), nullable=True)
    numero_formulario_descuento = Column(String(20), nullable=True)
    fecha_inscripcion = Column(Date, nullable=True)
    carga_historica = Column(Boolean, nullable=False, default=False)
    inscripcion_confirmada = Column(Boolean, nullable=False, default=False)
    beca_confirmada = Column(Boolean, nullable=False, default=False)
    fecha_confirmacion_inscripcion = Column(DateTime, nullable=True)
    carpeta_fisica_recibida = Column(Boolean, nullable=False, default=False)
    fecha_recepcion_carpeta = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    alumno = relationship("Alumno", back_populates="detalles_alumno")
    modalidad_academica = relationship("ModalidadAcademica", back_populates="detalles_alumno")
    carrera = relationship("Carrera", back_populates="detalles_alumno")
    tipo_descuento = relationship(
        "TipoDescuento", foreign_keys=[id_tipo_descuento], back_populates="detalles_alumno"
    )
    programa_version_edicion = relationship("ProgramaVersionEdicion", back_populates="detalles_alumno")
    modulo_inicio_rel = relationship(
        "DetalleProgramaModulo",
        foreign_keys=[id_modulo_inicio],
        backref="dpas_modulo_inicio",
    )
    control_documentacion = relationship("ControlDocumentacion", back_populates="detalle_programa_alumno", cascade="all, delete-orphan")
    transacciones_pago = relationship("TransaccionPago", back_populates="detalle_programa_alumno")
    ordenes_pago = relationship("OrdenPago", back_populates="detalle_programa_alumno")
    notas = relationship("Nota", back_populates="detalle_programa_alumno")
    historial_origen = relationship(
        "HistorialInscripcion",
        foreign_keys="HistorialInscripcion.id_detalle_origen",
        back_populates="origen",
    )
    historial_destino = relationship(
        "HistorialInscripcion",
        foreign_keys="HistorialInscripcion.id_detalle_destino",
        back_populates="destino",
    )
