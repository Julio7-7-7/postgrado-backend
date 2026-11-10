from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from datetime import datetime, date
from schemas.enums import GeneroEnum, ExpedidoEnum, validar_edad_minima, validar_numero_registro

class AlumnoBase(BaseModel):
    ci: str | None = None
    pasaporte: str | None = None
    numero_registro: str | None = None
    expedido: ExpedidoEnum | None = None
    nombre: str
    apellido: str
    fecha_nacimiento: date | None = None
    genero: GeneroEnum | None = None
    celular: str | None = None
    correo: str
    direccion: str | None = None

    @model_validator(mode="after")
    def validar_documento(self):
        if not self.ci and not self.pasaporte:
            raise ValueError("Debe proporcionar al menos CI o pasaporte")
        return self

    @field_validator("fecha_nacimiento")
    @classmethod
    def validar_edad(cls, v):
        return validar_edad_minima(v) if v else v

    @field_validator("ci")
    @classmethod
    def validar_ci(cls, v):
        if v and len(v.strip()) < 5:
            raise ValueError("El CI debe tener al menos 5 caracteres")
        return v.strip() if v else v

    @field_validator("pasaporte")
    @classmethod
    def validar_pasaporte(cls, v):
        if v and len(v.strip()) < 5:
            raise ValueError("El pasaporte debe tener al menos 5 caracteres")
        return v.strip().upper() if v else v

    @field_validator("nombre", "apellido")
    @classmethod
    def validar_nombre(cls, v):
        if len(v.strip()) < 2:
            raise ValueError("Debe tener al menos 2 caracteres")
        if len(v.strip()) > 100:
            raise ValueError("No puede superar 100 caracteres")
        return v.strip().title()

    @field_validator("correo")
    @classmethod
    def validar_correo(cls, v):
        if "@" not in v:
            raise ValueError("Correo inválido")
        return v.strip().lower()

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)

class AlumnoCreate(AlumnoBase):
    genero: GeneroEnum
    confirmar_vinculo: bool = False


class AlumnoUpdate(BaseModel):
    ci: str | None = None
    pasaporte: str | None = None
    numero_registro: str | None = None
    expedido: ExpedidoEnum | None = None
    nombre: str | None = None
    apellido: str | None = None
    fecha_nacimiento: date | None = None
    genero: GeneroEnum | None = None
    celular: str | None = None
    correo: str | None = None
    direccion: str | None = None

    @field_validator("fecha_nacimiento", mode="before")
    @classmethod
    def parse_fecha(cls, v):
        if isinstance(v, str) and "T" in v:
            return v.split("T")[0]
        return v

    @field_validator("fecha_nacimiento")
    @classmethod
    def validar_edad(cls, v):
        return validar_edad_minima(v) if v else v

    @field_validator("ci")
    @classmethod
    def validar_ci(cls, v):
        if v is not None and len(v.strip()) < 5:
            raise ValueError("El CI debe tener al menos 5 caracteres")
        return v.strip() if v else v

    @field_validator("pasaporte")
    @classmethod
    def validar_pasaporte(cls, v):
        if v is not None and len(v.strip()) < 5:
            raise ValueError("El pasaporte debe tener al menos 5 caracteres")
        return v.strip().upper() if v else v

    @field_validator("nombre", "apellido")
    @classmethod
    def validar_nombre(cls, v):
        if v is None:
            return v
        if len(v.strip()) < 2:
            raise ValueError("Debe tener al menos 2 caracteres")
        if len(v.strip()) > 100:
            raise ValueError("No puede superar 100 caracteres")
        return v.strip().title()

    @field_validator("correo")
    @classmethod
    def validar_correo(cls, v):
        if v is not None and "@" not in v:
            raise ValueError("Correo inválido")
        return v.strip().lower() if v else v

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)

class AlumnoBuscarResponse(BaseModel):
    id_usuario: int | None = None
    email: str
    ci: str | None = None
    pasaporte: str | None = None
    expedido: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    fecha_nacimiento: date | None = None
    genero: str | None = None
    celular: str | None = None
    direccion: str | None = None
    roles: list[str] = []
    es_alumno: bool = False
    id_alumno: int | None = None


class AlumnoResponse(BaseModel):
    ci: str | None = None
    pasaporte: str | None = None
    numero_registro: str | None = None
    expedido: ExpedidoEnum | None = None
    nombre: str
    apellido: str
    fecha_nacimiento: date | None = None
    genero: GeneroEnum | None = None
    celular: str | None = None
    correo: str
    direccion: str | None = None
    id_alumno: int
    id_usuario: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)