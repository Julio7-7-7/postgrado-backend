from datetime import datetime
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field


class ParticipantesEnum(str, Enum):
    todos = "todos"
    sin_beca = "sin_beca"


class MetodoRedistribucionEnum(str, Enum):
    igualitario = "igualitario"
    proporcional = "proporcional"


class AlumnoRetiradoPendiente(BaseModel):
    id_detalle_programa_alumno: int
    id_alumno: int
    nombre: str
    apellido: str
    ci: str | None
    deuda_total: float


class ModuloEdicionOpcion(BaseModel):
    id_detalle_programa_modulo: int
    orden: int
    nombre: str


class PendientesResponse(BaseModel):
    retirados_pendientes: list[AlumnoRetiradoPendiente]
    modulos: list[ModuloEdicionOpcion]


class RedistribucionCalcularRequest(BaseModel):
    id_programa_version_edicion: int
    id_detalle_programa_modulo_corte: int
    participantes: ParticipantesEnum
    metodo: MetodoRedistribucionEnum


class RedistribucionCrearRequest(RedistribucionCalcularRequest):
    motivo: str = Field(..., min_length=1)
    respaldo: str = Field(..., min_length=1)


class AjusteAlumnoPreview(BaseModel):
    id_detalle_programa_alumno: int
    nombre: str
    apellido: str
    monto_total_alumno: float
    monto_por_modulo: float
    modulos_afectados: int


class RedistribucionPreviewResponse(BaseModel):
    monto_total: float
    retirados_cubiertos: list[AlumnoRetiradoPendiente]
    ajustes_por_alumno: list[AjusteAlumnoPreview]


class RedistribucionDeudaAnular(BaseModel):
    motivo_anulacion: str = Field(..., min_length=1)


class RedistribucionDeudaResponse(BaseModel):
    id_redistribucion: int
    id_programa_version_edicion: int
    id_detalle_programa_modulo_corte: int
    modulo_corte_nombre: str | None = None
    participantes: ParticipantesEnum
    metodo: MetodoRedistribucionEnum
    monto_total: float
    motivo: str
    estado: str
    motivo_anulacion: str | None
    anulado_por: str | None = None
    anulado_fecha: datetime | None
    creado_por: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
