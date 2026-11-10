from typing import Literal
from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime, date
from schemas.enums import validar_edad_minima, validar_numero_registro


class PermisoResponse(BaseModel):
    id_permiso: int
    codigo: str
    descripcion: str | None = None

    model_config = ConfigDict(from_attributes=True)


class RolCreate(BaseModel):
    nombre: str
    descripcion: str | None = None
    permisos: list[int] = []


class RolUpdate(BaseModel):
    nombre: str | None = None
    descripcion: str | None = None
    permisos: list[int] | None = None


class RolResponse(BaseModel):
    id_rol: int
    nombre: str
    descripcion: str | None = None
    estado: str
    created_at: datetime
    updated_at: datetime
    permisos: list[PermisoResponse] = []
    # Avisos de dependencias declaradas (permiso_dependencias.py) que el set
    # final de este rol no cubre. Nunca bloquea el guardado ni agrega nada
    # solo — es información para que quien edita el rol decida a mano.
    advertencias: list[str] = []

    model_config = ConfigDict(from_attributes=True)


class RolCambiarEstado(BaseModel):
    estado: Literal["activo", "inactivo"]


class ProfileInfo(BaseModel):
    type: str
    id: int
    nombre: str


class UserAdminResponse(BaseModel):
    id_usuario: int
    email: str
    activo: bool
    roles: list[str]
    id_roles: list[int]
    perfiles: list[ProfileInfo] = []
    password_inicial: str | None = None
    cuenta_reutilizada: bool = False
    created_at: datetime
    ci: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    celular: str | None = None
    numero_registro: str | None = None
    fecha_nacimiento: date | None = None
    genero: str | None = None
    pasaporte: str | None = None
    direccion: str | None = None
    cargo: str | None = None
    expedido: str | None = None
    grado: str | None = None
    titulo: str | None = None

    model_config = ConfigDict(from_attributes=True)


class AsignarCredenciales(BaseModel):
    tipo: Literal["alumno", "docente", "administrativo"]
    id_persona: int
    roles: list[int] = []
    email: str | None = None


class UserAdminUpdate(BaseModel):
    email: str | None = None
    password: str | None = None
    ci: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    celular: str | None = None
    pasaporte: str | None = None
    direccion: str | None = None
    cargo: str | None = None
    numero_registro: str | None = None
    fecha_nacimiento: date | None = None
    genero: str | None = None
    expedido: str | None = None
    grado: str | None = None
    titulo: str | None = None

    @field_validator("fecha_nacimiento")
    @classmethod
    def validar_edad(cls, v):
        return validar_edad_minima(v) if v else v

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)


class UserUpdateRoles(BaseModel):
    roles: list[int]


class PaginatedUsersResponse(BaseModel):
    items: list[UserAdminResponse]
    total: int
    page: int
    per_page: int
    pages: int


class BatchAsignacion(BaseModel):
    id_rol: int
    id_permiso: int
    asignado: bool


class BatchAsignacionesRequest(BaseModel):
    cambios: list[BatchAsignacion]


class AutoInscribirRequest(BaseModel):
    id_programa_version_edicion: int
    id_modalidad_academica: int
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    id_modulo_inicio: int | None = None
    modulo_inicio: int = 1
    numero_registro: str | None = None
    numero_titulo_provision: str | None = None
    numero_formulario_descuento: str | None = None

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)
