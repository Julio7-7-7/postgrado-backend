from pydantic import BaseModel


class PersonaCombinadaResponse(BaseModel):
    tipo: str  # alumno | docente | administrativo
    id_persona: int
    ci: str | None = None
    pasaporte: str | None = None
    correo: str | None = None
    nombre: str | None = None
    apellido: str | None = None
    celular: str | None = None
    cargo: str | None = None
    grado: str | None = None
    titulo: str | None = None
    estado: str | None = None
    id_usuario: int | None = None
    email_login: str | None = None
    activo: bool | None = None
    roles: list[str] = []


class PaginatedPersonasResponse(BaseModel):
    items: list[PersonaCombinadaResponse]
    total: int
    page: int
    per_page: int
    pages: int