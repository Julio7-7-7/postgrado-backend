from pydantic import BaseModel, ConfigDict, model_validator
from datetime import datetime, date
from enum import Enum
from schemas.docente import DocenteResponse


class ContratacionEstadoEnum(str, Enum):
    pendiente = "pendiente"
    formalizado = "formalizado"
    truncado = "truncado"


class ContratacionDocenteBase(BaseModel):
    id_docente: int
    id_detalle_modulo: int
    monto: float | None = None


class ContratacionDocenteCreate(ContratacionDocenteBase):
    pass


class ContratacionDocenteUpdate(BaseModel):
    monto: float | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    estado: ContratacionEstadoEnum | None = None
    codigo_oferta: str | None = None


class ContratacionDocenteResponse(ContratacionDocenteBase):
    id_contratacion: int
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    estado: ContratacionEstadoEnum
    codigo_oferta: str | None = None
    docente: DocenteResponse
    id_programa: int = 0
    programa_nombre: str = ""
    modulo_sigla: str = ""
    modulo_nombre: str = ""
    id_programa_version: int = 0
    version: int = 0
    id_programa_version_edicion: int = 0
    edicion: int = 0
    anio: int = 0
    semestre: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode='before')
    @classmethod
    def fill_derived_fields(cls, data):
        if hasattr(data, 'detalle_modulo') and data.detalle_modulo is not None:
            if data.fecha_inicio is None and data.detalle_modulo.fecha_inicio:
                data.fecha_inicio = data.detalle_modulo.fecha_inicio
            if data.fecha_fin is None and data.detalle_modulo.fecha_fin:
                data.fecha_fin = data.detalle_modulo.fecha_fin
            modulo = getattr(data.detalle_modulo, 'modulo', None)
            if modulo:
                object.__setattr__(data, 'modulo_sigla', modulo.sigla or "")
                object.__setattr__(data, 'modulo_nombre', modulo.nombre_modulo or "")
            pve = getattr(data.detalle_modulo, 'programa_version_edicion', None)
            if pve:
                object.__setattr__(data, 'id_programa_version_edicion', pve.id_programa_version_edicion or 0)
                object.__setattr__(data, 'edicion', pve.edicion or 0)
                object.__setattr__(data, 'anio', pve.anio or 0)
                object.__setattr__(data, 'semestre', pve.semestre or 0)
                pv = getattr(pve, 'programa_version', None)
                if pv:
                    object.__setattr__(data, 'id_programa', pv.id_programa or 0)
                    object.__setattr__(data, 'id_programa_version', pv.id_programa_version or 0)
                    object.__setattr__(data, 'version', pv.version or 0)
                    prog = getattr(pv, 'programa', None)
                    if prog:
                        object.__setattr__(data, 'programa_nombre', prog.nombre_programa or "")
        return data
