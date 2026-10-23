from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Index, CheckConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class EscalaCalificacion(Base):
    """Versión vigente de la escala de calificación de un tipo de programa.

    Nunca se edita una fila existente: un cambio de escala siempre crea una
    fila nueva, que pasa a ser la única 'activo' para ese tipo de programa
    (ver POST /escalas-calificacion). No existe reactivar una fila vieja —
    si se quiere volver a una escala anterior, se crea una fila nueva con
    los mismos tramos, para que cada fila tenga una sola ventana de vigencia
    (vigencia_inicio/vigencia_fin) sin ambigüedad de auditoría.

    Una edición ancla la escala vigente al momento de crearse
    (ProgramaVersionEdicion.id_escala_calificacion) y nunca la recalcula:
    si la escala cambia mientras la edición sigue corriendo, sus notas se
    siguen clasificando con la escala que tenía al nacer."""

    __tablename__ = "escala_calificacion"
    __table_args__ = (
        Index(
            "uq_escala_calificacion_vigente",
            "id_tipo_programa",
            unique=True,
            postgresql_where=text("estado = 'activo'"),
        ),
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_escala_calificacion_estado"),
    )

    id_escala_calificacion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    vigencia_inicio = Column(DateTime, server_default=func.now(), nullable=False)
    vigencia_fin = Column(DateTime, nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    desactivado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    tipo_programa = relationship("TipoPrograma")
    tramos = relationship(
        "EscalaCalificacionTramo",
        back_populates="escala_calificacion",
        order_by="EscalaCalificacionTramo.orden",
        cascade="all, delete-orphan",
    )


class EscalaCalificacionTramo(Base):
    """Un tramo de una escala (ej. 'Suficiente', tope 70, color ámbar).

    nota_tope es el techo del tramo (inclusive); el tramo de mayor orden no
    lleva nota_tope (None = llega a 100). El piso de cada tramo se deriva
    siempre del tope del tramo anterior + 1 — nunca se guarda, para que sea
    imposible dejar huecos o superposiciones entre tramos."""

    __tablename__ = "escala_calificacion_tramo"
    __table_args__ = (
        CheckConstraint(
            "color_token IN ('danger', 'warning', 'info', 'primary', 'success', 'neutral')",
            name="ck_escala_calificacion_tramo_color",
        ),
    )

    id_tramo = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_escala_calificacion = Column(
        Integer,
        ForeignKey("escala_calificacion.id_escala_calificacion", ondelete="CASCADE"),
        nullable=False,
    )
    nombre = Column(String(50), nullable=False)
    nota_tope = Column(Integer, nullable=True)
    color_token = Column(String(20), nullable=False)
    orden = Column(Integer, nullable=False)

    escala_calificacion = relationship("EscalaCalificacion", back_populates="tramos")
