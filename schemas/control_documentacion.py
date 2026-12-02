from datetime import datetime, date
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field
from schemas.requisito import RequisitoResponse

class EstadoControlEnum(str, Enum):
    pendiente = "pendiente"
    entregado = "entregado"
    aceptado = "aceptado"
    rechazado = "rechazado"

class OrigenControlEnum(str, Enum):
    inscripcion = "inscripcion"
    beca = "beca"

class ControlDocumentacionBase(BaseModel):
    id_detalle_programa_alumno: int
    id_requisito: int
    url_documento: str | None = None
    origen: OrigenControlEnum = OrigenControlEnum.inscripcion
    estado: EstadoControlEnum = EstadoControlEnum.pendiente
    fecha_entrega: date | None = None
    fecha_revision: date | None = None
    observaciones: str | None = Field(None, max_length=200)

class ControlDocumentacionCreate(ControlDocumentacionBase):
    pass

class ControlDocumentacionUpdate(BaseModel):
    url_documento: str | None = None
    estado: EstadoControlEnum | None = None
    fecha_entrega: date | None = None
    fecha_revision: date | None = None
    observaciones: str | None = Field(None, max_length=200)

class ControlDocumentacionResponse(ControlDocumentacionBase):
    id_control_documentacion: int
    requisito: RequisitoResponse
    requisito_nombre: str | None = None
    revisado_por_id_usuario: int | None = None
    revisado_por: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class PaginatedControlDocumentacionResponse(BaseModel):
    items: list[ControlDocumentacionResponse]
    total: int
    page: int
    per_page: int
    pages: int