from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from enum import Enum


class EstadoDisposicionHorasEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"


class DisposicionHorasCreate(BaseModel):
    id_tipo_programa: int
    minutos_por_hora_academica: int
    horas_academicas_por_credito: float
    horas_academicas_minimas: int | None = None
    motivo: str | None = None

    @field_validator("minutos_por_hora_academica")
    @classmethod
    def validar_minutos(cls, v):
        if v <= 0:
            raise ValueError("Los minutos por hora académica deben ser mayores a 0")
        return v

    @field_validator("horas_academicas_por_credito")
    @classmethod
    def validar_horas_por_credito(cls, v):
        if v <= 0:
            raise ValueError("Las horas académicas por crédito deben ser mayores a 0")
        return v

    @field_validator("horas_academicas_minimas")
    @classmethod
    def validar_minimas(cls, v):
        if v is not None and v <= 0:
            raise ValueError("El mínimo de horas académicas debe ser mayor a 0")
        return v


class DisposicionHorasResponse(BaseModel):
    id_disposicion_horas: int
    id_tipo_programa: int
    minutos_por_hora_academica: int
    horas_academicas_por_credito: float
    horas_academicas_minimas: int | None = None
    motivo: str | None = None
    estado: EstadoDisposicionHorasEnum
    creado_por_id_usuario: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
