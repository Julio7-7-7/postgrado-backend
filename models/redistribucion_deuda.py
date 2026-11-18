from sqlalchemy import Column, Integer, String, Numeric, Text, DateTime, ForeignKey, CheckConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class RedistribucionDeuda(Base):
    """Evento de redistribución de deuda a nivel de edición (SCRUM-10): cuando
    uno o más alumnos se retiran, su deuda pendiente desde un módulo de corte
    (elegido a mano por el admin, mirando la matriz real) se reparte entre
    los alumnos activos de esa misma edición. Nunca se edita ni se borra —
    anular pone estado='anulada', que apaga el efecto en _estado_financiero
    sin tocar las filas ya escritas (mismo principio que el resto del
    sistema: nada se borra, todo queda en el historial)."""

    __tablename__ = "redistribucion_deuda"
    __table_args__ = (
        CheckConstraint("estado IN ('activa', 'anulada')", name="ck_redistribucion_deuda_estado"),
        CheckConstraint("participantes IN ('todos', 'sin_beca')", name="ck_redistribucion_deuda_participantes"),
        CheckConstraint("metodo IN ('igualitario', 'proporcional')", name="ck_redistribucion_deuda_metodo"),
    )

    id_redistribucion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_programa_version_edicion = Column(Integer, ForeignKey("programa_version_edicion.id_programa_version_edicion"), nullable=False)
    id_detalle_programa_modulo_corte = Column(Integer, ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False)
    participantes = Column(String(20), nullable=False)
    metodo = Column(String(20), nullable=False)
    monto_total = Column(Numeric(10, 2), nullable=False)
    motivo = Column(Text, nullable=False)
    ruta_respaldo = Column(String(255), nullable=False)
    estado = Column(String(20), nullable=False, default="activa")
    motivo_anulacion = Column(Text, nullable=True)
    anulado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    anulado_fecha = Column(DateTime, nullable=True)
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    edicion = relationship("ProgramaVersionEdicion")
    modulo_corte = relationship("DetalleProgramaModulo")
    origenes = relationship("RedistribucionDeudaOrigen", back_populates="redistribucion", cascade="all, delete-orphan")
    ajustes = relationship("RedistribucionDeudaAjuste", back_populates="redistribucion", cascade="all, delete-orphan")


class RedistribucionDeudaOrigen(Base):
    """Qué alumno(s) retirado(s) cubre un evento de redistribución — tabla
    puente para poder hacer JOIN real (quién ya está cubierto) en vez de
    guardar una lista en JSONB."""

    __tablename__ = "redistribucion_deuda_origen"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_redistribucion = Column(Integer, ForeignKey("redistribucion_deuda.id_redistribucion", ondelete="CASCADE"), nullable=False)
    id_detalle_programa_alumno = Column(Integer, ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False)
    monto_deuda_cubierta = Column(Numeric(10, 2), nullable=False)

    redistribucion = relationship("RedistribucionDeuda", back_populates="origenes")
    detalle_programa_alumno = relationship("DetalleProgramaAlumno")


class RedistribucionDeudaAjuste(Base):
    """Monto adicional que un alumno ACTIVO recibe en un módulo puntual por
    un evento de redistribución — esto es lo que _estado_financiero suma al
    'esperado' de ese módulo (routers/pagos/matriz.py). Un alumno puede
    acumular ajustes de varios eventos distintos a lo largo del tiempo, por
    eso se suman entre sí, nunca se reemplazan."""

    __tablename__ = "redistribucion_deuda_ajuste"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_redistribucion = Column(Integer, ForeignKey("redistribucion_deuda.id_redistribucion", ondelete="CASCADE"), nullable=False)
    id_detalle_programa_alumno = Column(Integer, ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False)
    id_detalle_programa_modulo = Column(Integer, ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False)
    monto_adicional = Column(Numeric(10, 2), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    redistribucion = relationship("RedistribucionDeuda", back_populates="ajustes")
    detalle_programa_alumno = relationship("DetalleProgramaAlumno")
    detalle_programa_modulo = relationship("DetalleProgramaModulo")
