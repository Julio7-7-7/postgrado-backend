from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.disposicion_horas import DisposicionHoras
from schemas.disposicion_horas import DisposicionHorasCreate, DisposicionHorasResponse
from schemas.auth import UserResponse
from routers._utils import nombres_usuarios_batch

router = APIRouter(
    prefix="/disposicion-horas",
    tags=["Disposicion Horas"],
    dependencies=[Depends(get_current_user)]
)


def _con_nombres(db: Session, filas: list[DisposicionHoras]) -> list[DisposicionHoras]:
    ids = {f.creado_por_id_usuario for f in filas} | {f.desactivado_por_id_usuario for f in filas}
    nombres = nombres_usuarios_batch(db, ids)
    for f in filas:
        f.creado_por_nombre = nombres.get(f.creado_por_id_usuario)
        f.desactivado_por_nombre = nombres.get(f.desactivado_por_id_usuario)
    return filas


@router.get("/", response_model=list[DisposicionHorasResponse])
def listar(
    id_tipo_programa: int = Query(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("disposicion_horas.ver")),
):
    filas = db.query(DisposicionHoras).filter(
        DisposicionHoras.id_tipo_programa == id_tipo_programa
    ).order_by(DisposicionHoras.id_disposicion_horas.desc()).all()
    return _con_nombres(db, filas)


@router.post("/", response_model=DisposicionHorasResponse, status_code=201)
def crear(
    data: DisposicionHorasCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("disposicion_horas.crear")),
):
    """Crea una configuración nueva y la activa, desactivando la anterior del
    mismo tipo de programa. Nunca se edita una fila existente — un cambio de
    norma siempre se registra como una fila nueva, para dejar auditoría de
    qué regla estuvo vigente en cada momento."""
    try:
        db.query(DisposicionHoras).filter(
            DisposicionHoras.id_tipo_programa == data.id_tipo_programa,
            DisposicionHoras.estado == "activo",
        ).update({
            "estado": "inactivo",
            "vigencia_fin": datetime.utcnow(),
            "desactivado_por_id_usuario": current_user.id_usuario,
        })

        nueva = DisposicionHoras(**data.model_dump(), estado="activo", creado_por_id_usuario=current_user.id_usuario)
        db.add(nueva)
        db.commit()
        db.refresh(nueva)
        return _con_nombres(db, [nueva])[0]
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya se activó otra configuración para este tipo de programa al mismo tiempo. Reintentá.",
        )
