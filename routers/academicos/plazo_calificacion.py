from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.plazo_calificacion import PlazoCalificacion
from models.tipo_programa import TipoPrograma
from schemas.plazo_calificacion import (
    PlazoCalificacionCreate, PlazoCalificacionResponse, PlazoCalificacionAplicarTodosRequest,
)
from schemas.auth import UserResponse
from routers._utils import nombres_usuarios_batch

router = APIRouter(
    prefix="/plazo-calificacion",
    tags=["Plazo Calificacion"],
    dependencies=[Depends(get_current_user)]
)


def _con_nombres(db: Session, filas: list[PlazoCalificacion]) -> list[PlazoCalificacion]:
    ids = {f.creado_por_id_usuario for f in filas} | {f.desactivado_por_id_usuario for f in filas}
    nombres = nombres_usuarios_batch(db, ids)
    for f in filas:
        f.creado_por_nombre = nombres.get(f.creado_por_id_usuario)
        f.desactivado_por_nombre = nombres.get(f.desactivado_por_id_usuario)
    return filas


@router.get("/", response_model=list[PlazoCalificacionResponse])
def listar(
    id_tipo_programa: int = Query(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("plazo_calificacion.ver")),
):
    filas = db.query(PlazoCalificacion).filter(
        PlazoCalificacion.id_tipo_programa == id_tipo_programa
    ).order_by(PlazoCalificacion.id_plazo_calificacion.desc()).all()
    return _con_nombres(db, filas)


@router.post("/", response_model=PlazoCalificacionResponse, status_code=201)
def crear(
    data: PlazoCalificacionCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("plazo_calificacion.crear")),
):
    """Crea un plazo nuevo y lo activa, desactivando el anterior del mismo
    tipo de programa. Nunca se edita una fila existente — un cambio de plazo
    siempre se registra como una fila nueva, para dejar auditoría de qué
    regla estuvo vigente en cada momento."""
    try:
        db.query(PlazoCalificacion).filter(
            PlazoCalificacion.id_tipo_programa == data.id_tipo_programa,
            PlazoCalificacion.estado == "activo",
        ).update({
            "estado": "inactivo",
            "vigencia_fin": datetime.utcnow(),
            "desactivado_por_id_usuario": current_user.id_usuario,
        })

        nueva = PlazoCalificacion(**data.model_dump(), estado="activo", creado_por_id_usuario=current_user.id_usuario)
        db.add(nueva)
        db.commit()
        db.refresh(nueva)
        return _con_nombres(db, [nueva])[0]
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya se activó otro plazo para este tipo de programa al mismo tiempo. Reintentá.",
        )


@router.post("/aplicar-a-todos", response_model=list[PlazoCalificacionResponse])
def aplicar_a_todos(
    data: PlazoCalificacionAplicarTodosRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("plazo_calificacion.crear")),
):
    """Activa el mismo plazo para TODOS los tipos de programa de una sola vez
    (cuando terminan siendo el mismo valor, para no repetir el alta uno por
    uno). Misma mecánica que crear(): nunca edita, crea una fila nueva activa
    por cada tipo de programa y desactiva la anterior de cada uno."""
    tipos = db.query(TipoPrograma).filter(TipoPrograma.estado == "activo").all()
    creados: list[PlazoCalificacion] = []
    try:
        for tipo in tipos:
            db.query(PlazoCalificacion).filter(
                PlazoCalificacion.id_tipo_programa == tipo.id_tipo_programa,
                PlazoCalificacion.estado == "activo",
            ).update({
                "estado": "inactivo",
                "vigencia_fin": datetime.utcnow(),
                "desactivado_por_id_usuario": current_user.id_usuario,
            })
            nueva = PlazoCalificacion(
                id_tipo_programa=tipo.id_tipo_programa,
                dias_habiles_plazo=data.dias_habiles_plazo,
                motivo=data.motivo,
                estado="activo",
                creado_por_id_usuario=current_user.id_usuario,
            )
            db.add(nueva)
            creados.append(nueva)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Otro cambio de plazo se activó al mismo tiempo. Reintentá.",
        )
    for c in creados:
        db.refresh(c)
    return _con_nombres(db, creados)
