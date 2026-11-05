from pydantic import BaseModel, Field


class RechazarBecaRequest(BaseModel):
    motivo: str = Field(min_length=1)
