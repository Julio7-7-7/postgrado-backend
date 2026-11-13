import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import require_permiso
from models.compromiso_pago import CompromisoPago
from models.compromiso_pago_version import CompromisoPagoVersion
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.plantilla_compromiso_pago import PlantillaCompromisoPago
from routers._utils import nombres_usuarios_batch
from routers.compromisos_pago._merge import construir_contexto_merge
from schemas.compromiso_pago import (
    ContextoMergeResponse,
    CompromisoPagoCreate,
    CompromisoPagoUpdate,
    CompromisoPagoAnular,
    CompromisoPagoResponse,
    CompromisoPagoVersionResponse,
)
from schemas.auth import UserResponse
from .word_export import generar_docx

router = APIRouter(
    prefix="/compromisos-pago",
    tags=["Compromisos de Pago"],
    dependencies=[Depends(require_permiso("compromisos_pago.gestionar"))],
)

_TOKEN_RE = re.compile(r"\{\{(\w+)\}\}")


def _reemplazar_tokens(contenido: str, campos: dict[str, str]) -> str:
    return _TOKEN_RE.sub(lambda m: campos.get(m.group(1), m.group(0)), contenido)


def _cargar_con_relations(query):
    return query.options(
        joinedload(CompromisoPago.detalle_programa_alumno),
        joinedload(CompromisoPago.versiones),
    )


def _a_response(db: Session, compromiso: CompromisoPago) -> CompromisoPagoResponse:
    detalle = compromiso.detalle_programa_alumno
    persona = detalle.alumno.persona
    ultima = compromiso.versiones[-1] if compromiso.versiones else None
    return CompromisoPagoResponse(
        id_compromiso_pago=compromiso.id_compromiso_pago,
        id_detalle_programa_alumno=compromiso.id_detalle_programa_alumno,
        alumno_nombre=f"{persona.apellido} {persona.nombre}",
        programa_nombre=detalle.programa_version_edicion.programa_version.programa.nombre_programa,
        estado=compromiso.estado,
        motivo_anulacion=compromiso.motivo_anulacion,
        numero_version_actual=ultima.numero_version if ultima else 0,
        contenido_html=ultima.contenido_html if ultima else "",
        created_at=compromiso.created_at,
        updated_at=compromiso.updated_at,
    )


@router.get("/contexto-merge/{id_detalle_programa_alumno}", response_model=ContextoMergeResponse)
def contexto_merge(id_detalle_programa_alumno: int, db: Session = Depends(get_db)):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle_programa_alumno
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    campos = construir_contexto_merge(db, id_detalle_programa_alumno)
    id_tipo_programa = detalle.programa_version_edicion.programa_version.programa.id_tipo_programa
    plantilla = db.query(PlantillaCompromisoPago).filter(
        PlantillaCompromisoPago.id_tipo_programa == id_tipo_programa,
        PlantillaCompromisoPago.id_tipo_descuento == detalle.id_tipo_descuento,
        PlantillaCompromisoPago.estado == "activo",
    ).first()
    existente = db.query(CompromisoPago).filter(
        CompromisoPago.id_detalle_programa_alumno == id_detalle_programa_alumno
    ).first()
    return ContextoMergeResponse(
        campos=campos,
        id_plantilla_sugerida=plantilla.id_plantilla_compromiso_pago if plantilla else None,
        contenido_sugerido=_reemplazar_tokens(plantilla.contenido_html, campos) if plantilla else None,
        id_compromiso_pago_existente=existente.id_compromiso_pago if existente else None,
    )


@router.get("/", response_model=list[CompromisoPagoResponse])
def listar(db: Session = Depends(get_db)):
    compromisos = _cargar_con_relations(db.query(CompromisoPago)).order_by(
        CompromisoPago.created_at.desc()
    ).all()
    return [_a_response(db, c) for c in compromisos]


@router.post("/{id_detalle_programa_alumno}", response_model=CompromisoPagoResponse, status_code=201)
def crear(
    id_detalle_programa_alumno: int,
    data: CompromisoPagoCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("compromisos_pago.gestionar")),
):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle_programa_alumno
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    existente = db.query(CompromisoPago).filter(
        CompromisoPago.id_detalle_programa_alumno == id_detalle_programa_alumno
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un compromiso de pago para esta inscripción")

    nuevo = CompromisoPago(
        id_detalle_programa_alumno=id_detalle_programa_alumno,
        id_plantilla_origen=data.id_plantilla_origen,
    )
    db.add(nuevo)
    db.flush()
    db.add(CompromisoPagoVersion(
        id_compromiso_pago=nuevo.id_compromiso_pago,
        numero_version=1,
        contenido_html=data.contenido_html,
        id_usuario=current_user.id_usuario,
    ))
    db.commit()
    return _a_response(db, _cargar_con_relations(db.query(CompromisoPago)).filter(
        CompromisoPago.id_compromiso_pago == nuevo.id_compromiso_pago
    ).first())


@router.patch("/{id}", response_model=CompromisoPagoResponse)
def editar(
    id: int,
    data: CompromisoPagoUpdate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("compromisos_pago.gestionar")),
):
    compromiso = _cargar_con_relations(db.query(CompromisoPago)).filter(
        CompromisoPago.id_compromiso_pago == id
    ).first()
    if not compromiso:
        raise HTTPException(status_code=404, detail="No encontrado")
    if compromiso.estado == "anulado":
        raise HTTPException(status_code=400, detail="El compromiso está anulado, no se puede editar")

    siguiente_numero = (compromiso.versiones[-1].numero_version if compromiso.versiones else 0) + 1
    db.add(CompromisoPagoVersion(
        id_compromiso_pago=id,
        numero_version=siguiente_numero,
        contenido_html=data.contenido_html,
        id_usuario=current_user.id_usuario,
    ))
    db.commit()
    db.refresh(compromiso)
    return _a_response(db, compromiso)


@router.get("/{id}/versiones", response_model=list[CompromisoPagoVersionResponse])
def listar_versiones(id: int, db: Session = Depends(get_db)):
    versiones = db.query(CompromisoPagoVersion).filter(
        CompromisoPagoVersion.id_compromiso_pago == id
    ).order_by(CompromisoPagoVersion.numero_version).all()
    nombres = nombres_usuarios_batch(db, {v.id_usuario for v in versiones})
    return [
        CompromisoPagoVersionResponse(
            id_compromiso_pago_version=v.id_compromiso_pago_version,
            numero_version=v.numero_version,
            contenido_html=v.contenido_html,
            id_usuario=v.id_usuario,
            usuario_nombre=nombres.get(v.id_usuario, "—"),
            created_at=v.created_at,
        )
        for v in versiones
    ]


@router.patch("/{id}/anular", response_model=CompromisoPagoResponse)
def anular(
    id: int,
    data: CompromisoPagoAnular,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("compromisos_pago.gestionar")),
):
    compromiso = _cargar_con_relations(db.query(CompromisoPago)).filter(
        CompromisoPago.id_compromiso_pago == id
    ).first()
    if not compromiso:
        raise HTTPException(status_code=404, detail="No encontrado")
    if compromiso.estado == "anulado":
        raise HTTPException(status_code=400, detail="Ya está anulado")

    motivo = (data.motivo_anulacion or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="El motivo de la anulación es obligatorio")

    from datetime import datetime
    compromiso.estado = "anulado"
    compromiso.motivo_anulacion = motivo
    compromiso.anulado_por_id_usuario = current_user.id_usuario
    compromiso.anulado_fecha = datetime.utcnow()
    db.commit()
    db.refresh(compromiso)
    return _a_response(db, compromiso)


@router.get("/{id}/exportar-word")
def exportar_word(id: int, db: Session = Depends(get_db)):
    compromiso = _cargar_con_relations(db.query(CompromisoPago)).filter(
        CompromisoPago.id_compromiso_pago == id
    ).first()
    if not compromiso or not compromiso.versiones:
        raise HTTPException(status_code=404, detail="No encontrado")

    ultima = compromiso.versiones[-1]
    buffer = generar_docx(ultima.contenido_html)
    nombre_archivo = f"compromiso-pago-{id}.docx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{nombre_archivo}"'},
    )
