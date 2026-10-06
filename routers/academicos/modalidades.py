from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import get_current_user, require_permiso
from models.modalidad_academica import ModalidadAcademica
from models.modalidad_tipo_programa import ModalidadTipoPrograma
from models.requisito import Requisito
from schemas.modalidad_academica import ModalidadAcademicaCreate, ModalidadAcademicaUpdate, ModalidadAcademicaResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/modalidades-academicas",
    tags=["Modalidades Academicas"],
)
# Sin dependencies=[Depends(get_current_user)] a nivel router — crear/editar
# ya están protegidos cada uno con su propio require_permiso (que depende de
# get_current_user igual), y listar/obtener necesitan ser legibles sin login
# para la postulación pública (routers/auth/postulacion.py).

def _cargar_con_relations(query):
    return query.options(
        joinedload(ModalidadAcademica.requisitos),
    )

def _sincronizar_requisitos(modalidad: ModalidadAcademica, requisitos_ids: list[int], db: Session):
    if requisitos_ids is not None:
        requisitos = db.query(Requisito).filter(
            Requisito.id_requisito.in_(requisitos_ids)
        ).all()
        encontrados = {r.id_requisito for r in requisitos}
        faltantes = set(requisitos_ids) - encontrados
        if faltantes:
            raise HTTPException(status_code=400, detail=f"Requisitos no encontrados: {sorted(faltantes)}")
        modalidad.requisitos = requisitos


@router.post("/", response_model=ModalidadAcademicaResponse, status_code=201)
def crear(data: ModalidadAcademicaCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modalidades_academicas.crear"))):
    existente = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.nombre_modalidad == data.nombre_modalidad
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe una modalidad académica con ese nombre")

    nueva = ModalidadAcademica(
        nombre_modalidad=data.nombre_modalidad,
        descripcion=data.descripcion,
        estado=data.estado,
    )
    db.add(nueva)
    db.flush()

    _sincronizar_requisitos(nueva, data.requisitos, db)
    db.commit()

    return _cargar_con_relations(
        db.query(ModalidadAcademica).filter(ModalidadAcademica.id_modalidad_academica == nueva.id_modalidad_academica)
    ).first()


# Sin require_permiso("modalidades_academicas.ver") a propósito en la
# lectura — catálogo no sensible, leído como referencia desde otros roles
# (ej. selects de Inscripción). Sigue gateando crear/editar y el ítem del
# navbar. Ver AGENTS.md.
@router.get("/", response_model=list[ModalidadAcademicaResponse])
def listar(
    id_tipo_programa: int | None = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(ModalidadAcademica)
    if id_tipo_programa is not None:
        modalidad_ids = db.query(ModalidadTipoPrograma.id_modalidad_academica).filter(
            ModalidadTipoPrograma.id_tipo_programa == id_tipo_programa
        ).subquery()
        query = query.filter(ModalidadAcademica.id_modalidad_academica.in_(modalidad_ids))
    return _cargar_con_relations(query).all()


@router.get("/{id}", response_model=ModalidadAcademicaResponse)
def obtener(id: int, db: Session = Depends(get_db)):
    modalidad = _cargar_con_relations(
        db.query(ModalidadAcademica).filter(ModalidadAcademica.id_modalidad_academica == id)
    ).first()
    if not modalidad:
        raise HTTPException(status_code=404, detail="No encontrado")
    return modalidad


@router.patch("/{id}", response_model=ModalidadAcademicaResponse)
def editar(id: int, data: ModalidadAcademicaUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modalidades_academicas.editar"))):
    modalidad = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.id_modalidad_academica == id
    ).first()
    if not modalidad:
        raise HTTPException(status_code=404, detail="No encontrado")

    for key, value in data.model_dump(exclude_unset=True, exclude={"requisitos"}).items():
        setattr(modalidad, key, value)

    _sincronizar_requisitos(modalidad, data.requisitos, db)

    db.commit()

    return _cargar_con_relations(
        db.query(ModalidadAcademica).filter(ModalidadAcademica.id_modalidad_academica == id)
    ).first()


@router.patch("/{id}/cambiar-estado", response_model=ModalidadAcademicaResponse)
def cambiar_estado(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modalidades_academicas.editar"))):
    modalidad = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.id_modalidad_academica == id
    ).first()
    if not modalidad:
        raise HTTPException(status_code=404, detail="No encontrado")
    modalidad.estado = "inactivo" if modalidad.estado == "activo" else "activo"
    db.commit()
    return _cargar_con_relations(
        db.query(ModalidadAcademica).filter(ModalidadAcademica.id_modalidad_academica == id)
    ).first()
