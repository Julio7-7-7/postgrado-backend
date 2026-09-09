import re
from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from enum import Enum
from schemas.enums import GeneroEnum

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

class EstadoDocenteEnum(str, Enum):
    activo = "activo"
    inactivo = "inactivo"

class ExtensionEnum(str, Enum):
    lp = "LP"
    cb = "CB"
    sc = "SC"
    ch = "CH"
    oru = "OR"
    pt = "PT"
    trj = "TRJ"
    bn = "BN"
    pd = "PD"

class GradoEnum(str, Enum):
    dr = "Dr."
    msc = "MSc."
    mg = "Mg."
    esp = "Esp."
    ing = "Ing."
    lic = "Lic."
    otro = "Otro"

class DocenteBase(BaseModel):
    ci: str
    nombre: str
    apellido: str
    genero: GeneroEnum | None = None
    extension: ExtensionEnum | None = None
    grado: GradoEnum | None = None
    titulo: str | None = None
    celular: str | None = None
    correo: str
    estado: EstadoDocenteEnum = EstadoDocenteEnum.activo

    @field_validator("ci")
    @classmethod
    def validar_ci(cls, v):
        if not v.strip().isdigit():
            raise ValueError("El CI debe contener solo números")
        if len(v.strip()) < 5:
            raise ValueError("El CI debe tener al menos 5 caracteres")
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

class DocenteCreate(DocenteBase):
    id_usuario: int | None = None

class DocenteBuscarResponse(BaseModel):
    id_usuario: int
    email: str
    ci: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    genero: str | None = None
    celular: str | None = None
    roles: list[str] = []
    es_docente: bool = False
    id_docente: int | None = None

class DocenteUpdate(BaseModel):
    ci: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    genero: GeneroEnum | None = None
    extension: ExtensionEnum | None = None
    grado: GradoEnum | None = None
    titulo: str | None = None
    celular: str | None = None
    correo: str | None = None
    estado: EstadoDocenteEnum | None = None

class DocenteResponse(DocenteBase):
    id_docente: int
    id_usuario: int | None = None
    tiene_modulos_activos: bool = False
    usuario_creado: bool = False
    email_login: str | None = None
    password_inicial: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)