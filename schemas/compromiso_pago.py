from datetime import datetime
from pydantic import BaseModel, Field


class PlantillaCompromisoPagoCreate(BaseModel):
    id_tipo_programa: int
    id_tipo_descuento: int | None = None
    nombre: str = Field(..., min_length=1, max_length=150)
    contenido_html: str = Field(..., min_length=1)


class PlantillaCompromisoPagoUpdate(BaseModel):
    nombre: str | None = Field(None, min_length=1, max_length=150)
    contenido_html: str | None = Field(None, min_length=1)
    estado: str | None = None


class PlantillaCompromisoPagoResponse(BaseModel):
    id_plantilla_compromiso_pago: int
    id_tipo_programa: int
    tipo_programa_nombre: str
    id_tipo_descuento: int | None
    tipo_descuento_nombre: str | None
    nombre: str
    contenido_html: str
    estado: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ContextoMergeResponse(BaseModel):
    campos: dict[str, str]
    id_plantilla_sugerida: int | None
    contenido_sugerido: str | None  # plantilla con los tokens ya reemplazados, o None si no hay plantilla compatible
    id_compromiso_pago_existente: int | None  # si ya hay uno para esta inscripción, el frontend redirige a editarlo


class CompromisoPagoCreate(BaseModel):
    contenido_html: str = Field(..., min_length=1)
    id_plantilla_origen: int | None = None


class CompromisoPagoUpdate(BaseModel):
    contenido_html: str = Field(..., min_length=1)


class CompromisoPagoAnular(BaseModel):
    motivo_anulacion: str = Field(..., min_length=1)


class CompromisoPagoVersionResponse(BaseModel):
    id_compromiso_pago_version: int
    numero_version: int
    contenido_html: str
    id_usuario: int
    usuario_nombre: str
    created_at: datetime

    class Config:
        from_attributes = True


class CompromisoPagoResponse(BaseModel):
    id_compromiso_pago: int
    id_detalle_programa_alumno: int
    alumno_nombre: str
    programa_nombre: str
    estado: str
    motivo_anulacion: str | None
    numero_version_actual: int
    contenido_html: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
