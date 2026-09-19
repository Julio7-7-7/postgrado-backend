from pydantic import BaseModel, ConfigDict, model_validator
from datetime import datetime, date


class ControlDocContratacionCreate(BaseModel):
    id_requisito: int


class ControlDocContratacionUpdate(BaseModel):
    estado: str | None = None
    notas: str | None = None
    numero_cite: str | None = None


class ControlDocContratacionResponse(BaseModel):
    id_control_doc_contratacion: int
    id_contratacion: int
    id_requisito: int
    url_documento: str | None = None
    numero_cite: str | None = None
    estado: str
    notas: str | None = None
    fecha_entrega: date | None = None
    revisado_por_id_usuario: int | None = None
    revisado_por: str | None = None
    fecha_revision: date | None = None
    requisito_nombre: str = ""
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode='before')
    @classmethod
    def fill_derived_fields(cls, data):
        requisito = getattr(data, 'requisito', None)
        if requisito:
            object.__setattr__(data, 'requisito_nombre', getattr(requisito, 'nombre', '') or '')
        return data
