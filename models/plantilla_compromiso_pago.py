from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, CheckConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class PlantillaCompromisoPago(Base):
    """Plantilla reutilizable del compromiso de pago (SCRUM-12), una por
    combinación tipo_programa x tier de beca (id_tipo_descuento NULL =
    variante "sin beca"). El contenido es HTML de Quill con tokens {{...}}
    como texto resaltado — se reemplazan por los datos reales de cada
    inscripción al generar el documento (ver routers/compromisos_pago/_merge.py).
    Sin UNIQUE a nivel DB en (id_tipo_programa, id_tipo_descuento): NULL
    rompe esa garantía en Postgres, se valida a nivel app."""

    __tablename__ = "plantilla_compromiso_pago"
    __table_args__ = (
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_plantilla_compromiso_pago_estado"),
    )

    id_plantilla_compromiso_pago = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    id_tipo_descuento = Column(Integer, ForeignKey("tipos_descuento.id_tipo_descuento"), nullable=True)
    nombre = Column(String(100), nullable=False)
    contenido_html = Column(Text, nullable=False)
    estado = Column(String(20), nullable=False, default="activo")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    tipo_programa = relationship("TipoPrograma")
    tipo_descuento = relationship("TipoDescuento")
