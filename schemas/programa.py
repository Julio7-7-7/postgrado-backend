from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from schemas.tipo_programa import TipoProgramaResponse, EstadoEnum

class ProgramaBase(BaseModel):
    id_tipo_programa: int
    codigo: str | None = None
    nombre_programa: str
    foto: str | None = None
    estado: EstadoEnum = EstadoEnum.activo

    @field_validator("nombre_programa")
    @classmethod
    def validar_nombre(cls, v):
        if len(v.strip()) < 3:
            raise ValueError("El nombre debe tener al menos 3 caracteres")
        if len(v.strip()) > 200:
            raise ValueError("El nombre no puede superar 200 caracteres")
        return v.strip().title()

class ProgramaCreate(ProgramaBase):
    @field_validator("codigo")
    @classmethod
    def validar_codigo(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("El código es obligatorio")
        if not v.isdigit():
            raise ValueError("El código del programa debe ser numérico")
        if len(v) > 20:
            raise ValueError("El código no puede superar 20 caracteres")
        return v

class ProgramaUpdate(BaseModel):
    id_tipo_programa: int | None = None
    codigo: str | None = None
    nombre_programa: str | None = None
    foto: str | None = None
    estado: EstadoEnum | None = None

    @field_validator("codigo")
    @classmethod
    def validar_codigo(cls, v):
        if v is None:
            return v
        v = v.strip()
        if v and not v.isdigit():
            raise ValueError("El código del programa debe ser numérico")
        if len(v) > 20:
            raise ValueError("El código no puede superar 20 caracteres")
        return v

class ProgramaResponse(ProgramaBase):
    id_programa: int
    tipo_programa: TipoProgramaResponse
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)