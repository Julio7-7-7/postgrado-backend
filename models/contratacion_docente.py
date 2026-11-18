from sqlalchemy import Column, Integer, String, Numeric, Date, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy import text
from database import Base


class ContratacionDocente(Base):
    __tablename__ = "contratacion_docente"
    __table_args__ = (
        Index(
            "uq_contratacion_vigente",
            "id_detalle_modulo",
            unique=True,
            postgresql_where=text("estado != 'truncado'"),
        ),
    )

    id_contratacion = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_docente = Column(Integer, ForeignKey("docentes.id_docente"), nullable=False)
    id_detalle_modulo = Column(
        Integer,
        ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"),
        nullable=False,
    )
    monto = Column(Numeric(10, 2), nullable=True)
    fecha_inicio = Column(Date, nullable=True)
    fecha_fin = Column(Date, nullable=True)
    estado = Column(String(20), nullable=False, default="pendiente")
    # Código generado por Anzio (sistema externo) — llega días después de
    # iniciada la contratación, por eso nullable. Único por sí solo (ver
    # migración d0fada0967f4): no se recicla aunque la contratación se trunque.
    codigo_oferta = Column(String(20), nullable=True, unique=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    docente = relationship("Docente", back_populates="contrataciones")
    detalle_modulo = relationship("DetalleProgramaModulo", back_populates="contrataciones")

    documentos = relationship(
        "ControlDocumentacionContratacion",
        back_populates="contratacion",
        cascade="all, delete-orphan",
    )
