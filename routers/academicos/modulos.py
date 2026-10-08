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


def _tiene_ediciones_activas(id_programa_version: int, db: Session) -> bool:
    return db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version == id_programa_version,
        ProgramaVersionEdicion.es_historico == False
    ).count() > 0


def calcular_creditos(id_tipo_programa: int, horas_academicas: int, horas_practicas: int, db: Session) -> int:
    """Créditos completos que suma un módulo, según la disposición de horas
    ACTIVA del tipo de programa. Nunca se inventan horas: solo cuentan los
    créditos COMPLETOS (división entera) y un módulo que no alcanza ni 1
    crédito completo se rechaza — no se redondea para arriba."""
    disposicion = db.query(DisposicionHoras).filter(
        DisposicionHoras.id_tipo_programa == id_tipo_programa,
        DisposicionHoras.estado == "activo",
    ).first()
    if not disposicion:
        raise HTTPException(
            status_code=400,
            detail="Configurá primero la disposición de horas para este tipo de programa",
        )

    horas_totales = horas_academicas + horas_practicas
    horas_por_credito = float(disposicion.horas_totales_por_credito)
    creditos = int(horas_totales // horas_por_credito)

    if creditos < 1:
        raise HTTPException(
            status_code=400,
            detail=(
                f"El módulo suma {horas_totales} horas totales, pero con la disposición "
                f"vigente ({horas_por_credito:g}h = 1 crédito) no alcanza ni para 1 crédito completo."
            ),
        )

    return creditos

@router.post("/", response_model=ModuloResponse, status_code=201)
def crear(data: ModuloCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("modulos.crear"))):
    pv = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa_version == data.id_programa_version
    ).first()
    if pv and _tiene_ediciones_activas(data.id_programa_version, db):
        raise HTTPException(
            status_code=400,
            detail="Esta versión tiene ediciones no históricas registradas. No es posible añadir nuevos módulos."
        )

    existente = db.query(Modulo).filter(Modulo.sigla == data.sigla).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un módulo con esa sigla")

    id_tipo_programa = _id_tipo_programa_de_version(data.id_programa_version, db)
    creditos = calcular_creditos(
        id_tipo_programa, data.horas_academicas, data.horas_practicas, db
    )

    try:
        nuevo = Modulo(**data.model_dump(), creditos=creditos)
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

    cambios = data.model_dump(exclude_unset=True)

    # Campos que alimentan el cálculo de créditos o la pertenencia del
    # módulo quedan congelados en cuanto la versión ya tiene una edición
    # viva — cambiarlos retroactivamente volvería inválida la validación de
    # créditos mínimos ya hecha al lanzar esa edición. sigla/nombre/
    # descripción siguen editables siempre (son puramente informativos).
    campos_congelados = {"horas_academicas", "horas_practicas", "id_programa_version", "estado"}
    if campos_congelados & cambios.keys() and _tiene_ediciones_activas(modulo.id_programa_version, db):
        if "estado" in cambios and cambios["estado"] == "inactivo":
            detalle = "Esta versión tiene ediciones no históricas, por lo que no es posible desactivar módulos del plan de estudios."
        else:
            detalle = "Esta versión tiene ediciones no históricas registradas. No es posible modificar las horas ni la versión de sus módulos (sí podés corregir sigla, nombre o descripción)."
        raise HTTPException(status_code=400, detail=detalle)

    if data.sigla and data.sigla != modulo.sigla:
        existente = db.query(Modulo).filter(
            Modulo.sigla == data.sigla,
            Modulo.id_modulo != id
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe otro módulo con esa sigla")

    for key, value in cambios.items():
        setattr(modulo, key, value)

    if "horas_academicas" in cambios or "horas_practicas" in cambios or "id_programa_version" in cambios:
        id_tipo_programa = _id_tipo_programa_de_version(modulo.id_programa_version, db)
        modulo.creditos = calcular_creditos(
            id_tipo_programa, modulo.horas_academicas, modulo.horas_practicas, db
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
