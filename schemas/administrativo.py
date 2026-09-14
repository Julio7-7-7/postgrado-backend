import re
from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from enum import Enum
from schemas.enums import ExtensionEnum

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

class EstadoAdministrativoEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"

class AdministrativoBase(BaseModel):
    ci: str
    extension: ExtensionEnum | None = None
    nombre: str
    apellido: str
    cargo: str | None = None
    correo: str
    celular: str | None = None
    estado: EstadoAdministrativoEnum = EstadoAdministrativoEnum.activo

    @field_validator("ci")
    @classmethod
    def validar_ci(cls, v):
        if not v.strip():
            raise ValueError("El CI no puede estar vacío")
        return v.strip()

    @field_validator("nombre", "apellido")
    @classmethod
    def validar_nombre(cls, v):
        nombre_pattern = re.compile(r"^[a-zA-ZáéíóúÁÉÍÓÚñÑ\s]+$")
        if not nombre_pattern.match(v.strip()):
            raise ValueError("Debe contener solo letras")
        if len(v.strip()) < 2:
            raise ValueError("Debe tener al menos 2 caracteres")
        if len(v.strip()) > 100:
            raise ValueError("No puede superar 100 caracteres")
        return v.strip().title()

    @field_validator("celular")
    @classmethod
    def validar_celular(cls, v):
        if v is not None:
            if not v.strip().isdigit():
                raise ValueError("El celular debe contener solo números")
        return v

    @field_validator("correo")
    @classmethod
    def validar_correo(cls, v):
        if not EMAIL_REGEX.match(v.strip()):
            raise ValueError("Correo inválido")
        return v.strip().lower()

class AdministrativoCreate(AdministrativoBase):
    id_usuario: int | None = None
    roles: list[int] = []

class AdministrativoBuscarResponse(BaseModel):
    id_usuario: int
    email: str
    ci: str | None = None
    extension: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    celular: str | None = None
    roles: list[str] = []
    es_administrativo: bool = False
    id_administrativo: int | None = None

class AdministrativoUpdate(BaseModel):
    ci: str | None = None
    extension: ExtensionEnum | None = None
    nombre: str | None = None
    apellido: str | None = None
    cargo: str | None = None
    correo: str | None = None
    celular: str | None = None
    estado: EstadoAdministrativoEnum | None = None
    roles: list[int] | None = None

class AdministrativoResponse(AdministrativoBase):
    id_administrativo: int
    id_usuario: int | None = None
    roles: list[str] = []
    usuario_creado: bool = False
    email_login: str | None = None
    password_inicial: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)