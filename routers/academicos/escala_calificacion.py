from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.escala_calificacion import EscalaCalificacion, EscalaCalificacionTramo
from models.tipo_programa import TipoPrograma
from schemas.escala_calificacion import EscalaCalificacionCreate, EscalaCalificacionResponse
from schemas.auth import UserResponse
from routers._utils import nombres_usuarios_batch

router = APIRouter(
    prefix="/escalas-calificacion",
    tags=["Escala de Calificación"],
    dependencies=[Depends(get_current_user)]
)


def _con_tramos(query):
    return query.options(joinedload(EscalaCalificacion.tramos))


def _con_nombres(db: Session, filas: list[EscalaCalificacion]) -> list[EscalaCalificacion]:
    ids = {f.creado_por_id_usuario for f in filas} | {f.desactivado_por_id_usuario for f in filas}
    nombres = nombres_usuarios_batch(db, ids)
    for f in filas:
        f.creado_por_nombre = nombres.get(f.creado_por_id_usuario)
        f.desactivado_por_nombre = nombres.get(f.desactivado_por_id_usuario)
    return filas


@router.get("/", response_model=list[EscalaCalificacionResponse])
def listar(
    id_tipo_programa: int = Query(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("escala_calificacion.ver")),
):
    filas = _con_tramos(
        db.query(EscalaCalificacion).filter(EscalaCalificacion.id_tipo_programa == id_tipo_programa)
    ).order_by(EscalaCalificacion.id_escala_calificacion.desc()).all()
    return _con_nombres(db, filas)


@router.post("/", response_model=EscalaCalificacionResponse, status_code=201)
def crear(
    data: EscalaCalificacionCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("escala_calificacion.crear")),
):
    """Crea una escala nueva y la activa, desactivando (con vigencia_fin y
    desactivado_por) la anterior del mismo tipo de programa. Nunca se edita
    ni se reactiva una fila existente — un cambio de escala siempre es una
    fila nueva, para que cada una tenga una sola ventana de vigencia sin
    ambigüedad de auditoría.

    `aplicar_a_todos=True` repite la misma escala (mismos tramos) para TODOS
    los tipos de programa activos, no solo `id_tipo_programa` — reemplaza
    sin condición la escala activa de cada uno, aunque ya tuvieran una
    configurada igual o distinta. Pensado para el caso típico de que todos
    los tipos de programa compartan la misma escala y no haya que repetir
    la carga uno por uno.
    """
    ids_tipo_programa = {data.id_tipo_programa}
    if data.aplicar_a_todos:
        ids_tipo_programa |= {
            t.id_tipo_programa
            for t in db.query(TipoPrograma.id_tipo_programa).filter(TipoPrograma.estado == "activo").all()
        }

    try:
        db.query(EscalaCalificacion).filter(
            EscalaCalificacion.id_tipo_programa.in_(ids_tipo_programa),
            EscalaCalificacion.estado == "activo",
        ).update({
            "estado": "inactivo",
            "vigencia_fin": datetime.utcnow(),
            "desactivado_por_id_usuario": current_user.id_usuario,
        }, synchronize_session=False)

        resultado = None
        for id_tp in ids_tipo_programa:
            nueva = EscalaCalificacion(
                id_tipo_programa=id_tp,
                estado="activo",
                creado_por_id_usuario=current_user.id_usuario,
            )
            nueva.tramos = [
                EscalaCalificacionTramo(
                    nombre=t.nombre,
                    nota_tope=t.nota_tope,
                    color_token=t.color_token.value,
                    orden=t.orden,
                )
                for t in data.tramos
            ]
            db.add(nueva)
            if id_tp == data.id_tipo_programa:
                resultado = nueva

        db.commit()
        db.refresh(resultado)
        return _con_nombres(db, [resultado])[0]
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ya se activó otra escala para alguno de estos tipos de programa al mismo tiempo. Reintentá.",
        )
