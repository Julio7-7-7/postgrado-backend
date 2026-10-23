from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from enum import Enum


class EstadoDisposicionHorasEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"


class DisposicionHorasCreate(BaseModel):
    id_tipo_programa: int
    horas_totales_por_credito: float
    creditos_minimos: int
    dias_minimos_modulo: int
    motivo: str | None = None

    @field_validator("horas_totales_por_credito")
    @classmethod
    def validar_horas_por_credito(cls, v):
        if v <= 0:
            raise ValueError("Las horas totales por crédito deben ser mayores a 0")
        return v

    @field_validator("creditos_minimos")
    @classmethod
    def validar_creditos_minimos(cls, v):
        if v <= 0:
            raise ValueError("Los créditos mínimos deben ser mayores a 0")
        return v

    @field_validator("dias_minimos_modulo")
    @classmethod
    def validar_dias_minimos(cls, v):
        if v <= 0:
            raise ValueError("Los días mínimos de un módulo deben ser mayores a 0")
        return v


class DisposicionHorasResponse(BaseModel):
    id_disposicion_horas: int
    id_tipo_programa: int
    horas_totales_por_credito: float
    creditos_minimos: int
    dias_minimos_modulo: int
    motivo: str | None = None
    estado: EstadoDisposicionHorasEnum
    creado_por_id_usuario: int | None = None
    creado_por_nombre: str | None = None
    desactivado_por_id_usuario: int | None = None
    desactivado_por_nombre: str | None = None
    created_at: datetime
    vigencia_fin: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
