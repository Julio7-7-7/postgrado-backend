from datetime import datetime, date
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from schemas.enums import GeneroEnum, ExpedidoEnum, validar_edad_minima, validar_numero_registro


class SolicitudCreate(BaseModel):
    id_programa_version_edicion: int | None = None
    id_modalidad_academica: int | None = None
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    numero_registro: str | None = None
    motivo: str | None = None
    url_documento: str = ""
    id_requisito: int | None = None

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)


class PostulacionCreate(BaseModel):
    """Postulación pública (sin login): datos de persona + la solicitud de
    incorporación en un solo paso. No lleva password — la cuenta se asigna
    recién cuando adm_informático acepta la documentación (ver
    routers/auth/postulacion.py)."""
    # datos personales
    email: str | None = None
    ci: str | None = None
    pasaporte: str | None = None
    nombre: str
    apellido: str
    numero_registro: str | None = None
    expedido: ExpedidoEnum | None = None
    fecha_nacimiento: date | None = None
    genero: GeneroEnum
    celular: str | None = None
    direccion: str | None = None
    honeypot: str | None = None
    turnstile_token: str | None = None
    # solicitud de incorporación
    id_programa_version_edicion: int
    id_modalidad_academica: int
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    motivo: str | None = None

    @model_validator(mode="after")
    def validar_documento(self):
        if not self.ci and not self.pasaporte:
            raise ValueError("Debe proporcionar al menos CI o pasaporte")
        return self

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

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)


class PostulacionDocumentoCreate(BaseModel):
    token: str
    url_documento: str


class AprobarSolicitudRequest(BaseModel):
    id_programa_version_edicion: int | None = None
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    id_modulo_inicio: int | None = None
    motivo: str = ""
    justificacion_deuda: str | None = None


class SolicitudAdminCreate(BaseModel):
    id_alumno: int
    id_programa_version_edicion: int | None = None
    id_modalidad_academica: int | None = None
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    id_modulo_inicio: int | None = None
    numero_registro: str | None = None
    motivo: str | None = None
    justificacion_deuda: str | None = None

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)


class DocumentoSolicitudResponse(BaseModel):
    id_solicitud_documento: int
    id_requisito: int
    nombre_requisito: str = ""
    url_documento: str
    estado: str
    fecha_entrega: datetime | None = None
    subido_por_id_usuario: int | None = None
    subido_por: str | None = None

    model_config = ConfigDict(from_attributes=True)


class PostulacionResponse(BaseModel):
    id_solicitud: int
    token: str
    estado: str
    docs_completados: int
    docs_total: int
    documentos: list[DocumentoSolicitudResponse]


class SolicitudIncorporacionResponse(BaseModel):
    id_solicitud: int
    id_programa_version_edicion: int
    id_modalidad_academica: int
    id_tipo_descuento: int | None = None
    id_carrera: int | None = None

    model_config = ConfigDict(from_attributes=True)


class SolicitudMigracionResponse(BaseModel):
    id_solicitud: int
    id_edicion_destino: int
    motivo: str

    model_config = ConfigDict(from_attributes=True)


class SolicitudResponse(BaseModel):
    id_solicitud: int
    id_tipo_solicitud: int
    tipo_codigo: str = ""
    id_alumno: int
    id_detalle_origen: int | None = None
    estado: str
    motivo: str | None = None
    motivo_rechazo: str | None = None
    created_at: datetime
    updated_at: datetime
    docs_completados: int = 0
    docs_total: int = 0
    creado_por_id_usuario: int | None = None
    creado_por: str | None = None
    documentos: list[DocumentoSolicitudResponse] = []
    incorporacion: SolicitudIncorporacionResponse | None = None
    migracion: SolicitudMigracionResponse | None = None

    model_config = ConfigDict(from_attributes=True)


class SolicitudConDetalle(BaseModel):
    tipo_creacion: str = "solicitud"
    id_solicitud: int | None = None
    id_tipo_solicitud: int
    tipo_codigo: str = ""
    id_alumno: int | None = None
    alumno_nombre: str | None = None
    alumno_apellido: str | None = None
    alumno_ci: str | None = None
    estado: str
    motivo: str | None = None
    motivo_rechazo: str | None = None
    id_detalle_origen: int | None = None
    id_detalle_programa_alumno: int | None = None
    edicion_numero: int | None = None
    edicion_anio: int | None = None
    edicion_semestre: int | None = None
    programa_nombre: str | None = None
    dpa_estado: str | None = None
    dpa_modulo_inicio: int | None = None
    dpa_id_modulo_inicio: int | None = None
    creado_por_id_usuario: int | None = None
    creado_por: str | None = None
    revisado_por_id_usuario: int | None = None
    revisado_por: str | None = None
    fecha_revision: datetime | None = None
    created_at: datetime
    docs_completados: int = 0
    docs_total: int = 0
    documentos: list[DocumentoSolicitudResponse] = []
    incorporacion: SolicitudIncorporacionResponse | None = None
    migracion: SolicitudMigracionResponse | None = None

    model_config = ConfigDict(from_attributes=True)


class PreviewMigracionResponse(BaseModel):
    alumno: dict
    origen: dict
    destino: dict
    resumen: dict


class ModuloPendiente(BaseModel):
    id_modulo: int
    nombre_modulo: str
    orden_origen: int


class ModuloCoincidencia(BaseModel):
    id_modulo: int
    nombre_modulo: str
    orden_origen: int
    disponible: bool = False
    estado_destino: str | None = None
    posicion_destino: int | None = None


class DestinoRecomendado(BaseModel):
    id_programa_version_edicion: int
    edicion: int | None = None
    semestre: int | None = None
    anio: int | None = None
    estado: str = ""
    modalidad: str | None = None
    precio: float | None = None
    cupo_maximo: int | None = None
    cupo_disponible: int | None = None
    fecha_inicio: date | None = None
    afinidad_pct: int = 0
    aprovechables: int = 0
    pendientes: int = 0
    coincidencias: list[ModuloCoincidencia] = []
    recomendado: bool = False
    motivo_recomendacion: str = ""


class DestinosRecomendadosResponse(BaseModel):
    id_solicitud: int
    id_alumno: int | None = None
    alumno_nombre: str | None = None
    alumno_apellido: str | None = None
    modulo_inicio_origen: int | None = None
    pendientes: list[ModuloPendiente] = []
    destinos: list[DestinoRecomendado] = []


class NotaCandidato(BaseModel):
    modulo_nombre: str
    modulo_orden: int
    nota: float
    calificacion: str | None = None


class CandidatoMigracion(BaseModel):
    id_alumno: int
    alumno_nombre: str | None = None
    alumno_apellido: str | None = None
    alumno_ci: str | None = None
    alumno_numero_registro: str | None = None
    id_detalle_programa_alumno: int
    id_programa_version_edicion: int
    dpa_estado: str = ""
    programa_nombre: str | None = None
    foto: str | None = None
    edicion_numero: int | None = None
    edicion_anio: int | None = None
    edicion_semestre: int | None = None
    edicion_estado: str = ""
    notas: list[NotaCandidato] = []
    id_solicitud_en_curso: int | None = None
    estado_solicitud_en_curso: str | None = None
    docs_completados: int = 0
    docs_total: int = 0


class CandidatoReincorporacion(BaseModel):
    id_alumno: int
    alumno_nombre: str | None = None
    alumno_apellido: str | None = None
    alumno_ci: str | None = None
    alumno_numero_registro: str | None = None
    id_detalle_programa_alumno: int
    id_programa_version_edicion: int
    programa_nombre: str | None = None
    foto: str | None = None
    edicion_numero: int | None = None
    edicion_anio: int | None = None
    edicion_semestre: int | None = None
    edicion_estado: str = ""
    id_solicitud_en_curso: int | None = None
    estado_solicitud_en_curso: str | None = None
    docs_completados: int = 0
    docs_total: int = 0
