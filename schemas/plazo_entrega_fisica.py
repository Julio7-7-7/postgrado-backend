from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from enum import Enum


class EstadoPlazoEntregaFisicaEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"


class PlazoEntregaFisicaCreate(BaseModel):
    id_tipo_programa: int
    dias_habiles_plazo: int
    motivo: str | None = None

    @field_validator("dias_habiles_plazo")
    @classmethod
    def validar_dias_habiles_plazo(cls, v):
        if v <= 0:
            raise ValueError("Los días hábiles de plazo deben ser mayores a 0")
        return v


class PlazoEntregaFisicaAplicarTodosRequest(BaseModel):
    dias_habiles_plazo: int
    motivo: str | None = None

    @field_validator("dias_habiles_plazo")
    @classmethod
    def validar_dias_habiles_plazo(cls, v):
        if v <= 0:
            raise ValueError("Los días hábiles de plazo deben ser mayores a 0")
        return v


class PlazoEntregaFisicaResponse(BaseModel):
    id_plazo_entrega_fisica: int
    id_tipo_programa: int
    dias_habiles_plazo: int
    motivo: str | None = None
    estado: EstadoPlazoEntregaFisicaEnum
    creado_por_id_usuario: int | None = None
    creado_por_nombre: str | None = None
    desactivado_por_id_usuario: int | None = None
    desactivado_por_nombre: str | None = None
    created_at: datetime
    vigencia_fin: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
