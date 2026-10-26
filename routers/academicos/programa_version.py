from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
import math
from database import get_db
from dependencies import get_current_user, require_permiso
from models.programa import Programa
from models.programa_version import ProgramaVersion
from models.programa_version_edicion import ProgramaVersionEdicion
from models.modulo import Modulo
from schemas.programa_version import (
    ProgramaVersionCreate,
    ProgramaVersionUpdate,
    ProgramaVersionResponse,
    PaginatedProgramaVersionResponse,
)
from schemas.auth import UserResponse
from routers._utils import guardar_foto_base64, eliminar_foto

router = APIRouter(
    prefix="/programas-version",
    tags=["Programas Version"],
    dependencies=[Depends(get_current_user)]
)

@router.post("/", response_model=ProgramaVersionResponse, status_code=201)
def crear(data: ProgramaVersionCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("versiones.crear"))):
    programa = db.query(Programa).filter(Programa.id_programa == data.id_programa).first()
    if not programa:
        raise HTTPException(status_code=404, detail="El programa especificado no existe")

    codigo_version = (data.codigo_version or "").strip()
    if not codigo_version:
        raise HTTPException(status_code=400, detail="El código de versión es obligatorio")
    data = data.model_copy(update={"codigo_version": codigo_version})

    duplicado = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa == data.id_programa,
        func.lower(func.trim(ProgramaVersion.codigo_version)) == codigo_version.lower(),
    ).first()
    if duplicado:
        raise HTTPException(status_code=400, detail="Ya existe una versión con ese código para este programa")

    ultima = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa == data.id_programa
    ).count()

    foto_ruta = guardar_foto_base64(data.foto, "versiones") if data.foto else None

    try:
        nueva = ProgramaVersion(
            **data.model_dump(exclude={"foto"}),
            version=ultima + 1,
            foto=foto_ruta
        )
        db.add(nueva)
        db.commit()
        db.refresh(nueva)
        return nueva
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Conflicto: la versión ya fue creada por otra solicitud. Intente nuevamente."
        )

def _set_ediciones_activas(pv, db):
    pv.ediciones_count = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version == pv.id_programa_version,
        ProgramaVersionEdicion.es_historico == False
    ).count()
    # Total real (incluye históricas) — SOLO para mostrarle a la persona
    # "cuántas ediciones tiene esta versión", nunca para gatear nada de
    # negocio. ediciones_count (arriba) sigue siendo el que bloquea crear
    # módulos / valida créditos mínimos, y ESE sí debe seguir ignorando
    # históricas (son datos migrados, no se les puede exigir una norma
    # nueva retroactivamente — ver programa_version_edicion.py).
    pv.ediciones_total = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version == pv.id_programa_version,
    ).count()

def _cargar_counts_masivo(versiones, db):
    if not versiones:
        return
    ids = [pv.id_programa_version for pv in versiones]
    rows = db.query(
        ProgramaVersionEdicion.id_programa_version,
        func.count(ProgramaVersionEdicion.id_programa_version_edicion).label("cnt")
    ).filter(
        ProgramaVersionEdicion.id_programa_version.in_(ids),
        ProgramaVersionEdicion.es_historico == False
    ).group_by(ProgramaVersionEdicion.id_programa_version).all()
    count_map = {row[0]: row[1] for row in rows}

    rows_total = db.query(
        ProgramaVersionEdicion.id_programa_version,
        func.count(ProgramaVersionEdicion.id_programa_version_edicion).label("cnt")
    ).filter(
        ProgramaVersionEdicion.id_programa_version.in_(ids),
    ).group_by(ProgramaVersionEdicion.id_programa_version).all()
    total_map = {row[0]: row[1] for row in rows_total}

    for pv in versiones:
        pv.ediciones_count = count_map.get(pv.id_programa_version, 0)
        pv.ediciones_total = total_map.get(pv.id_programa_version, 0)

# Suma de horas/créditos de los módulos ACTIVOS de cada versión — mismo
# patrón que ediciones_count arriba (query agregada + mapeo en memoria para
# evitar N+1). Un módulo inactivo es uno dado de baja del plan de estudios
# mientras la versión todavía se estaba armando (ver modulos.py) y no debe
# contar en el total. El frontend decide cuándo mostrar este número (recién
# cuando ediciones_count > 0, ver programa-detalle) — acá siempre se calcula
# el valor real, sin ocultarlo.
def _set_horas_creditos(pv, db):
    fila = db.query(
        func.coalesce(func.sum(Modulo.horas_academicas + Modulo.horas_practicas), 0),
        func.coalesce(func.sum(Modulo.creditos), 0),
    ).filter(
        Modulo.id_programa_version == pv.id_programa_version,
        Modulo.estado == "activo",
    ).first()
    pv.horas_totales = int(fila[0])
    pv.creditos_totales = int(fila[1])

def _cargar_horas_creditos_masivo(versiones, db):
    if not versiones:
        return
    ids = [pv.id_programa_version for pv in versiones]
    rows = db.query(
        Modulo.id_programa_version,
        func.sum(Modulo.horas_academicas + Modulo.horas_practicas).label("horas"),
        func.sum(Modulo.creditos).label("creditos"),
    ).filter(
        Modulo.id_programa_version.in_(ids),
        Modulo.estado == "activo",
    ).group_by(Modulo.id_programa_version).all()
    totales_map = {row[0]: (row[1] or 0, row[2] or 0) for row in rows}
    for pv in versiones:
        horas, creditos = totales_map.get(pv.id_programa_version, (0, 0))
        pv.horas_totales = int(horas)
        pv.creditos_totales = int(creditos)

# Sin require_permiso("versiones.ver") a propósito en la lectura — mismo
# criterio que programas.py: catálogo no sensible, leído como referencia
# desde pantallas de otros roles. versiones.ver sigue gateando crear/editar
# y el ítem del navbar. Ver AGENTS.md.
@router.get("/", response_model=list[ProgramaVersionResponse])
def listar(db: Session = Depends(get_db)):
    versiones = db.query(ProgramaVersion).options(joinedload(ProgramaVersion.programa)).all()
    _cargar_counts_masivo(versiones, db)
    _cargar_horas_creditos_masivo(versiones, db)
    return versiones

@router.get("/paginadas/", response_model=PaginatedProgramaVersionResponse)
def listar_paginadas(
    programa_id: int | None = Query(None, ge=1),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    ):
    query = db.query(ProgramaVersion).options(joinedload(ProgramaVersion.programa))
    if programa_id:
        query = query.filter(ProgramaVersion.id_programa == programa_id)
    total = query.count()
    pages = math.ceil(total / per_page) if total else 0
    offset = (page - 1) * per_page
    versiones = query.order_by(ProgramaVersion.version.asc()).offset(offset).limit(per_page).all()
    _cargar_counts_masivo(versiones, db)
    _cargar_horas_creditos_masivo(versiones, db)
    return PaginatedProgramaVersionResponse(
        items=versiones, total=total, page=page, per_page=per_page, pages=pages
    )

@router.get("/{id}", response_model=ProgramaVersionResponse)
def obtener(id: int, db: Session = Depends(get_db)):
    pv = db.query(ProgramaVersion).options(joinedload(ProgramaVersion.programa)).filter(
        ProgramaVersion.id_programa_version == id
    ).first()
    if not pv:
        raise HTTPException(status_code=404, detail="No encontrado")
    _set_ediciones_activas(pv, db)
    _set_horas_creditos(pv, db)
    return pv

@router.patch("/{id}", response_model=ProgramaVersionResponse)
def editar(id: int, data: ProgramaVersionUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("versiones.editar"))):
    pv = db.query(ProgramaVersion).options(joinedload(ProgramaVersion.programa)).filter(
        ProgramaVersion.id_programa_version == id
    ).first()
    if not pv:
        raise HTTPException(status_code=404, detail="No encontrado")

    update_data = data.model_dump(exclude_unset=True)

    if "foto" in update_data:
        foto_value = update_data.pop("foto")
        if foto_value is not None:
            eliminar_foto(pv.foto)
            pv.foto = guardar_foto_base64(foto_value, "versiones")
        else:
            eliminar_foto(pv.foto)
            pv.foto = None

    for key, value in update_data.items():
        setattr(pv, key, value)

    db.commit()
    db.refresh(pv)
    _set_ediciones_activas(pv, db)
    _set_horas_creditos(pv, db)
    return pv
