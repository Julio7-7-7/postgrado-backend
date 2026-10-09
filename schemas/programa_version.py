from pydantic import BaseModel, ConfigDict
from datetime import datetime
from schemas.programa import ProgramaResponse
from schemas.tipo_programa import EstadoEnum

class ProgramaVersionBase(BaseModel):
    id_programa: int
    codigo_version: str | None = None
    descripcion: str | None = None
    foto: str | None = None
    vigente: bool = True
    estado: EstadoEnum = EstadoEnum.activo

class ProgramaVersionCreate(ProgramaVersionBase):
    pass

class ProgramaVersionUpdate(BaseModel):
    codigo_version: str | None = None
    descripcion: str | None = None
    foto: str | None = None
    vigente: bool | None = None
    estado: EstadoEnum | None = None

class ProgramaVersionResponse(ProgramaVersionBase):
    id_programa_version: int
    version: int
    codigo_compuesto: str | None = None
    programa: ProgramaResponse
    ediciones_count: int = 0
    ediciones_total: int = 0
    horas_totales: int = 0
    creditos_totales: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class PaginatedProgramaVersionResponse(BaseModel):
    items: list[ProgramaVersionResponse]
    total: int
    page: int
    per_page: int
    pages: int