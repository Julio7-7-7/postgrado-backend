from datetime import datetime, date
from decimal import Decimal
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator
from schemas.alumno import AlumnoBase, AlumnoResponse
from schemas.modalidad_academica import ModalidadAcademicaResponse
from schemas.carrera import CarreraResponse
from schemas.programa_version_edicion import ProgramaVersionEdicionResponse
from schemas.tipo_descuento import TipoDescuentoResponse
from schemas.control_documentacion import ControlDocumentacionResponse
from schemas.enums import validar_numero_registro

class EstadoDetalleAlumnoEnum(str, Enum):
    postulante = "postulante"
    observado = "observado"
    inscrito = "inscrito"
    incorporado = "incorporado"
    finalizado = "finalizado"
    graduado = "graduado"
    retirado = "retirado"

class DetalleProgramaAlumnoBase(BaseModel):
    id_programa_version_edicion: int
    id_alumno: int
    id_modalidad_academica: int
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    descuento_aplicado: Decimal = Decimal("0.00")
    id_modulo_inicio: int | None = None
    modulo_inicio: int = 1
    estado: EstadoDetalleAlumnoEnum = EstadoDetalleAlumnoEnum.postulante
    es_incorporacion: bool = False
    numero_titulo_provision: str | None = None
    numero_formulario_descuento: str | None = None
    fecha_inscripcion: date | None = None

    @field_validator("descuento_aplicado")
    @classmethod
    def validar_descuento(cls, v):
        if v < 0 or v > 100:
            raise ValueError("El descuento debe estar entre 0 y 100")
        return v

    def check_sin_espacios(self, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
        return v or None

class DetalleProgramaAlumnoCreate(DetalleProgramaAlumnoBase):
    numero_registro: str | None = None
    justificacion_deuda: str | None = None

    @field_validator("numero_registro")
    @classmethod
    def validar_numero_registro_campo(cls, v):
        return validar_numero_registro(v)

class DetalleProgramaAlumnoHistoricoCreate(BaseModel):
    """Carga histórica (backfill): crea/inscribe un alumno en una edición ya cerrada.
    A diferencia del alta normal, ninguno de estos dos campos es obligatorio — la
    carga histórica tolera datos incompletos (registros viejos "sucios")."""
    id_programa_version_edicion: int
    id_modalidad_academica: int
    id_carrera: int | None = None
    numero_titulo_provision: str | None = None
    fecha_inscripcion: date | None = None
    estado: EstadoDetalleAlumnoEnum = EstadoDetalleAlumnoEnum.inscrito
    alumno: AlumnoBase

class DetalleProgramaAlumnoUpdate(BaseModel):
    id_modalidad_academica: int | None = None
    id_carrera: int | None = None
    id_tipo_descuento: int | None = None
    id_modulo_inicio: int | None = None
    modulo_inicio: int | None = None
    estado: EstadoDetalleAlumnoEnum | None = None
    numero_titulo_provision: str | None = None
    numero_formulario_descuento: str | None = None
    fecha_inscripcion: date | None = None
    motivo: str | None = None

class RetirarRequest(BaseModel):
    motivo: str | None = None  # autoservicio: opcional, no se infla el flujo del alumno

class CarpetaFisicaRequest(BaseModel):
    recibida: bool

class RetiroAdministrativoRequest(BaseModel):
    motivo: str = Field(min_length=1)  # admin: obligatorio
    respaldo: str | None = None  # opcional: solo el motivo es obligatorio

class DetalleProgramaAlumnoResponse(DetalleProgramaAlumnoBase):
    id_detalle_programa_alumno: int
    alumno: AlumnoResponse
    modalidad_academica: ModalidadAcademicaResponse
    carrera: CarreraResponse | None = None
    programa_version_edicion: ProgramaVersionEdicionResponse | None = None
    tipo_descuento: TipoDescuentoResponse | None = None
    control_documentacion: list[ControlDocumentacionResponse] = []
    inscripcion_confirmada: bool = False
    beca_confirmada: bool = False
    fecha_confirmacion_inscripcion: datetime | None = None
    carpeta_fisica_recibida: bool = False
    fecha_recepcion_carpeta: datetime | None = None
    fecha_limite_carpeta_fisica: date | None = None
    dias_restantes_carpeta_fisica: int | None = None
    dias_totales_plazo_carpeta_fisica: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AlumnoBasico(BaseModel):
    id_alumno: int
    nombre: str
    apellido: str
    ci: str | None = None
    numero_registro: str | None = None
    expedido: str | None = None
    correo: str | None = None
    celular: str | None = None


class InscripcionEdicionItem(BaseModel):
    id_detalle_programa_alumno: int
    alumno: AlumnoBasico
    estado: str
    modalidad: str
    id_carrera: int | None = None
    carrera: str | None = None
    descuento_aplicado: float
    tipo_descuento: str | None = None
    id_modulo_inicio: int | None = None
    modulo_inicio: int
    es_incorporacion: bool = False
    numero_titulo_provision: str | None = None
    numero_formulario_descuento: str | None = None
    fecha_inscripcion: str | None = None
    carga_historica: bool = False
    docs_completados: int
    docs_total: int


class PaginatedInscripcionesResponse(BaseModel):
    items: list[InscripcionEdicionItem]
    total: int
    page: int
    per_page: int
    pages: int


class FormularioDescuentoUpdate(BaseModel):
    numero_formulario_descuento: str | None = None

    @field_validator("numero_formulario_descuento")
    @classmethod
    def _normalizar(cls, v: str | None) -> str | None:
        if v is None:
            return None
        normalizado = v.strip()
        return normalizado or None
