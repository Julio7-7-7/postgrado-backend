from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import get_current_user, require_permiso
from models.horario import Horario
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.contratacion_docente import ContratacionDocente
from schemas.horario import HorarioCreate, HorarioUpdate, HorarioResponse, HorarioListResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/horarios",
    tags=["Horarios"],
    dependencies=[Depends(get_current_user)]
)

DIA_WEEKDAY = {
    "lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3,
    "viernes": 4, "sabado": 5, "domingo": 6,
}


def _horas_de_franja(hora_ini, hora_fin) -> float:
    ini = hora_ini.hour * 60 + hora_ini.minute
    fin = hora_fin.hour * 60 + hora_fin.minute
    return (fin - ini) / 60


def horas_por_dia_semana(horarios: list[Horario]) -> dict[int, float]:
    """Suma las horas de franja de cada Horario activo, agrupadas por día de
    la semana (0=lunes..6=domingo) — un patrón semanal recurrente, sin fecha
    concreta todavía."""
    resultado: dict[int, float] = {}
    for h in horarios:
        if h.estado == "cancelado":
            continue
        dow = DIA_WEEKDAY[h.dia]
        resultado[dow] = resultado.get(dow, 0) + _horas_de_franja(h.hora_ini, h.hora_fin)
    return resultado


def calcular_horas_cubiertas(horarios: list[Horario], fecha_inicio: date, fecha_fin: date) -> float:
    """Cuenta cuántas veces cae cada día programado entre fecha_inicio y
    fecha_fin (ambas inclusive) y suma sus horas — días corridos reales, no
    semanas completas aproximadas."""
    por_dia = horas_por_dia_semana(horarios)
    if not por_dia:
        return 0.0
    total = 0.0
    d = fecha_inicio
    while d <= fecha_fin:
        total += por_dia.get(d.weekday(), 0)
        d += timedelta(days=1)
    return total


def query_detail(db):
    return db.query(Horario).options(
        joinedload(Horario.detalle_programa_modulo)
        .joinedload(DetalleProgramaModulo.modulo),
        joinedload(Horario.detalle_programa_modulo)
        .joinedload(DetalleProgramaModulo.contrataciones)
        .joinedload(ContratacionDocente.docente),
    )

def verificar_solapamiento(db, id_detalle, dia, hora_ini, hora_fin, excluir_id=None):
    query = db.query(Horario).filter(
        Horario.id_detalle_programa_modulo == id_detalle,
        Horario.dia == dia,
        Horario.estado != "cancelado",
        Horario.hora_ini < hora_fin,
        Horario.hora_fin > hora_ini
    )
    if excluir_id:
        query = query.filter(Horario.id_horario != excluir_id)
    if query.first():
        raise HTTPException(status_code=400, detail="El horario se solapa con otro horario existente en este módulo")

def verificar_fecha_inicio(db: Session, id_detalle: int):
    """El horario es un patrón semanal recurrente ('todos los lunes'), sin
    fecha concreta — sin una fecha_inicio del módulo no hay desde cuándo
    contar, y calcular_horas_cubiertas no tiene de dónde arrancar. fecha sin
    horario sí es válido (se puede cargar el horario después); horario sin
    fecha no, por eso esto solo exige fecha_inicio, nunca al revés."""
    detalle = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id_detalle
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Módulo de la edición no encontrado")
    if not detalle.fecha_inicio:
        raise HTTPException(
            status_code=400,
            detail="Establecé primero la fecha de inicio del módulo antes de cargar su horario.",
        )

def verificar_docente(db: Session, id_detalle: int, dia: str, hora_ini, hora_fin, excluir_id: int = None):
    contratacion = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_detalle_modulo == id_detalle,
        ContratacionDocente.estado != "truncado",
    ).first()
    if not contratacion:
        return

    id_docente = contratacion.id_docente

    choque = db.query(Horario).join(
        DetalleProgramaModulo,
        Horario.id_detalle_programa_modulo == DetalleProgramaModulo.id_detalle_programa_modulo,
    ).join(
        ContratacionDocente,
        ContratacionDocente.id_detalle_modulo == DetalleProgramaModulo.id_detalle_programa_modulo,
    ).filter(
        ContratacionDocente.id_docente == id_docente,
        ContratacionDocente.estado != "truncado",
        DetalleProgramaModulo.estado.in_(["programado", "en_curso"]),
        Horario.estado != "cancelado",
        Horario.dia == dia,
        Horario.hora_ini < hora_fin,
        Horario.hora_fin > hora_ini
    )

    if excluir_id:
        choque = choque.filter(Horario.id_horario != excluir_id)

    conflicto = choque.first()
    if conflicto:
        raise HTTPException(
            status_code=400,
            detail=f"Conflicto de agenda: el docente ya tiene clase el {dia} de {conflicto.hora_ini} a {conflicto.hora_fin}"
        )

@router.post("/", response_model=HorarioResponse, status_code=201)
def crear(data: HorarioCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("horarios.crear"))):
    verificar_fecha_inicio(db, data.id_detalle_programa_modulo)
    verificar_solapamiento(db, data.id_detalle_programa_modulo, data.dia, data.hora_ini, data.hora_fin)
    verificar_docente(db, data.id_detalle_programa_modulo, data.dia, data.hora_ini, data.hora_fin)
    nuevo = Horario(**data.model_dump())
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return query_detail(db).filter(Horario.id_horario == nuevo.id_horario).first()

@router.get("/", response_model=list[HorarioListResponse])
def listar(detalle_id: int | None = None, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("horarios.ver"))):
    query = db.query(Horario)
    if detalle_id:
        query = query.filter(Horario.id_detalle_programa_modulo == detalle_id)
    return query.all()

@router.get("/{id}", response_model=HorarioResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("horarios.ver"))):
    horario = query_detail(db).filter(Horario.id_horario == id).first()
    if not horario:
        raise HTTPException(status_code=404, detail="No encontrado")
    return horario

@router.patch("/{id}", response_model=HorarioResponse)
def editar(id: int, data: HorarioUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("horarios.editar"))):
    horario = query_detail(db).filter(Horario.id_horario == id).first()
    if not horario:
        raise HTTPException(status_code=404, detail="No encontrado")
    hora_ini = data.hora_ini or horario.hora_ini
    hora_fin = data.hora_fin or horario.hora_fin
    dia = data.dia or horario.dia
    verificar_solapamiento(db, horario.id_detalle_programa_modulo, dia, hora_ini, hora_fin, excluir_id=id)
    verificar_docente(db, horario.id_detalle_programa_modulo, dia, hora_ini, hora_fin, excluir_id=id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(horario, key, value)
    db.commit()
    db.refresh(horario)
    return query_detail(db).filter(Horario.id_horario == id).first()

@router.patch("/{id}/cancelar", response_model=HorarioResponse)
def cancelar(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("horarios.editar"))):
    horario = query_detail(db).filter(Horario.id_horario == id).first()
    if not horario:
        raise HTTPException(status_code=404, detail="No encontrado")
    if horario.estado == "cancelado":
        raise HTTPException(status_code=400, detail="El horario ya está cancelado")
    horario.estado = "cancelado"
    db.commit()
    db.refresh(horario)
    return horario
