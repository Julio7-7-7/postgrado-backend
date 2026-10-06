from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from database import get_db
from dependencies import get_current_user, require_permiso
from models.carrera import Carrera
from schemas.carrera import CarreraCreate, CarreraUpdate, CarreraResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/carreras",
    tags=["Carreras"],
)
# Sin dependencies=[Depends(get_current_user)] a nivel router — ver el mismo
# comentario en modalidades.py (crear/editar siguen protegidos por su propio
# require_permiso; listar/obtener quedan públicos para la postulación).


@router.post("/", response_model=CarreraResponse, status_code=201)
def crear(data: CarreraCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("carreras.crear"))):
    if not (data.codigo or "").strip():
        raise HTTPException(status_code=400, detail="El código es obligatorio")
    if not (data.plan or "").strip():
        raise HTTPException(status_code=400, detail="El plan es obligatorio")

    existente = db.query(Carrera).filter(
        func.lower(func.trim(Carrera.codigo)) == data.codigo.strip().lower(),
        func.lower(func.trim(Carrera.plan)) == data.plan.strip().lower(),
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe una carrera con ese código y plan")

    nueva = Carrera(
        nombre=data.nombre,
        codigo=data.codigo,
        plan=data.plan,
        descripcion=data.descripcion,
        estado=data.estado,
    )
    db.add(nueva)
    db.commit()
    db.refresh(nueva)
    return nueva


# Sin require_permiso("carreras.ver") a propósito en la lectura — catálogo
# no sensible, leído como referencia desde otros roles (ej. matriz de
# Pagos). Sigue gateando crear/editar y el ítem del navbar. Ver AGENTS.md.
@router.get("/", response_model=list[CarreraResponse])
def listar(solo_activas: bool = False, db: Session = Depends(get_db)):
    query = db.query(Carrera)
    if solo_activas:
        query = query.filter(Carrera.estado == "activo")
    return query.order_by(Carrera.codigo, Carrera.plan, Carrera.nombre).all()


@router.get("/{id}", response_model=CarreraResponse)
def obtener(id: int, db: Session = Depends(get_db)):
    carrera = db.query(Carrera).filter(Carrera.id_carrera == id).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="No encontrado")
    return carrera


@router.patch("/{id}", response_model=CarreraResponse)
def editar(id: int, data: CarreraUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("carreras.editar"))):
    carrera = db.query(Carrera).filter(Carrera.id_carrera == id).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="No encontrado")

    nuevo_codigo = (data.codigo if data.codigo is not None else carrera.codigo)
    nuevo_plan = (data.plan if data.plan is not None else carrera.plan)
    if nuevo_codigo and nuevo_plan:
        que_no_sea_este = db.query(Carrera).filter(
            Carrera.id_carrera != id,
            func.lower(func.trim(Carrera.codigo)) == str(nuevo_codigo).strip().lower(),
            func.lower(func.trim(Carrera.plan)) == str(nuevo_plan).strip().lower(),
        ).first()
        if que_no_sea_este:
            raise HTTPException(status_code=400, detail="Ya existe una carrera con ese código y plan")

    for key, value in data.model_dump(exclude_unset=True).items():
        if key == "codigo" and value is not None:
            value = value.strip().upper()
        elif key == "plan" and value is not None:
            value = value.strip()
        setattr(carrera, key, value)

    db.commit()
    db.refresh(carrera)
    return carrera


@router.patch("/{id}/cambiar-estado", response_model=CarreraResponse)
def cambiar_estado(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("carreras.editar"))):
    carrera = db.query(Carrera).filter(Carrera.id_carrera == id).first()
    if not carrera:
        raise HTTPException(status_code=404, detail="No encontrado")
    carrera.estado = "inactivo" if carrera.estado == "activo" else "activo"
    db.commit()
    db.refresh(carrera)
    return carrera