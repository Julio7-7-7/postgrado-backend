from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.disposicion_horas import DisposicionHoras
from schemas.disposicion_horas import DisposicionHorasCreate, DisposicionHorasResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/disposicion-horas",
    tags=["Disposicion Horas"],
    dependencies=[Depends(get_current_user)]
)


@router.get("/", response_model=list[DisposicionHorasResponse])
def listar(
    id_tipo_programa: int = Query(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("disposicion_horas.ver")),
):
    return db.query(DisposicionHoras).filter(
        DisposicionHoras.id_tipo_programa == id_tipo_programa
    ).order_by(DisposicionHoras.id_disposicion_horas.desc()).all()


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
        ).update({"estado": "inactivo"})

        nueva = DisposicionHoras(**data.model_dump(), estado="activo", creado_por_id_usuario=current_user.id_usuario)
        db.add(nueva)
        db.commit()
        db.refresh(nueva)
        return nueva
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya se activó otra configuración para este tipo de programa al mismo tiempo. Reintentá.",
        )


@router.patch("/{id}/activar", response_model=DisposicionHorasResponse)
def activar(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("disposicion_horas.crear")),
):
    """Reactiva una configuración anterior (ej. si se quiere volver a una
    norma vieja), desactivando la que esté activa para el mismo tipo de
    programa. No modifica los valores numéricos de ninguna fila."""
    objetivo = db.query(DisposicionHoras).filter(DisposicionHoras.id_disposicion_horas == id).first()
    if not objetivo:
        raise HTTPException(status_code=404, detail="No encontrado")
    if objetivo.estado == "activo":
        return objetivo

    try:
        db.query(DisposicionHoras).filter(
            DisposicionHoras.id_tipo_programa == objetivo.id_tipo_programa,
            DisposicionHoras.estado == "activo",
        ).update({"estado": "inactivo"})
        objetivo.estado = "activo"
        db.commit()
        db.refresh(objetivo)
        return objetivo
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya se activó otra configuración para este tipo de programa al mismo tiempo. Reintentá.",
        )
