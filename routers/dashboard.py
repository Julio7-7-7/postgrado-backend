from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from database import get_db
from dependencies import get_current_user, require_permiso
from models.programa import Programa
from models.programa_version import ProgramaVersion
from models.docente import Docente
from models.tipo_programa import TipoPrograma
from models.alumno import Alumno
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.programa_version_edicion import ProgramaVersionEdicion
from models.pago import Pago
from models.transaccion_pago import TransaccionPago
from models.solicitud import Solicitud
from models.control_documentacion import ControlDocumentacion
from models.contratacion_docente import ContratacionDocente
from models.orden_pago import OrdenPago
from schemas.auth import UserResponse
from routers._utils import fecha_limite_entrega_fisica

router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"],
    dependencies=[Depends(get_current_user)]
)


@router.get("/stats")
def stats(db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("dashboard.ver"))):
    hoy = date.today()
    total_programas = db.query(func.count(Programa.id_programa)).scalar() or 0
    total_docentes = db.query(func.count(Docente.id_docente)).scalar() or 0
    total_tipos = db.query(func.count(TipoPrograma.id_tipo_programa)).scalar() or 0
    total_alumnos = db.query(func.count(Alumno.id_alumno)).scalar() or 0

    total_inscripciones = db.query(func.count(DetalleProgramaAlumno.id_detalle_programa_alumno)).scalar() or 0
    inscripciones_activas = db.query(func.count(DetalleProgramaAlumno.id_detalle_programa_alumno)).filter(
        DetalleProgramaAlumno.estado.in_(["inscrito", "incorporado"])
    ).scalar() or 0

    total_pagos_confirmados = db.query(func.count(Pago.id_pago)).join(
        TransaccionPago, TransaccionPago.id_transaccion == Pago.id_transaccion
    ).filter(
        TransaccionPago.estado == "confirmado"
    ).scalar() or 0
    monto_total_pagos = db.query(func.coalesce(func.sum(Pago.monto), 0)).join(
        TransaccionPago, TransaccionPago.id_transaccion == Pago.id_transaccion
    ).filter(
        TransaccionPago.estado == "confirmado"
    ).scalar() or 0

    # pagos confirmados de hoy
    pagos_hoy = db.query(TransaccionPago).filter(
        TransaccionPago.estado == "confirmado",
        TransaccionPago.fecha_pago == hoy,
    )
    cantidad_pagos_hoy = pagos_hoy.count() or 0
    monto_pagos_hoy = db.query(func.coalesce(func.sum(Pago.monto), 0)).join(
        TransaccionPago, TransaccionPago.id_transaccion == Pago.id_transaccion
    ).filter(
        TransaccionPago.estado == "confirmado",
        TransaccionPago.fecha_pago == hoy,
    ).scalar() or 0

    # inscripciones registradas hoy
    inscripciones_hoy = db.query(func.count(DetalleProgramaAlumno.id_detalle_programa_alumno)).filter(
        func.date(DetalleProgramaAlumno.created_at) == hoy
    ).scalar() or 0

    # módulos en curso en este momento
    modulos_en_curso = db.query(func.count(DetalleProgramaModulo.id_detalle_programa_modulo)).filter(
        DetalleProgramaModulo.estado == "en_curso"
    ).scalar() or 0

    return {
        "total_programas": total_programas,
        "total_docentes": total_docentes,
        "total_tipos": total_tipos,
        "total_alumnos": total_alumnos,
        "total_inscripciones": total_inscripciones,
        "inscripciones_activas": inscripciones_activas,
        "total_pagos_confirmados": total_pagos_confirmados,
        "monto_total_pagos": float(monto_total_pagos),
        "cantidad_pagos_hoy": cantidad_pagos_hoy,
        "monto_pagos_hoy": float(monto_pagos_hoy),
        "inscripciones_hoy": inscripciones_hoy,
        "modulos_en_curso": modulos_en_curso,
    }


@router.get("/atencion")
def atencion(db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("dashboard.ver"))):
    """Conteos accionables para el panel 'Requiere tu atención' del dashboard:
    todo lo que ya está listo para que un admin actúe hoy (no simples totales)."""
    solicitudes_pendientes = db.query(func.count(Solicitud.id_solicitud)).filter(
        Solicitud.estado == "pendiente"
    ).scalar() or 0

    documentacion_pendiente = db.query(func.count(ControlDocumentacion.id_control_documentacion)).filter(
        ControlDocumentacion.estado == "entregado"
    ).scalar() or 0

    contrataciones_pendientes = db.query(func.count(ContratacionDocente.id_contratacion)).filter(
        ContratacionDocente.estado == "pendiente"
    ).scalar() or 0

    ordenes_pendientes_cobro = db.query(func.count(OrdenPago.id_orden_pago)).filter(
        OrdenPago.estado == "emitida"
    ).scalar() or 0

    # Cálculo por fila (no es SQL puro: el plazo cuenta días hábiles,
    # sumar_dias_habiles es un loop en Python) — el universo de candidatos
    # (confirmados, carpeta no recibida, no retirados) es chico, no hace
    # falta optimizar esto a una query agregada.
    candidatos_carpeta = db.query(DetalleProgramaAlumno).options(
        joinedload(DetalleProgramaAlumno.programa_version_edicion).joinedload(ProgramaVersionEdicion.plazo_entrega_fisica)
    ).filter(
        DetalleProgramaAlumno.carpeta_fisica_recibida == False,
        DetalleProgramaAlumno.fecha_confirmacion_inscripcion.isnot(None),
        DetalleProgramaAlumno.estado != "retirado",
    ).all()
    hoy = date.today()
    carpetas_fisicas_vencidas = sum(
        1 for d in candidatos_carpeta
        if (fl := fecha_limite_entrega_fisica(d)) and fl < hoy
    )

    return {
        "solicitudes_pendientes": solicitudes_pendientes,
        "documentacion_pendiente": documentacion_pendiente,
        "contrataciones_pendientes": contrataciones_pendientes,
        "ordenes_pendientes_cobro": ordenes_pendientes_cobro,
        "carpetas_fisicas_vencidas": carpetas_fisicas_vencidas,
    }


@router.get("/documentacion-pendiente")
def documentacion_pendiente_ediciones(db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("dashboard.ver"))):
    """IDs de programa_version_edicion que tienen al menos un documento
    'entregado' sin revisar — para resaltar esas tarjetas en el índice de
    Documentación cuando se llega desde el panel 'Requiere tu atención'."""
    filas = db.query(DetalleProgramaAlumno.id_programa_version_edicion).join(
        ControlDocumentacion, ControlDocumentacion.id_detalle_programa_alumno == DetalleProgramaAlumno.id_detalle_programa_alumno
    ).filter(
        ControlDocumentacion.estado == "entregado"
    ).distinct().all()
    return [f[0] for f in filas]


def _fecha_iso(f) -> str | None:
    return f.isoformat() if f else None


@router.get("/cronograma")
def cronograma(db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("dashboard.ver"))):
    """Módulos de todas las ediciones activas (no finalizadas) con días
    restantes hasta su inicio/fin para el cronograma del dashboard."""
    hoy = date.today()
    ediciones = (
        db.query(ProgramaVersionEdicion)
        .options(
            joinedload(ProgramaVersionEdicion.programa_version)
            .joinedload(ProgramaVersion.programa)
            .joinedload(Programa.tipo_programa)
        )
        .filter(ProgramaVersionEdicion.estado != "finalizado")
        .order_by(ProgramaVersionEdicion.anio, ProgramaVersionEdicion.semestre, ProgramaVersionEdicion.edicion)
        .all()
    )

    edicion_ids = [e.id_programa_version_edicion for e in ediciones]
    modulos_todos = (
        db.query(DetalleProgramaModulo)
        .options(joinedload(DetalleProgramaModulo.modulo))
        .filter(DetalleProgramaModulo.id_programa_version_edicion.in_(edicion_ids))
        .order_by(DetalleProgramaModulo.orden)
        .all()
    ) if edicion_ids else []
    modulos_por_edicion: dict[int, list] = {}
    for dpm in modulos_todos:
        modulos_por_edicion.setdefault(dpm.id_programa_version_edicion, []).append(dpm)

    return [
        _serializar_edicion_cronograma(pve, modulos_por_edicion.get(pve.id_programa_version_edicion, []), hoy)
        for pve in ediciones
    ]


def _serializar_edicion_cronograma(pve: ProgramaVersionEdicion, modulos: list, hoy: date) -> dict:
    pv = pve.programa_version
    programa = pv.programa if pv else None

    return {
        "id_programa_version_edicion": pve.id_programa_version_edicion,
        "id_programa": pv.id_programa if pv else None,
        "id_programa_version": pve.id_programa_version,
        "programa": programa.nombre_programa if programa else "",
        "tipo_programa": programa.tipo_programa.nombre if programa and programa.tipo_programa else "",
        "version": pv.version if pv else 0,
        "edicion": pve.edicion,
        "anio": pve.anio,
        "semestre": pve.semestre,
        "modalidad": pve.modalidad,
        "estado": pve.estado,
        "fecha_inicio_edicion": _fecha_iso(pve.fecha_inicio),
        "fecha_fin_edicion": _fecha_iso(pve.fecha_fin),
        "modulos": [
            {
                "id_detalle_programa_modulo": dpm.id_detalle_programa_modulo,
                "orden": dpm.orden,
                "nombre": dpm.modulo.nombre_modulo if dpm.modulo else f"Módulo #{dpm.id_modulo}",
                "sigla": dpm.modulo.sigla if dpm.modulo else "",
                "modalidad_dictado": dpm.modalidad,
                "estado": dpm.estado,
                "fecha_inicio": _fecha_iso(dpm.fecha_inicio),
                "fecha_fin": _fecha_iso(dpm.fecha_fin),
                "dias_para_inicio": (dpm.fecha_inicio - hoy).days if dpm.fecha_inicio else None,
                "dias_para_fin": (dpm.fecha_fin - hoy).days if dpm.fecha_fin else None,
            }
            for dpm in modulos
        ],
    }
