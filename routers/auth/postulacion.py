from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from jose import jwt, JWTError
from sqlalchemy.orm import Session
from database import get_db
from dependencies import SECRET_KEY, ALGORITHM
from models.persona import Persona
from models.alumno import Alumno
from schemas.solicitud import PostulacionCreate, PostulacionDocumentoCreate, PostulacionResponse, SolicitudCreate
from rate_limiter import check_rate_limit, check_rate_limit_postulacion, record_failed_attempt
from turnstile import verificar_turnstile
from routers.inscripciones.solicitudes import (
    _crear_solicitud_interna, _solicitud_a_response, _obtener_solicitud_con_docs,
    _subir_documento_interna, _build_docs_response,
)

router = APIRouter(prefix="/postulacion", tags=["Postulación pública"])

# Token de seguimiento de una postulación sin cuenta: firmado con la misma
# SECRET_KEY que los JWT de sesión pero con un scope propio, para que no se
# pueda confundir con (ni reusar como) un token de login real.
POSTULACION_SCOPE = "postulacion_publica"
POSTULACION_TOKEN_DIAS = 30


def _crear_token_postulacion(id_solicitud: int) -> str:
    exp = datetime.utcnow() + timedelta(days=POSTULACION_TOKEN_DIAS)
    return jwt.encode(
        {"id_solicitud": id_solicitud, "scope": POSTULACION_SCOPE, "exp": exp},
        SECRET_KEY, algorithm=ALGORITHM,
    )


def _verificar_token_postulacion(token: str, id_solicitud: int) -> None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=403, detail="Token de seguimiento inválido o vencido")
    if payload.get("scope") != POSTULACION_SCOPE or payload.get("id_solicitud") != id_solicitud:
        raise HTTPException(status_code=403, detail="Esta postulación no te pertenece")


def _postulacion_response(solicitud, token: str, db: Session) -> PostulacionResponse:
    return PostulacionResponse(
        id_solicitud=solicitud.id_solicitud,
        token=token,
        estado=solicitud.estado,
        docs_completados=sum(1 for d in solicitud.documentos if d.url_documento),
        docs_total=len(solicitud.documentos),
        documentos=_build_docs_response(solicitud.documentos, db),
    )


@router.post("/", response_model=PostulacionResponse, status_code=201)
def crear_postulacion(data: PostulacionCreate, request: Request, db: Session = Depends(get_db)):
    check_rate_limit_postulacion(request)

    if data.honeypot:
        record_failed_attempt(request)
        raise HTTPException(status_code=400, detail="Postulación inválida")

    remote_ip = request.client.host if request.client else None
    if not verificar_turnstile(data.turnstile_token, remote_ip):
        record_failed_attempt(request)
        raise HTTPException(status_code=400, detail="Verificación de seguridad fallida — intentá de nuevo")

    ci_norm = data.ci.strip() if data.ci else None
    pasaporte_norm = data.pasaporte.strip().upper() if data.pasaporte else None
    email_norm = data.email.strip().lower()

    persona = None
    if ci_norm:
        persona = db.query(Persona).filter(Persona.ci == ci_norm).first()
    if not persona and pasaporte_norm:
        persona = db.query(Persona).filter(Persona.pasaporte == pasaporte_norm).first()

    if persona and persona.correo != email_norm:
        record_failed_attempt(request)
        raise HTTPException(
            status_code=400,
            detail="Ya existe una persona registrada con ese CI/pasaporte pero con otro correo — contactá al administrador",
        )

    if not persona:
        email_en_uso = db.query(Persona).filter(Persona.correo == email_norm).first()
        if email_en_uso:
            record_failed_attempt(request)
            raise HTTPException(status_code=400, detail="Ya existe una persona registrada con ese correo electrónico")

    try:
        if not persona:
            persona = Persona(
                ci=ci_norm,
                pasaporte=pasaporte_norm,
                correo=email_norm,
                nombre=data.nombre.strip().title(),
                apellido=data.apellido.strip().title(),
                expedido=data.expedido.value if data.expedido else None,
                fecha_nacimiento=data.fecha_nacimiento,
                genero=data.genero.value if data.genero else None,
                celular=data.celular.strip() if data.celular else None,
                direccion=data.direccion.strip() if data.direccion else None,
            )
            db.add(persona)
            db.flush()

        # Reusar el Alumno si esta persona ya tenía uno (postulación anterior,
        # o ya es docente/administrativo y recién ahora también postula como
        # alumno) — nunca recrearlo.
        alumno = db.query(Alumno).filter(Alumno.id_persona == persona.id_persona).first()
        if not alumno:
            alumno = Alumno(
                id_persona=persona.id_persona,
                numero_registro=data.numero_registro.strip() if data.numero_registro else None,
            )
            db.add(alumno)
            db.flush()

        solicitud_data = SolicitudCreate(
            id_programa_version_edicion=data.id_programa_version_edicion,
            id_modalidad_academica=data.id_modalidad_academica,
            id_carrera=data.id_carrera,
            id_tipo_descuento=data.id_tipo_descuento,
            motivo=data.motivo,
        )
        solicitud, _tipo_codigo = _crear_solicitud_interna(
            alumno.id_alumno, solicitud_data, db, permitir_no_en_curso=True
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al crear la postulación")

    token = _crear_token_postulacion(solicitud.id_solicitud)
    return _postulacion_response(solicitud, token, db)


@router.post("/{id_solicitud}/documentos/{id_doc}", response_model=PostulacionResponse)
def subir_documento_postulacion(
    id_solicitud: int, id_doc: int, data: PostulacionDocumentoCreate, request: Request, db: Session = Depends(get_db),
):
    check_rate_limit(request)
    _verificar_token_postulacion(data.token, id_solicitud)
    solicitud = _obtener_solicitud_con_docs(id_solicitud, db)
    solicitud = _subir_documento_interna(solicitud, id_doc, data.url_documento, None, db)
    return _postulacion_response(solicitud, data.token, db)
