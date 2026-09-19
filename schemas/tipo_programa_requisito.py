from pydantic import BaseModel


class TipoProgramaRequisitoSync(BaseModel):
    requisitos: list[int] = []
