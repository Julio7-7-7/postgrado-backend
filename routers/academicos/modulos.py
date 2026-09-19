import math
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.modulo import Modulo
from models.programa_version_edicion import ProgramaVersionEdicion
from models.programa_version import ProgramaVersion
from models.programa import Programa
from models.disposicion_horas import DisposicionHoras
from schemas.modulo import ModuloCreate, ModuloUpdate, ModuloResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/modulos",
    tags=["Modulos"],
    dependencies=[Depends(get_current_user)]
)


def _id_tipo_programa_de_version(id_programa_version: int, db: Session) -> int:
    pv = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa_version == id_programa_version
    ).first()
    if not pv:
        raise HTTPException(status_code=404, detail="Versión de programa no encontrada")
    programa = db.query(Programa).filter(Programa.id_programa == pv.id_programa).first()
    if not programa:
        raise HTTPException(status_code=404, detail="Programa no encontrado")
    return programa.id_tipo_programa


def calcular_horas_y_creditos(id_tipo_programa: int, horas_teoricas: int, horas_practicas: int, db: Session) -> tuple[int, int]:
    """Convierte horas teóricas + prácticas (horas reloj) a horas académicas
    y créditos, según la disposición de horas ACTIVA del tipo de programa.
    Los créditos se redondean siempre hacia arriba (ceiling)."""
    disposicion = db.query(DisposicionHoras).filter(
        DisposicionHoras.id_tipo_programa == id_tipo_programa,
        DisposicionHoras.estado == "activo",
    ).first()
    if not disposicion:
        raise HTTPException(
            status_code=400,
            detail="Configurá primero la disposición de horas para este tipo de programa",
        )

    horas_reloj = horas_teoricas + horas_practicas
    horas_academicas = horas_reloj * 60 / disposicion.minutos_por_hora_academica

    if disposicion.horas_academicas_minimas and horas_academicas < disposicion.horas_academicas_minimas:
        raise HTTPException(
            status_code=400,
            detail=f"El módulo no alcanza el mínimo de {disposicion.horas_academicas_minimas} horas académicas para este tipo de programa",
        )

    creditos = math.ceil(horas_academicas / float(disposicion.horas_academicas_por_credito))
    return round(horas_academicas), creditos

@router.post("/", response_model=ModuloResponse, status_code=201)
def crear(data: ModuloCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modulos.crear"))):
    pv = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa_version == data.id_programa_version
    ).first()
    if pv:
        ediciones_activas = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version == data.id_programa_version,
            ProgramaVersionEdicion.es_historico == False
        ).count()
        if ediciones_activas > 0:
            raise HTTPException(
                status_code=400,
                detail="Esta versión tiene ediciones no históricas registradas. No es posible añadir nuevos módulos."
            )

    existente = db.query(Modulo).filter(Modulo.sigla == data.sigla).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un módulo con esa sigla")

    id_tipo_programa = _id_tipo_programa_de_version(data.id_programa_version, db)
    horas_academicas, creditos = calcular_horas_y_creditos(
        id_tipo_programa, data.horas_teoricas, data.horas_practicas, db
    )

    try:
        nuevo = Modulo(**data.model_dump(), horas_academicas=horas_academicas, creditos=creditos)
        db.add(nuevo)
        db.commit()
        db.refresh(nuevo)
        return nuevo
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Conflicto: ocurrió un error al crear el módulo. Verifique que la sigla no esté duplicada."
        )

@router.get("/", response_model=list[ModuloResponse])
def listar(programa_version_id: int | None = None, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modulos.ver"))):
    query = db.query(Modulo).options(joinedload(Modulo.programa_version))
    if programa_version_id:
        query = query.filter(Modulo.id_programa_version == programa_version_id)
    return query.all()

@router.get("/{id}", response_model=ModuloResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modulos.ver"))):
    modulo = db.query(Modulo).options(joinedload(Modulo.programa_version)).filter(Modulo.id_modulo == id).first()
    if not modulo:
        raise HTTPException(status_code=404, detail="No encontrado")
    return modulo

@router.patch("/{id}", response_model=ModuloResponse)
def editar(id: int, data: ModuloUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modulos.editar"))):
    modulo = db.query(Modulo).options(joinedload(Modulo.programa_version)).filter(Modulo.id_modulo == id).first()
    if not modulo:
        raise HTTPException(status_code=404, detail="No encontrado")

    if data.estado == "inactivo":
        pv = db.query(ProgramaVersion).filter(
            ProgramaVersion.id_programa_version == modulo.id_programa_version
        ).first()
        if pv:
            ediciones_activas = db.query(ProgramaVersionEdicion).filter(
                ProgramaVersionEdicion.id_programa_version == modulo.id_programa_version,
                ProgramaVersionEdicion.es_historico == False
            ).count()
            if ediciones_activas > 0:
                raise HTTPException(
                    status_code=400,
                    detail="Esta versión tiene ediciones no históricas, por lo que no es posible desactivar módulos del plan de estudios."
                )

    if data.sigla and data.sigla != modulo.sigla:
        existente = db.query(Modulo).filter(
            Modulo.sigla == data.sigla,
            Modulo.id_modulo != id
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe otro módulo con esa sigla")

    cambios = data.model_dump(exclude_unset=True)
    for key, value in cambios.items():
        setattr(modulo, key, value)

    if "horas_teoricas" in cambios or "horas_practicas" in cambios or "id_programa_version" in cambios:
        id_tipo_programa = _id_tipo_programa_de_version(modulo.id_programa_version, db)
        modulo.horas_academicas, modulo.creditos = calcular_horas_y_creditos(
            id_tipo_programa, modulo.horas_teoricas, modulo.horas_practicas, db
        )

    try:
        db.commit()
        modulo = db.query(Modulo).options(joinedload(Modulo.programa_version)).filter(Modulo.id_modulo == id).first()
        return modulo
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Conflicto: ocurrió un error al actualizar el módulo."
        )
