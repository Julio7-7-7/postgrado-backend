from pydantic import BaseModel, Field


class RechazarBecaRequest(BaseModel):
    motivo: str = Field(min_length=1)


class ReactivarBecaRequest(BaseModel):
    motivo: str = Field(min_length=1)
    respaldo: str = Field(min_length=1)  # comprobante obligatorio (SCRUM-9)


class AnularBecaRequest(BaseModel):
    motivo: str = Field(min_length=1)
    respaldo: str = Field(min_length=1)  # comprobante obligatorio (SCRUM-9)
