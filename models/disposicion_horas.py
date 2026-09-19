from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, Index, CheckConstraint, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class DisposicionHoras(Base):
    """Configuración de conversión horas -> créditos, vigente para un tipo de
    programa. Nunca se edita una fila existente: un cambio de norma se
    registra creando una fila nueva, que queda como la única 'activo' para
    ese tipo de programa (ver PATCH /disposicion-horas/{id}/activar)."""

    __tablename__ = "disposicion_horas"
    __table_args__ = (
        Index(
            "uq_disposicion_horas_vigente",
            "id_tipo_programa",
            unique=True,
            postgresql_where=text("estado = 'activo'"),
        ),
        CheckConstraint("estado IN ('activo', 'inactivo')", name="ck_disposicion_horas_estado"),
        CheckConstraint("minutos_por_hora_academica > 0", name="ck_disposicion_horas_minutos_positivo"),
        CheckConstraint("horas_academicas_por_credito > 0", name="ck_disposicion_horas_credito_positivo"),
    )

    id_disposicion_horas = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_tipo_programa = Column(Integer, ForeignKey("tipos_programa.id_tipo_programa"), nullable=False)
    minutos_por_hora_academica = Column(Integer, nullable=False)
    horas_academicas_por_credito = Column(Numeric(5, 2), nullable=False)
    horas_academicas_minimas = Column(Integer, nullable=True)
    motivo = Column(String(300), nullable=True)
    estado = Column(String(20), nullable=False, default="activo")
    creado_por_id_usuario = Column(Integer, ForeignKey("usuarios.id_usuario"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    tipo_programa = relationship("TipoPrograma")
