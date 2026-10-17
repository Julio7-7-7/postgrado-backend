from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import get_db
from dependencies import get_current_user, require_permiso
from models.alumno import Alumno
from models.carrera import Carrera
from models.certificado_notas import CertificadoNotas
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.modalidad_academica import ModalidadAcademica
from models.modulo import Modulo
from models.nota import Nota
from models.programa import Programa
from models.programa_version import ProgramaVersion
from models.programa_version_edicion import ProgramaVersionEdicion
from models.transaccion_pago import TransaccionPago
from routers.pagos.matriz import _estado_financiero, _PrefetchFinanciero
from schemas.auth import UserResponse
from schemas.enums import clasificar_nota, NotaCalificacion

router = APIRouter(
    prefix="/reportes",
    tags=["Reportes"],
    dependencies=[Depends(get_current_user)],
)

ESTADOS_CON_DEUDA = {"inscrito", "incorporado", "finalizado", "graduado"}
ESTADOS_POBLACION_LABEL = {
    "inscrito": "Inscritos",
    "incorporado": "Incorporados",
    "finalizado": "Finalizados",
    "graduado": "Graduados",
    "retirado": "Retirados",
    "abandono": "Abandonos",
}
ORDEN_CLASIFICACION = ["sobresaliente", "distinguido", "bueno", "suficiente", "insuficiente", "abandono"]
CALIFICACIONES_APRUEBAN = {
    NotaCalificacion.SUFICIENTE,
    NotaCalificacion.BUENO,
    NotaCalificacion.DISTINGUIDO,
    NotaCalificacion.SOBRESALIENTE,
}


def _validar_rango(desde: str | None, hasta: str | None) -> tuple[date, date]:
    hoy = date.today()
    d = date.fromisoformat(desde) if desde else hoy.replace(year=hoy.year - 1)
    h = date.fromisoformat(hasta) if hasta else hoy
    if d > h:
        raise HTTPException(status_code=400, detail="La fecha 'desde' no puede ser mayor que 'hasta'")
    return d, h


def _edicion_ids_por_segmento(
    db: Session,
    id_programa: int | None,
    id_version: int | None,
) -> set[int]:
    q = db.query(ProgramaVersionEdicion.id_programa_version_edicion).join(
        ProgramaVersion,
        ProgramaVersion.id_programa_version == ProgramaVersionEdicion.id_programa_version,
    )
    if id_version:
        q = q.filter(ProgramaVersion.id_programa_version == id_version)
    elif id_programa:
        q = q.filter(ProgramaVersion.id_programa == id_programa)
    return {r[0] for r in q.all()}


def _aplicar_dpa(
    query,
    id_carrera: int | None,
    id_modalidad_academica: int | None,
):
    """Filtros que viven en la inscripción (detalle_programa_alumno)."""
    if id_carrera:
        query = query.filter(DetalleProgramaAlumno.id_carrera == id_carrera)
    if id_modalidad_academica:
        query = query.filter(DetalleProgramaAlumno.id_modalidad_academica == id_modalidad_academica)
    return query


def _aplicar_edicion(
    query,
    db: Session,
    columna_edicion,
    id_programa: int | None,
    id_version: int | None,
    id_edicion: int | None,
):
    """Filtros de programa/versión/edición sobre la columna que ya está unida a la edición."""
    if id_edicion:
        return query.filter(columna_edicion == id_edicion)
    if id_programa or id_version:
        ids = _edicion_ids_por_segmento(db, id_programa, id_version)
        return query.filter(columna_edicion.in_(ids) if ids else columna_edicion == -1)
    return query


def _filtro_devuelto(
    id_carrera: int | None,
    id_modalidad_academica: int | None,
    id_programa: int | None,
    id_version: int | None,
    id_edicion: int | None,
) -> dict:
    return {
        "id_carrera": id_carrera,
        "id_modalidad_academica": id_modalidad_academica,
        "id_programa": id_programa,
        "id_version": id_version,
        "id_edicion": id_edicion,
    }


@router.get("/opciones")
def opciones_reportes(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("reportes.ver")),
):
    programas = db.query(Programa).order_by(Programa.nombre_programa).all()
    carreras = db.query(Carrera).order_by(Carrera.nombre).all()
    modalidades = (
        db.query(ModalidadAcademica)
        .filter(ModalidadAcademica.estado == "activo")
        .order_by(ModalidadAcademica.nombre_modalidad)
        .all()
    )
    ediciones = (
        db.query(ProgramaVersionEdicion)
        .join(ProgramaVersion, ProgramaVersion.id_programa_version == ProgramaVersionEdicion.id_programa_version)
        .options(joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa))
        .order_by(
            ProgramaVersionEdicion.anio.desc(),
            ProgramaVersionEdicion.semestre.desc(),
        )
        .all()
    )

    cabeceras = []
    for e in ediciones:
        pv = e.programa_version
        prog = pv.programa if pv else None
        cabeceras.append({
            "id_programa_version_edicion": e.id_programa_version_edicion,
            "id_programa_version": e.id_programa_version,
            "id_programa": pv.id_programa if pv else None,
            "programa": prog.nombre_programa if prog else "Programa",
            "version": pv.version if pv else None,
            "edicion": e.edicion,
            "anio": e.anio,
            "semestre": e.semestre,
            "modalidad": e.modalidad,
            "estado": e.estado,
            "fecha_inicio": str(e.fecha_inicio) if e.fecha_inicio else None,
            "fecha_fin": str(e.fecha_fin) if e.fecha_fin else None,
        })

    return {
        "programas": [
            {
                "id_programa": p.id_programa,
                "nombre": p.nombre_programa,
                "versiones": [
                    {
                        "id_programa_version": v.id_programa_version,
                        "version": v.version,
                        "ediciones": [
                            {
                                "id_programa_version_edicion": e.id_programa_version_edicion,
                                "edicion": e.edicion,
                                "anio": e.anio,
                                "semestre": e.semestre,
                                "modalidad": e.modalidad,
                                "estado": e.estado,
                                "fecha_inicio": str(e.fecha_inicio) if e.fecha_inicio else None,
                                "fecha_fin": str(e.fecha_fin) if e.fecha_fin else None,
                            }
                            for e in v.ediciones
                        ],
                    }
                    for v in p.versiones
                ],
            }
            for p in programas
        ],
        "carreras": [{"id_carrera": c.id_carrera, "nombre": c.nombre, "codigo": c.codigo} for c in carreras],
        "modalidades": [
            {"id_modalidad_academica": m.id_modalidad_academica, "nombre": m.nombre_modalidad}
            for m in modalidades
        ],
        "ediciones": cabeceras,
    }


def _ingresos(
    db: Session,
    desde: date,
    hasta: date,
    id_carrera: int | None,
    id_modalidad_academica: int | None,
    id_programa: int | None,
    id_version: int | None,
    id_edicion: int | None,
):
    """Agregado en SQL (por mes y por programa): no carga las transacciones a memoria."""

    def base():
        q = (
            db.query(TransaccionPago)
            .join(
                DetalleProgramaAlumno,
                DetalleProgramaAlumno.id_detalle_programa_alumno == TransaccionPago.id_detalle_programa_alumno,
            )
            .join(
                ProgramaVersionEdicion,
                ProgramaVersionEdicion.id_programa_version_edicion == DetalleProgramaAlumno.id_programa_version_edicion,
            )
            .filter(
                TransaccionPago.estado == "confirmado",
                TransaccionPago.fecha_pago >= desde,
                TransaccionPago.fecha_pago <= hasta,
            )
        )
        q = _aplicar_dpa(q, id_carrera, id_modalidad_academica)
        return _aplicar_edicion(
            q, db, DetalleProgramaAlumno.id_programa_version_edicion, id_programa, id_version, id_edicion
        )

    mes_expr = func.to_char(TransaccionPago.fecha_pago, "YYYY-MM")
    por_mes = (
        base()
        .with_entities(mes_expr.label("periodo"), func.sum(TransaccionPago.monto_total).label("monto"))
        .group_by(mes_expr)
        .order_by(mes_expr)
        .all()
    )

    por_programa = (
        base()
        .join(ProgramaVersion, ProgramaVersion.id_programa_version == ProgramaVersionEdicion.id_programa_version)
        .join(Programa, Programa.id_programa == ProgramaVersion.id_programa)
        .with_entities(Programa.nombre_programa.label("programa"), func.sum(TransaccionPago.monto_total).label("monto"))
        .group_by(Programa.nombre_programa)
        .order_by(Programa.nombre_programa)
        .all()
    )

    return {
        "total": round(sum(float(m or 0) for _, m in por_mes), 2),
        "por_mes": [{"periodo": k, "monto": round(float(v or 0), 2)} for k, v in por_mes],
        "por_programa": [{"programa": k, "monto": round(float(v or 0), 2)} for k, v in por_programa],
    }


def _deudores_snapshot(
    db: Session,
    id_carrera: int | None,
    id_modalidad_academica: int | None,
    id_programa: int | None,
    id_version: int | None,
    id_edicion: int | None,
):
    query = db.query(DetalleProgramaAlumno).filter(DetalleProgramaAlumno.estado.in_(ESTADOS_CON_DEUDA))
    query = _aplicar_dpa(query, id_carrera, id_modalidad_academica)
    if id_programa or id_version or id_edicion:
        query = _aplicar_edicion(
            query, db, DetalleProgramaAlumno.id_programa_version_edicion, id_programa, id_version, id_edicion
        )

    detalles = query.all()

    edicion_ids = {d.id_programa_version_edicion for d in detalles}
    ediciones = (
        db.query(ProgramaVersionEdicion)
        .filter(ProgramaVersionEdicion.id_programa_version_edicion.in_(edicion_ids))
        .options(joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa))
        .all()
        if edicion_ids
        else []
    )
    edicion_por_id = {e.id_programa_version_edicion: e for e in ediciones}

    modulos_por_edicion: dict[int, list] = {eid: [] for eid in edicion_ids}
    todos_dpm = (
        db.query(DetalleProgramaModulo)
        .filter(DetalleProgramaModulo.id_programa_version_edicion.in_(edicion_ids))
        .order_by(DetalleProgramaModulo.orden)
        .all()
    ) if edicion_ids else []
    for dpm in todos_dpm:
        modulos_por_edicion[dpm.id_programa_version_edicion].append(dpm)

    alumnos_ids = {d.id_alumno for d in detalles}
    alumnos = db.query(Alumno).filter(Alumno.id_alumno.in_(alumnos_ids)).all() if alumnos_ids else []
    alumno_por_id = {a.id_alumno: a for a in alumnos}

    carrera_ids = {d.id_carrera for d in detalles if d.id_carrera}
    carreras = db.query(Carrera).filter(Carrera.id_carrera.in_(carrera_ids)).all() if carrera_ids else []
    carrera_por_id = {c.id_carrera: c.nombre for c in carreras}

    deuda_total = 0.0
    deudores: list[dict] = []
    deuda_por_programa: dict[str, float] = {}

    prefetch = _PrefetchFinanciero(db, [d.id_detalle_programa_alumno for d in detalles])
    for detalle in detalles:
        edicion = edicion_por_id.get(detalle.id_programa_version_edicion)
        if not edicion:
            continue
        dpm_list = modulos_por_edicion.get(edicion.id_programa_version_edicion, [])
        precio = float(edicion.precio or 0)
        matricula_monto = float(edicion.matricula or 0)
        est = _estado_financiero(db, detalle, dpm_list, precio, matricula_monto, prefetch=prefetch)
        total_esperado = est["matricula_esperado"] + est["total_esperado_cuotas"] + est["otros_pagado"]
        saldo = round(total_esperado - est["total_pagado"], 2)
        if saldo <= 0:
            continue

        deuda_total += saldo
        alumno = alumno_por_id.get(detalle.id_alumno)
        prog = edicion.programa_version.programa.nombre_programa if edicion.programa_version and edicion.programa_version.programa else "Programa"
        deuda_por_programa[prog] = round(deuda_por_programa.get(prog, 0.0) + saldo, 2)
        deudores.append({
            "id_detalle_programa_alumno": detalle.id_detalle_programa_alumno,
            "id_alumno": detalle.id_alumno,
            "nombre": alumno.nombre if alumno else "N/A",
            "apellido": alumno.apellido if alumno else "N/A",
            "ci": alumno.ci if alumno else None,
            "celular": alumno.celular if alumno else None,
            "correo": alumno.correo if alumno else None,
            "carrera": carrera_por_id.get(detalle.id_carrera) if detalle.id_carrera else None,
            "programa": prog,
            "estado": detalle.estado,
            "saldo": saldo,
        })

    por_carrera: dict[str, dict] = {}
    for d in deudores:
        clave = d["carrera"] or "Sin carrera"
        grupo = por_carrera.setdefault(clave, {"carrera": clave, "deuda": 0.0, "cantidad": 0, "deudores": []})
        grupo["deuda"] = round(grupo["deuda"] + d["saldo"], 2)
        grupo["cantidad"] += 1
        grupo["deudores"].append(d)
    for g in por_carrera.values():
        g["deudores"].sort(key=lambda x: (x["apellido"], x["nombre"]))

    return {
        "deuda_total": round(deuda_total, 2),
        "cantidad_deudores": len(deudores),
        "deuda_por_programa": [{"programa": k, "deuda": v} for k, v in sorted(deuda_por_programa.items())],
        "por_carrera": sorted(
            (
                {"carrera": k, "deuda": v["deuda"], "cantidad": v["cantidad"], "deudores": v["deudores"]}
                for k, v in por_carrera.items()
            ),
            key=lambda g: g["deuda"],
            reverse=True,
        ),
        "deudores": deudores,
    }


@router.get("/economico/ingresos")
def reporte_economico_ingresos(
    desde: str | None = Query(None),
    hasta: str | None = Query(None),
    id_carrera: int | None = Query(None),
    id_modalidad_academica: int | None = Query(None),
    id_programa: int | None = Query(None),
    id_version: int | None = Query(None),
    id_edicion: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("reportes.ver")),
):
    d, h = _validar_rango(desde, hasta)
    return {
        "desde": str(d),
        "hasta": str(h),
        "filtro": _filtro_devuelto(id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion),
        "ingresos": _ingresos(db, d, h, id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion),
    }


@router.get("/economico/deuda")
def reporte_economico_deuda(
    desde: str | None = Query(None),
    hasta: str | None = Query(None),
    id_carrera: int | None = Query(None),
    id_modalidad_academica: int | None = Query(None),
    id_programa: int | None = Query(None),
    id_version: int | None = Query(None),
    id_edicion: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("reportes.ver")),
):
    d, h = _validar_rango(desde, hasta)
    deudores = _deudores_snapshot(db, id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion)
    return {
        "desde": str(d),
        "hasta": str(h),
        "filtro": _filtro_devuelto(id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion),
        "deuda": {
            "total": deudores["deuda_total"],
            "cantidad_deudores": deudores["cantidad_deudores"],
            "por_programa": deudores["deuda_por_programa"],
        },
        "deudores_por_carrera": deudores["por_carrera"],
    }


@router.get("/economico/deudores")
def reporte_economico_deudores(
    desde: str | None = Query(None),
    hasta: str | None = Query(None),
    id_carrera: int | None = Query(None),
    id_modalidad_academica: int | None = Query(None),
    id_programa: int | None = Query(None),
    id_version: int | None = Query(None),
    id_edicion: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("reportes.ver")),
):
    d, h = _validar_rango(desde, hasta)
    deudores = _deudores_snapshot(db, id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion)
    return {
        "desde": str(d),
        "hasta": str(h),
        "filtro": _filtro_devuelto(id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion),
        "deudores": deudores["deudores"],
    }


@router.get("/poblacion")
def reporte_poblacion(
    desde: str | None = Query(None),
    hasta: str | None = Query(None),
    id_carrera: int | None = Query(None),
    id_modalidad_academica: int | None = Query(None),
    id_programa: int | None = Query(None),
    id_version: int | None = Query(None),
    id_edicion: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("reportes.ver")),
):
    d, h = _validar_rango(desde, hasta)

    query = (
        db.query(DetalleProgramaAlumno)
        .join(
            ProgramaVersionEdicion,
            ProgramaVersionEdicion.id_programa_version_edicion == DetalleProgramaAlumno.id_programa_version_edicion,
        )
        .options(joinedload(DetalleProgramaAlumno.programa_version_edicion).joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa))
        .filter(
            DetalleProgramaAlumno.fecha_inscripcion.isnot(None),
            DetalleProgramaAlumno.fecha_inscripcion >= d,
            DetalleProgramaAlumno.fecha_inscripcion <= h,
        )
    )
    query = _aplicar_dpa(query, id_carrera, id_modalidad_academica)
    if id_programa or id_version or id_edicion:
        query = _aplicar_edicion(
            query, db, DetalleProgramaAlumno.id_programa_version_edicion, id_programa, id_version, id_edicion
        )

    detalles = query.all()

    por_estado: dict[str, int] = {k: 0 for k in ESTADOS_POBLACION_LABEL}
    incorporaciones = 0
    por_programa: dict[str, dict] = {}
    por_mes: dict[str, int] = {}

    for detalle in detalles:
        estado = detalle.estado
        por_estado[estado] = por_estado.get(estado, 0) + 1

        if detalle.es_incorporacion:
            incorporaciones += 1

        edicion = detalle.programa_version_edicion
        prog = edicion.programa_version.programa.nombre_programa if edicion and edicion.programa_version and edicion.programa_version.programa else "Programa"
        g = por_programa.setdefault(prog, {"programa": prog, "cantidad": 0, "retirados": 0, "graduados": 0})
        g["cantidad"] += 1
        if detalle.estado == "retirado":
            g["retirados"] += 1
        if detalle.estado == "graduado":
            g["graduados"] += 1

        if detalle.fecha_inscripcion:
            clave_mes = str(detalle.fecha_inscripcion)[:7]
            por_mes[clave_mes] = por_mes.get(clave_mes, 0) + 1

    egresados_informe = db.query(CertificadoNotas).filter(
        CertificadoNotas.fecha_emision >= d,
        CertificadoNotas.fecha_emision <= h,
        CertificadoNotas.procedencia == "informe",
    ).count()

    egresados_profesional = db.query(CertificadoNotas).filter(
        CertificadoNotas.fecha_emision >= d,
        CertificadoNotas.fecha_emision <= h,
        CertificadoNotas.procedencia != "informe",
    ).count()

    return {
        "desde": str(d),
        "hasta": str(h),
        "filtro": _filtro_devuelto(id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion),
        "total": len(detalles),
        "por_estado": [
            {"estado": k, "label": ESTADOS_POBLACION_LABEL.get(k, k), "cantidad": v}
            for k, v in por_estado.items()
        ],
        "incorporaciones": incorporaciones,
        "egresados": {
            "educacion_continua": egresados_informe,
            "profesionales": egresados_profesional,
            "total": egresados_informe + egresados_profesional,
        },
        "por_programa": sorted(por_programa.values(), key=lambda x: -x["cantidad"]),
        "evolucion": [{"periodo": k, "cantidad": v} for k, v in sorted(por_mes.items())],
    }


@router.get("/rendimiento")
def reporte_rendimiento(
    desde: str | None = Query(None),
    hasta: str | None = Query(None),
    id_carrera: int | None = Query(None),
    id_modalidad_academica: int | None = Query(None),
    id_programa: int | None = Query(None),
    id_version: int | None = Query(None),
    id_edicion: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("reportes.ver")),
):
    d, h = _validar_rango(desde, hasta)

    query = db.query(Nota).filter(Nota.fecha >= d, Nota.fecha <= h)
    if id_carrera or id_modalidad_academica:
        query = query.join(
            DetalleProgramaAlumno,
            DetalleProgramaAlumno.id_detalle_programa_alumno == Nota.id_detalle_programa_alumno,
        )
        query = _aplicar_dpa(query, id_carrera, id_modalidad_academica)
    if id_programa or id_version or id_edicion:
        query = query.join(
            DetalleProgramaModulo,
            DetalleProgramaModulo.id_detalle_programa_modulo == Nota.id_detalle_programa_modulo,
        )
        query = _aplicar_edicion(
            query, db, DetalleProgramaModulo.id_programa_version_edicion, id_programa, id_version, id_edicion
        )

    notas = query.all()

    # Mapas de módulo resueltos de una vez: antes se consultaban DPM y Módulo por nota (2N queries).
    dpm_ids = {n.id_detalle_programa_modulo for n in notas}
    dpms = db.query(DetalleProgramaModulo).filter(DetalleProgramaModulo.id_detalle_programa_modulo.in_(dpm_ids)).all() if dpm_ids else []
    dpm_por_id = {d.id_detalle_programa_modulo: d for d in dpms}
    mod_ids = {d.id_modulo for d in dpms}
    nombre_por_modulo = {
        m.id_modulo: m.nombre_modulo for m in (db.query(Modulo).filter(Modulo.id_modulo.in_(mod_ids)).all() if mod_ids else [])
    }

    total = 0.0
    clasificacion: dict[str, int] = {}
    por_modulo: dict[int, dict] = {}
    aprobados = 0
    reprobados = 0

    for n in notas:
        val = float(n.nota)
        total += val
        c = clasificar_nota(val)
        clasificacion[c.value] = clasificacion.get(c.value, 0) + 1

        aprobado = c in CALIFICACIONES_APRUEBAN
        if aprobado:
            aprobados += 1
        else:
            reprobados += 1

        dpm = dpm_por_id.get(n.id_detalle_programa_modulo)
        if not dpm:
            continue
        g = por_modulo.setdefault(dpm.id_detalle_programa_modulo, {
            "id_detalle_programa_modulo": dpm.id_detalle_programa_modulo,
            "orden": dpm.orden,
            "nombre": nombre_por_modulo.get(dpm.id_modulo, f"Módulo #{dpm.id_modulo}"),
            "suma": 0.0,
            "cantidad": 0,
            "aprobados": 0,
            "reprobados": 0,
        })
        g["suma"] += val
        g["cantidad"] += 1
        if aprobado:
            g["aprobados"] += 1
        else:
            g["reprobados"] += 1

    for g in por_modulo.values():
        g["promedio"] = round(g["suma"] / g["cantidad"], 2)
        g.pop("suma", None)

    return {
        "desde": str(d),
        "hasta": str(h),
        "filtro": _filtro_devuelto(id_carrera, id_modalidad_academica, id_programa, id_version, id_edicion),
        "total_notas": len(notas),
        "promedio_general": round(total / len(notas), 2) if notas else 0,
        "por_clasificacion": [
            {"clasificacion": c, "cantidad": clasificacion.get(c, 0)} for c in ORDEN_CLASIFICACION
        ],
        "por_modulo": sorted(por_modulo.values(), key=lambda x: x["orden"]),
        "aprobados": aprobados,
        "reprobados": reprobados,
    }
