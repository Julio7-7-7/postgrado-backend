from datetime import datetime
from pydantic import BaseModel
from schemas.detalle_programa_alumno import AlumnoBasico


class AlumnoListaModulo(BaseModel):
    id_detalle_programa_alumno: int
    alumno: AlumnoBasico
    pago_ok: bool


class ListaModuloGenerarRequest(BaseModel):
    ids_alumnos: list[int]


class ListaModuloGenerarResponse(BaseModel):
    id_lista_modulo: int
    incluyo_no_pagados: bool
    cantidad_alumnos: int
    created_at: datetime
    alumnos: list[AlumnoListaModulo]
    programa: str
    programa_codigo: str | None = None
    modulo_nombre: str
    modulo_sigla: str
    modulo_orden: int
    edicion: int
    generado_por: str | None = None

    model_config = {"from_attributes": True}


class ListaModuloHistorialResponse(BaseModel):
    id_lista_modulo: int
    incluyo_no_pagados: bool
    cantidad_alumnos: int
    created_at: datetime
    generado_por: str | None = None

    model_config = {"from_attributes": True}
