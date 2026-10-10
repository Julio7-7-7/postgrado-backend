from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import get_current_user, require_permiso
from models.tipo_programa import TipoPrograma
from models.tipo_programa_requisito import TipoProgramaRequisito
from models.requisito import Requisito
from schemas.requisito import RequisitoResponse
from schemas.tipo_programa_requisito import TipoProgramaRequisitoSync
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/tipo-programa-requisito",
    tags=["Ruta Documental Docentes"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/{id_tipo_programa}", response_model=list[RequisitoResponse])
def listar(
    id_tipo_programa: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("contrataciones.ver")),
):
    tipo = db.query(TipoPrograma).options(
        joinedload(TipoPrograma.requisitos_contratacion)
    ).filter(TipoPrograma.id_tipo_programa == id_tipo_programa).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="Tipo de programa no encontrado")
    return tipo.requisitos_contratacion


@router.put("/{id_tipo_programa}", response_model=list[RequisitoResponse])
def sincronizar(
    id_tipo_programa: int,
    data: TipoProgramaRequisitoSync,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("contrataciones.editar")),
):
    """Reemplaza el conjunto completo de requisitos exigidos para contratar
    un docente de este tipo de programa — lista plana, sin etapas.

    El orden de `data.requisitos` es significativo: fija el `orden` guardado
    en la tabla de asociación, que a su vez determina la secuencia de
    revisión de documentos en cada contratación (ver
    _inicializar_docs_para_contratacion)."""
    tipo = db.query(TipoPrograma).filter(TipoPrograma.id_tipo_programa == id_tipo_programa).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="Tipo de programa no encontrado")

    if data.requisitos:
        requisitos = db.query(Requisito).filter(Requisito.id_requisito.in_(data.requisitos)).all()
        if len(requisitos) != len(set(data.requisitos)):
            raise HTTPException(status_code=400, detail="Alguno de los requisitos no existe")
        orden_ids = data.requisitos
    else:
        orden_ids = []

    db.query(TipoProgramaRequisito).filter(
        TipoProgramaRequisito.id_tipo_programa == id_tipo_programa
    ).delete()
    for posicion, id_requisito in enumerate(orden_ids):
        db.add(TipoProgramaRequisito(
            id_tipo_programa=id_tipo_programa,
            id_requisito=id_requisito,
            orden=posicion,
        ))
    db.commit()

    tipo = db.query(TipoPrograma).options(
        joinedload(TipoPrograma.requisitos_contratacion)
    ).filter(TipoPrograma.id_tipo_programa == id_tipo_programa).first()
    return tipo.requisitos_contratacion
