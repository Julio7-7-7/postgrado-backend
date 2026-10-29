from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from enum import Enum


class EstadoPlazoCalificacionEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"


class PlazoCalificacionCreate(BaseModel):
    id_tipo_programa: int
    dias_habiles_plazo: int
    motivo: str | None = None

    @field_validator("dias_habiles_plazo")
    @classmethod
    def validar_dias_habiles_plazo(cls, v):
        if v <= 0:
            raise ValueError("Los días hábiles de plazo deben ser mayores a 0")
        return v


class PlazoCalificacionAplicarTodosRequest(BaseModel):
    dias_habiles_plazo: int
    motivo: str | None = None

    @field_validator("dias_habiles_plazo")
    @classmethod
    def validar_dias_habiles_plazo(cls, v):
        if v <= 0:
            raise ValueError("Los días hábiles de plazo deben ser mayores a 0")
        return v


class PlazoCalificacionResponse(BaseModel):
    id_plazo_calificacion: int
    id_tipo_programa: int
    dias_habiles_plazo: int
    motivo: str | None = None
    estado: EstadoPlazoCalificacionEnum
    creado_por_id_usuario: int | None = None
    creado_por_nombre: str | None = None
    desactivado_por_id_usuario: int | None = None
    desactivado_por_nombre: str | None = None
    created_at: datetime
    vigencia_fin: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
