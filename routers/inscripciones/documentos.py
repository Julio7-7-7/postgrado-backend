from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from datetime import date
from pydantic import BaseModel
import math
from database import get_db
from dependencies import get_current_user, require_permiso
from models.control_documentacion import ControlDocumentacion
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.alumno import Alumno
from models.persona import Persona
from schemas.control_documentacion import ControlDocumentacionCreate, ControlDocumentacionUpdate, ControlDocumentacionResponse, PaginatedControlDocumentacionResponse
from schemas.auth import UserResponse
from routers._utils import guardar_documento_base64, eliminar_foto, es_alumno_actual, nombres_usuarios_batch

router = APIRouter(
    prefix="/control-documentacion",
    tags=["Control Documentacion"],
    dependencies=[Depends(get_current_user)]
)


class SubirDocumentoRequest(BaseModel):
    url_documento: str


class AprobarTodosRequest(BaseModel):
    ids: list[int] | None = None


def _permiso_por_origen(origen: str) -> str:
    return "documentos.aprobar_beca" if origen == "beca" else "documentos.aprobar_inscripcion"


def _tiene_permiso(current_user: UserResponse, codigo: str) -> bool:
    return any(p.codigo == codigo for p in current_user.permisos)


def _verificar_ownership_detalle(id_detalle: int, current_user: UserResponse, db: Session):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle,
        DetalleProgramaAlumno.id_alumno == current_user.id_profile,
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    return detalle


@router.get("/mis-documentos/{id_detalle}", response_model=list[ControlDocumentacionResponse])
def mis_documentos(id_detalle: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    _verificar_ownership_detalle(id_detalle, current_user, db)
    return db.query(ControlDocumentacion).options(
        joinedload(ControlDocumentacion.requisito)
    ).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id_detalle
    ).all()


@router.post("/{id}/subir-documento", response_model=ControlDocumentacionResponse)
def subir_documento(id: int, data: SubirDocumentoRequest, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    control = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_control_documentacion == id
    ).first()
    if not control:
        raise HTTPException(status_code=404, detail="No encontrado")

    _verificar_ownership_detalle(control.id_detalle_programa_alumno, current_user, db)

    if control.estado == "aceptado":
        raise HTTPException(status_code=400, detail="El documento ya fue aceptado")

    if control.url_documento:
        eliminar_foto(control.url_documento)

    url = guardar_documento_base64(data.url_documento, "documentos")
    control.url_documento = url
    control.estado = "entregado"
    control.fecha_entrega = date.today()
    control.observaciones = None
    db.commit()
    db.refresh(control)
    return control


@router.post("/", response_model=ControlDocumentacionResponse, status_code=201)
def crear(data: ControlDocumentacionCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("documentos.revisar"))):
    existente = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == data.id_detalle_programa_alumno,
        ControlDocumentacion.id_requisito == data.id_requisito
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un control para ese requisito y alumno")
    payload = data.model_dump()
    payload["estado"] = "pendiente"
    payload["url_documento"] = None
    nuevo = ControlDocumentacion(**payload)
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return nuevo


@router.get("/", response_model=PaginatedControlDocumentacionResponse)
def listar(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    search: str | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("documentos.revisar")),
):
    query = db.query(ControlDocumentacion).options(
        joinedload(ControlDocumentacion.requisito)
    )

    if search:
        like = f"%{search}%"
        query = query.join(
            DetalleProgramaAlumno,
            ControlDocumentacion.id_detalle_programa_alumno == DetalleProgramaAlumno.id_detalle_programa_alumno
        ).join(
            Alumno,
            DetalleProgramaAlumno.id_alumno == Alumno.id_alumno
        ).join(
            Persona, Alumno.id_persona == Persona.id_persona
        ).filter(
            Persona.nombre.ilike(like) | Persona.apellido.ilike(like) | Persona.ci.ilike(like)
            | Persona.celular.ilike(like) | Alumno.numero_registro.ilike(like)
        )

    total = query.count()
    pages = math.ceil(total / per_page) if total else 0
    offset = (page - 1) * per_page
    items = query.order_by(ControlDocumentacion.id_control_documentacion).offset(offset).limit(per_page).all()

    return PaginatedControlDocumentacionResponse(
        items=_serializar_controles(db, items), total=total, page=page, per_page=per_page, pages=pages
    )


@router.get("/{id}", response_model=ControlDocumentacionResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("documentos.revisar"))):
    control = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_control_documentacion == id
    ).first()
    if not control:
        raise HTTPException(status_code=404, detail="No encontrado")
    return _serializar_controles(db, [control])[0]


@router.get("/alumno/{id_detalle}", response_model=list[ControlDocumentacionResponse])
def listar_por_alumno(id_detalle: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("documentos.revisar"))):
    return _serializar_controles(db, db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id_detalle
    ).all())


def _serializar_controles(db: Session, controles) -> list[dict]:
    nombres = nombres_usuarios_batch(db, {c.revisado_por_id_usuario for c in controles if c.revisado_por_id_usuario})
    return [
        {
            **ControlDocumentacionResponse.model_validate(c).model_dump(),
            "revisado_por": nombres.get(c.revisado_por_id_usuario),
        }
        for c in controles
    ]


@router.post("/aprobar-todos/{id_detalle}", response_model=list[ControlDocumentacionResponse])
def aprobar_todos(id_detalle: int, data: AprobarTodosRequest | None = None, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if detalle and es_alumno_actual(current_user, detalle.id_alumno, db):
        raise HTTPException(status_code=403, detail="No podés aprobar tu propia documentación")

    origenes_permitidos = [
        o for o in ("inscripcion", "beca") if _tiene_permiso(current_user, _permiso_por_origen(o))
    ]
    if not origenes_permitidos:
        raise HTTPException(status_code=403, detail="Permiso denegado: no podés aprobar documentos")

    controles = db.query(ControlDocumentacion).options(
        joinedload(ControlDocumentacion.requisito)
    ).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id_detalle,
        ControlDocumentacion.estado.in_(["pendiente", "entregado"]),
        ControlDocumentacion.origen.in_(origenes_permitidos),
    ).all()

    if data and data.ids:
        ids_validos = {c.id_control_documentacion for c in controles}
        ids = [i for i in data.ids if i in ids_validos]
        if not ids:
            raise HTTPException(status_code=400, detail="No hay documentos pendientes por aprobar")
        controles = [c for c in controles if c.id_control_documentacion in ids]
    elif not controles:
        raise HTTPException(status_code=400, detail="No hay documentos pendientes por aprobar")

    hoy = date.today()
    for c in controles:
        c.estado = "aceptado"
        c.fecha_revision = hoy
        c.observaciones = None
        c.revisado_por_id_usuario = current_user.id_usuario
    db.commit()

    for c in controles:
        db.refresh(c)
    return _serializar_controles(db, controles)


@router.patch("/{id}", response_model=ControlDocumentacionResponse)
def editar(id: int, data: ControlDocumentacionUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    control = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_control_documentacion == id
    ).first()
    if not control:
        raise HTTPException(status_code=404, detail="No encontrado")

    permiso_necesario = _permiso_por_origen(control.origen)
    if not _tiene_permiso(current_user, permiso_necesario):
        raise HTTPException(status_code=403, detail=f"Permiso denegado: se requiere '{permiso_necesario}'")

    if data.estado in ["aceptado", "rechazado"]:
        detalle = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == control.id_detalle_programa_alumno
        ).first()
        if detalle and es_alumno_actual(current_user, detalle.id_alumno, db):
            raise HTTPException(status_code=403, detail="No podés aprobar o rechazar tu propia documentación")
        if not data.fecha_revision:
            data.fecha_revision = date.today()
        if data.estado == "rechazado" and not data.observaciones:
            raise HTTPException(status_code=400, detail="Debe proporcionar observaciones al rechazar un documento")

    if data.estado == "entregado" and not control.url_documento:
        raise HTTPException(status_code=400, detail="El estado 'entregado' se registra cuando el estudiante sube el documento")

    if data.estado == "entregado" and not data.fecha_entrega:
        data.fecha_entrega = date.today()

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(control, key, value)
    if data.estado in ("aceptado", "rechazado"):
        control.revisado_por_id_usuario = current_user.id_usuario
    db.commit()
    db.refresh(control)

    return _serializar_controles(db, [control])[0]

