from sqlalchemy import Column, Integer, ForeignKey, DateTime
from sqlalchemy.sql import func
from database import Base


class TipoProgramaRequisito(Base):
    """Requisitos exigidos para contratar un docente de un tipo de programa
    (lista plana, sin etapas — mismo shape que ModalidadRequisito)."""

    __tablename__ = "tipo_programa_requisito"

    id_tipo_programa = Column(
        Integer,
        ForeignKey("tipos_programa.id_tipo_programa"),
        primary_key=True,
    )
    id_requisito = Column(
        Integer,
        ForeignKey("requisitos.id_requisito"),
        primary_key=True,
    )
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
