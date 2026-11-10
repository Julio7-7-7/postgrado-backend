from sqlalchemy import Column, Integer, Numeric, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.sql import func
from database import Base


class HistorialPrecioCuota(Base):
    """Congela el monto esperado de la cuota de un módulo para un alumno, en
    el momento exacto en que ese módulo finaliza (SCRUM-9). Una vez
    congelada, nunca se recalcula — aunque la beca del alumno cambie
    después, lo ya cursado no se repriced retroactivamente."""
    __tablename__ = "historial_precio_cuota"
    __table_args__ = (
        UniqueConstraint(
            "id_detalle_programa_alumno", "id_detalle_programa_modulo",
            name="uq_historial_precio_cuota_dpa_dpm",
        ),
    )

    id_historial_precio_cuota = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_detalle_programa_alumno = Column(
        Integer, ForeignKey("detalle_programa_alumno.id_detalle_programa_alumno"), nullable=False,
    )
    id_detalle_programa_modulo = Column(
        Integer, ForeignKey("detalle_programa_modulo.id_detalle_programa_modulo"), nullable=False,
    )
    precio_base = Column(Numeric(10, 2), nullable=False)
    descuento_aplicado = Column(Numeric(5, 2), nullable=False, default=0.0)
    monto_esperado = Column(Numeric(10, 2), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
