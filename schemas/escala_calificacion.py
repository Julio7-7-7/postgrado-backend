from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from datetime import datetime
from enum import Enum


class EstadoEscalaCalificacionEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"


class ColorTokenEnum(str, Enum):
    danger = "danger"
    warning = "warning"
    info = "info"
    primary = "primary"
    success = "success"
    neutral = "neutral"


class TramoCreate(BaseModel):
    nombre: str
    nota_tope: int | None = None
    color_token: ColorTokenEnum
    orden: int

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("El nombre del tramo no puede estar vacío")
        return v

    @field_validator("nota_tope")
    @classmethod
    def validar_nota_tope(cls, v):
        if v is not None and not (0 <= v <= 100):
            raise ValueError("La nota tope debe estar entre 0 y 100")
        return v


class EscalaCalificacionCreate(BaseModel):
    id_tipo_programa: int
    tramos: list[TramoCreate]
    aplicar_a_todos: bool = False

    @model_validator(mode="after")
    def validar_tramos(self):
        tramos = sorted(self.tramos, key=lambda t: t.orden)
        if len(tramos) < 2:
            raise ValueError("La escala necesita al menos 2 tramos (reprobado + aprobado)")

        topes = [t.nota_tope for t in tramos[:-1]]
        if any(t is None for t in topes):
            raise ValueError("Todos los tramos salvo el más alto deben tener nota tope")
        if tramos[-1].nota_tope is not None:
            raise ValueError("El tramo más alto no debe tener nota tope (llega siempre a 100)")
        if topes != sorted(set(topes)) or len(topes) != len(set(topes)):
            raise ValueError("Las notas tope deben ser estrictamente crecientes, sin repetir")
        return self


class TramoResponse(BaseModel):
    id_tramo: int
    nombre: str
    nota_tope: int | None
    color_token: ColorTokenEnum
    orden: int

    model_config = ConfigDict(from_attributes=True)


class EscalaCalificacionResponse(BaseModel):
    id_escala_calificacion: int
    id_tipo_programa: int
    vigencia_inicio: datetime
    vigencia_fin: datetime | None
    estado: EstadoEscalaCalificacionEnum
    creado_por_id_usuario: int | None
    creado_por_nombre: str | None = None
    desactivado_por_id_usuario: int | None = None
    desactivado_por_nombre: str | None = None
    created_at: datetime
    tramos: list[TramoResponse]

    model_config = ConfigDict(from_attributes=True)
