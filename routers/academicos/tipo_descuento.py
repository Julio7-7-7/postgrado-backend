from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import get_current_user, require_permiso
from models.tipo_descuento import TipoDescuento
from models.modalidad_tipo_programa import ModalidadTipoPrograma
from models.requisito import Requisito
from schemas.tipo_descuento import TipoDescuentoCreate, TipoDescuentoUpdate, TipoDescuentoResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/tipos-descuento",
    tags=["Tipos de Descuento"],
)
# Sin dependencies=[Depends(get_current_user)] a nivel router — ver el mismo
# comentario en modalidades.py (crear/editar siguen protegidos por su propio
# require_permiso; listar/obtener quedan públicos para la postulación).

def _cargar_con_relations(query):
    return query.options(
        joinedload(TipoDescuento.modalidades),
        joinedload(TipoDescuento.requisitos),
    )

def _sincronizar(tipo: TipoDescuento, modalidades_ids: list[int], requisitos_ids: list[int], db: Session):
    if modalidades_ids is not None:
        modalidades = db.query(ModalidadAcademica).filter(
            ModalidadAcademica.id_modalidad_academica.in_(modalidades_ids)
        ).all()
        encontrados = {m.id_modalidad_academica for m in modalidades}
        faltantes = set(modalidades_ids) - encontrados
        if faltantes:
            raise HTTPException(status_code=400, detail=f"Modalidades no encontradas: {sorted(faltantes)}")
        tipo.modalidades = modalidades

    if requisitos_ids is not None:
        requisitos = db.query(Requisito).filter(
            Requisito.id_requisito.in_(requisitos_ids)
        ).all()
        encontrados = {r.id_requisito for r in requisitos}
        faltantes = set(requisitos_ids) - encontrados
        if faltantes:
            raise HTTPException(status_code=400, detail=f"Requisitos no encontrados: {sorted(faltantes)}")
        tipo.requisitos = requisitos


@router.post("/", response_model=TipoDescuentoResponse, status_code=201)
def crear(data: TipoDescuentoCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("tipos_descuento.crear"))):
    existente = db.query(TipoDescuento).filter(TipoDescuento.nombre == data.nombre).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un tipo de descuento con ese nombre")

    nuevo = TipoDescuento(
        nombre=data.nombre,
        porcentaje=data.porcentaje,
        descripcion=data.descripcion,
        uso_unico=data.uso_unico,
        estado=data.estado,
    )
    db.add(nuevo)
    db.flush()

    _sincronizar(nuevo, data.modalidades, data.requisitos, db)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Error de integridad al guardar")

    return _cargar_con_relations(
        db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento == nuevo.id_tipo_descuento)
    ).first()


# Sin require_permiso("tipos_descuento.ver") a propósito en la lectura —
# catálogo no sensible, leído como referencia desde otros roles (ej. matriz
# de Pagos). Sigue gateando crear/editar y el ítem del navbar. Ver AGENTS.md.
@router.get("/", response_model=list[TipoDescuentoResponse])
def listar(
    id_tipo_programa: int | None = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(TipoDescuento)
    if id_tipo_programa is not None:
        modalidad_ids = db.query(ModalidadTipoPrograma.id_modalidad_academica).filter(
            ModalidadTipoPrograma.id_tipo_programa == id_tipo_programa
        ).subquery()
        from models.modalidad_tipo_descuento import ModalidadTipoDescuento
        descuento_ids = db.query(ModalidadTipoDescuento.id_tipo_descuento).filter(
            ModalidadTipoDescuento.id_modalidad_academica.in_(modalidad_ids)
        ).distinct().subquery()
        query = query.filter(TipoDescuento.id_tipo_descuento.in_(descuento_ids))
    return _cargar_con_relations(query).all()


@router.get("/{id}", response_model=TipoDescuentoResponse)
def obtener(id: int, db: Session = Depends(get_db)):
    tipo = _cargar_con_relations(
        db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento == id)
    ).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="No encontrado")
    return tipo


@router.patch("/{id}", response_model=TipoDescuentoResponse)
def editar(id: int, data: TipoDescuentoUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("tipos_descuento.editar"))):
    tipo = db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento == id).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="No encontrado")

    if data.nombre is not None:
        existente = db.query(TipoDescuento).filter(
            TipoDescuento.nombre == data.nombre,
            TipoDescuento.id_tipo_descuento != id
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe un tipo de descuento con ese nombre")

    for key, value in data.model_dump(exclude_unset=True, exclude={"modalidades", "requisitos"}).items():
        setattr(tipo, key, value)

    _sincronizar(tipo, data.modalidades, data.requisitos, db)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Error de integridad al guardar")

    return _cargar_con_relations(
        db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento == id)
    ).first()


@router.patch("/{id}/cambiar-estado")
def cambiar_estado(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("tipos_descuento.editar"))):
    tipo = db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento == id).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="No encontrado")
    tipo.estado = "inactivo" if tipo.estado == "activo" else "activo"
    db.commit()
    db.refresh(tipo)
    return _cargar_con_relations(
        db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento == id)
    ).first()
