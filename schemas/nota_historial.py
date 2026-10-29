from pydantic import BaseModel, ConfigDict
from datetime import datetime
from decimal import Decimal


class NotaHistorialBase(BaseModel):
    nota_anterior: Decimal | None = None
    nota_nueva: Decimal


class NotaHistorialResponse(NotaHistorialBase):
    id_historial: int
    usuario: str | None = None
    created_at: datetime
    motivo: str | None = None
    comprobante_url: str | None = None

    model_config = ConfigDict(from_attributes=True)
