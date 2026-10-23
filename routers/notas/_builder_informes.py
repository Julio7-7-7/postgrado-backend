from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from models.programa_version_edicion import ProgramaVersionEdicion
from models.programa_version import ProgramaVersion
from models.programa import Programa
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.nota import Nota
from models.carrera import Carrera
from models.certificado_notas import CertificadoNotas
from models.escala_calificacion import EscalaCalificacion
from schemas.informe_notas import InformeNotasRequest
from schemas.enums import clasificar_nota, redondear_nota
from routers.pagos.helpers import saldo_pendiente_dpas

ESTADOS_INCLUIDOS = ("inscrito", "incorporado", "finalizado", "graduado")

# Fallback para ediciones sin escala de calificación anclada (creadas antes
# de que existiera esta configuración, o de un tipo de programa que nunca
# definió una escala propia) — mismo valor que regía antes de que la escala
# fuera configurable.
NOTA_APROBATORIA = 66


def _resolver_escala(db: Session, id_edicion: int) -> EscalaCalificacion | None:
    """Escala de calificación anclada a la edición. Nunca se recalcula con
    la escala vigente HOY: si cambia mientras la edición sigue corriendo,
    sus notas se siguen clasificando con la que tenía al crearse."""
    pve = db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.escala_calificacion).joinedload(EscalaCalificacion.tramos)
    ).filter(ProgramaVersionEdicion.id_programa_version_edicion == id_edicion).first()
    return pve.escala_calificacion if pve else None


def _nota_minima_aprobacion(escala: EscalaCalificacion | None) -> int:
    if not escala or not escala.tramos:
        return NOTA_APROBATORIA
    tramos = sorted(escala.tramos, key=lambda t: t.orden)
    return tramos[0].nota_tope + 1


def _clasificar_con_escala(nota: float, escala: EscalaCalificacion | None) -> str:
    if not escala or not escala.tramos:
        return clasificar_nota(nota).value
    if nota == 0:
        return "abandono"
    for t in sorted(escala.tramos, key=lambda t: t.orden):
        if t.nota_tope is None or nota <= t.nota_tope:
            return t.nombre
    return escala.tramos[-1].nombre


def _es_educacion_continua(d) -> bool:
    """Definición única de Educación Continua por modalidad (fallback a carrera)."""
    if d.id_carrera is not None:
        return True
    modalidad = d.modalidad_academica.nombre_modalidad if d.modalidad_academica else ""
    return modalidad.strip().lower() == "educación continua"


def _nombre_modalidad(d) -> str:
    return d.modalidad_academica.nombre_modalidad if d.modalidad_academica else "Sin modalidad"


def _arreglar_alumno(d) -> dict:
    a = d.alumno
    modalidad_nombre = _nombre_modalidad(d)
    es_ec = _es_educacion_continua(d)
    return {
        "id_alumno": a.id_alumno,
        "id_detalle_programa_alumno": d.id_detalle_programa_alumno,
        "nombre": a.nombre,
        "apellido": a.apellido,
        "ci": a.ci,
        "numero_registro": a.numero_registro,
        "modalidad_nombre": modalidad_nombre,
        "es_educacion_continua": es_ec,
    }


def _nombre_modulo(dpm: DetalleProgramaModulo) -> str:
    return dpm.modulo.nombre_modulo if dpm.modulo else f"Modulo #{dpm.id_modulo}"


def resolver_edicion(db: Session, id_edicion: int):
    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edicion no encontrada")
    pv = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa_version == pve.id_programa_version
    ).first()
    programa = db.query(Programa).filter(
        Programa.id_programa == pv.id_programa
    ).first() if pv else None
    return pve, pv, programa


def modulos_edicion(db: Session, id_edicion: int):
    return db.query(DetalleProgramaModulo).options(
        joinedload(DetalleProgramaModulo.modulo)
    ).filter(
        DetalleProgramaModulo.id_programa_version_edicion == id_edicion
    ).order_by(DetalleProgramaModulo.orden).all()


def calcular_elegibilidad(db: Session, id_edicion: int, dpas: list, nota_map: dict, id_dmps: list) -> dict:
    """Cruce de elegibilidad por alumno: notas completas y aprobadas + pagos al día + sin certificado previo."""
    nota_minima = _nota_minima_aprobacion(_resolver_escala(db, id_edicion))
    saldos = saldo_pendiente_dpas(db, id_edicion, dpas)
    con_certificado = set()
    if dpas:
        con_certificado = {
            c.id_alumno for c in db.query(CertificadoNotas.id_alumno).filter(
                CertificadoNotas.id_programa_version_edicion == id_edicion
            ).all()
        }

    resultado = {}
    for d in dpas:
        notas = [nota_map.get((d.id_detalle_programa_alumno, m)) for m in id_dmps]
        cargadas = [n for n in notas if n is not None]
        todas = len(cargadas) == len(notas)
        aprobada = todas and all(n >= nota_minima for n in notas)

        estado = None
        elegible = False
        saldo = saldos.get(d.id_detalle_programa_alumno, 0.0)
        pago_incompleto = saldo > 0.005
        if not todas:
            estado = "Notas pendientes"
        elif not aprobada:
            estado = "Notas reprobadas"
        elif pago_incompleto:
            estado = "Pagos incompletos"
        elif d.id_alumno in con_certificado:
            estado = "Con certificado previo"
        else:
            estado = "Completo"
            elegible = True

        if not todas:
            estado_notas = "Pendientes"
        elif not aprobada:
            estado_notas = "Reprobadas"
        else:
            estado_notas = "Aprobadas"
        estado_pagos = "Pendiente" if pago_incompleto else "Completo"

        resultado[d.id_detalle_programa_alumno] = {
            "notas": notas,
            "aprobada": aprobada,
            "elegible": elegible,
            "estado": estado,
            "estado_notas": estado_notas,
            "estado_pagos": estado_pagos,
            "promedio": redondear_nota(sum(cargadas) / len(cargadas)) if cargadas else None,
        }
    return resultado


def armar_contenido(db: Session, request: InformeNotasRequest) -> dict:
    pve, pv, programa = resolver_edicion(db, request.id_programa_version_edicion)
    todos_dmps = modulos_edicion(db, request.id_programa_version_edicion)
    if not todos_dmps:
        raise HTTPException(status_code=400, detail="La edicion no tiene modulos")

    es_final = request.tipo == "final"
    if es_final:
        seleccion = todos_dmps
    else:
        if not request.id_modulos:
            raise HTTPException(status_code=400, detail="Seleccione al menos un modulo")
        seleccion = [d for d in todos_dmps if d.id_detalle_programa_modulo in request.id_modulos]
        faltantes = set(request.id_modulos) - {d.id_detalle_programa_modulo for d in seleccion}
        if faltantes:
            raise HTTPException(status_code=400, detail=f"Modulos {sorted(faltantes)} no pertenecen a la edicion")

    id_dmps = [d.id_detalle_programa_modulo for d in seleccion]

    carreras_map = {None: {"id_carrera": None, "nombre": "Sin carrera"}}
    for c in db.query(Carrera).filter(Carrera.estado == "activo").all():
        carreras_map[c.id_carrera] = {"id_carrera": c.id_carrera, "nombre": c.nombre}

    dpas = db.query(DetalleProgramaAlumno).options(
        joinedload(DetalleProgramaAlumno.alumno),
        joinedload(DetalleProgramaAlumno.modalidad_academica),
    ).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == request.id_programa_version_edicion,
        DetalleProgramaAlumno.estado.in_(ESTADOS_INCLUIDOS),
    ).all()
    if not dpas:
        raise HTTPException(status_code=400, detail="La edicion no tiene alumnos inscritos")

    dpas_retirados = []
    if not es_final:
        dpas_retirados = db.query(DetalleProgramaAlumno).options(
            joinedload(DetalleProgramaAlumno.alumno),
            joinedload(DetalleProgramaAlumno.modalidad_academica),
        ).filter(
            DetalleProgramaAlumno.id_programa_version_edicion == request.id_programa_version_edicion,
            DetalleProgramaAlumno.estado == "retirado",
        ).all()

    dpa_ids = [d.id_detalle_programa_alumno for d in dpas]
    nota_map = {}
    if id_dmps:
        for n in db.query(Nota).filter(
            Nota.id_detalle_programa_alumno.in_(dpa_ids),
            Nota.id_detalle_programa_modulo.in_(id_dmps),
        ).all():
            nota_map[(n.id_detalle_programa_alumno, n.id_detalle_programa_modulo)] = float(n.nota)

    elegibilidad = calcular_elegibilidad(db, request.id_programa_version_edicion, dpas, nota_map, id_dmps)

    def _build_carrera(alumnos_grupo: list, dpas_retirados_grupo: list, id_carrera, nombre_carrera) -> dict:
        alumnos_grupo.sort(key=lambda d: (d.alumno.apellido, d.alumno.nombre))
        matriz_columnas = [
            {
                "id_detalle_programa_modulo": dpm.id_detalle_programa_modulo,
                "nombre_modulo": _nombre_modulo(dpm),
                "sigla": dpm.modulo.sigla if dpm.modulo else "",
            }
            for dpm in seleccion
        ]
        matrices_ids = [c["id_detalle_programa_modulo"] for c in matriz_columnas]

        matriz_filas = []
        for d in alumnos_grupo:
            det = elegibilidad[d.id_detalle_programa_alumno]
            notas_col = [nota_map.get((d.id_detalle_programa_alumno, m)) for m in matrices_ids]
            matriz_filas.append({
                **_arreglar_alumno(d),
                "notas": notas_col,
                "promedio": det["promedio"],
                "aprobada": det["aprobada"],
                "elegible": det["elegible"],
                "estado": det["estado"],
                "estado_notas": det["estado_notas"],
                "estado_pagos": det["estado_pagos"],
                "cumple": bool(det["elegible"]),
                "retirado": False,
            })

        # Final filtra solo cumplidores; borrador incluye todos (retirados al final).
        if es_final:
            matriz_filas = [f for f in matriz_filas if f["cumple"]]
        else:
            dpas_retirados_grupo.sort(key=lambda d: (d.alumno.apellido, d.alumno.nombre))
            for d in dpas_retirados_grupo:
                matriz_filas.append({
                    **_arreglar_alumno(d),
                    "notas": [None] * len(matrices_ids),
                    "promedio": None,
                    "aprobada": False,
                    "elegible": False,
                    "estado": "Retirado",
                    "estado_notas": "Retirado",
                    "estado_pagos": "Retirado",
                    "cumple": False,
                    "retirado": True,
                })

        return {
            "id_carrera": id_carrera,
            "nombre": nombre_carrera,
            "matriz_columnas": matriz_columnas,
            "matriz_filas": matriz_filas,
        }

    # Agrupar por modalidad académica; EC se subdivide por carrera.
    modalidades: dict = {}
    for d in dpas:
        es_ec = _es_educacion_continua(d)
        key_modal = ("educación continua" if es_ec else (_nombre_modalidad(d).strip().lower() or "sin modalidad"))
        mod_entry = modalidades.setdefault(key_modal, {
            "nombre": ("Educación Continua" if es_ec else (_nombre_modalidad(d) or "Sin modalidad")),
            "es_educacion_continua": es_ec,
            "carreras": {},
        })
        carr_key = d.id_carrera if (es_ec and d.id_carrera in carreras_map) else None
        mod_entry["carreras"].setdefault(carr_key, []).append(d)

    modalidades_resultado = []
    for mod_key in sorted(modalidades.keys()):
        mod = modalidades[mod_key]
        carreras_resultado = []
        for carr_key, alumnos_grupo in mod["carreras"].items():
            id_carrera = carreras_map[carr_key]["id_carrera"]
            nombre_carrera = carreras_map[carr_key]["nombre"]
            retirados_grupo = [
                d for d in dpas_retirados
                if (d.id_carrera if (mod["es_educacion_continua"] and d.id_carrera in carreras_map) else None) == carr_key
            ]
            carreras_resultado.append(_build_carrera(alumnos_grupo, retirados_grupo, id_carrera, nombre_carrera))
        modalidades_resultado.append({
            "nombre": mod["nombre"],
            "es_educacion_continua": mod["es_educacion_continua"],
            "carreras": carreras_resultado,
        })

    # Legacy: aplanar todas las carreras (para resumen y compatibilidad de snapshot viejo).
    carreras_resultado_flat = [
        c for mod in modalidades_resultado for c in mod["carreras"]
    ]

    todas_notas = all(
        nota_map.get((d.id_detalle_programa_alumno, m)) is not None
        for d in dpas for m in id_dmps
    )
    edicion_finalizada = pve.estado == "finalizado"
    if es_final:
        if not edicion_finalizada:
            raise HTTPException(status_code=400, detail="Informe final: la edicion no esta finalizada")

    total_alumnos = 0
    aprobados = 0
    completos = 0
    resumen_carreras = []
    for g in carreras_resultado_flat:
        filas = g["matriz_filas"]
        n = len(filas)
        ap = sum(1 for f in filas if f["aprobada"])
        com = sum(1 for f in filas if f["elegible"])
        total_alumnos += n
        aprobados += ap
        completos += com
        resumen_carreras.append({"id_carrera": g["id_carrera"], "nombre": g["nombre"], "alumnos": n, "completos": com})

    return {
        "tipo": request.tipo,
        "id_programa_version_edicion": request.id_programa_version_edicion,
        "edicion_desc": None,
        "programa_nombre": programa.nombre_programa if programa else "",
        "version": pv.version if pv else 0,
        "edicion": pve.edicion,
        "semestre": pve.semestre,
        "anio": pve.anio,
        "carreras": carreras_resultado_flat,
        "modalidades": modalidades_resultado,
        "todas_notas": todas_notas,
        "edicion_finalizada": edicion_finalizada,
        "resumen": {
            "total_alumnos": total_alumnos,
            "total_aprobados": aprobados,
            "total_reprobados": max(total_alumnos - aprobados, 0),
            "completos": completos,
            "carreras": resumen_carreras,
        },
    }


def contexto_certificados_batch(db: Session, id_edicion: int, alumno_ids: list) -> dict:
    """Precarga compartida por TODOS los alumnos de una tanda de certificados
    de la misma edición: resolver_edicion()/modulos_edicion() una sola vez
    (antes se repetían por alumno, siempre con el mismo resultado), más los
    DetalleProgramaAlumno y Nota de todos los alumnos en una sola consulta
    cada uno. Pasar el resultado a datos_certificado(contexto=...)."""
    pve, pv, programa = resolver_edicion(db, id_edicion)
    dmps = modulos_edicion(db, id_edicion)

    detalles = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == id_edicion,
        DetalleProgramaAlumno.id_alumno.in_(alumno_ids),
    ).all() if alumno_ids else []
    detalle_por_alumno = {d.id_alumno: d for d in detalles}

    dpa_ids = [d.id_detalle_programa_alumno for d in detalles]
    notas_por_dpa: dict[int, dict] = {}
    if dpa_ids:
        for n in db.query(Nota).filter(Nota.id_detalle_programa_alumno.in_(dpa_ids)).all():
            notas_por_dpa.setdefault(n.id_detalle_programa_alumno, {})[n.id_detalle_programa_modulo] = float(n.nota)

    return {
        "pve": pve, "pv": pv, "programa": programa, "dmps": dmps,
        "detalle_por_alumno": detalle_por_alumno, "notas_por_dpa": notas_por_dpa,
    }


def datos_certificado(db: Session, id_edicion: int, id_alumno: int, *, contexto: dict | None = None) -> dict | None:
    """Snapshot congelado del alumno en la edición para el certificado de
    notas. Sin `contexto` (default), consulta por su cuenta — el
    comportamiento de siempre, para un solo certificado. Con `contexto`
    (ver contexto_certificados_batch), usa datos ya cargados por lote para
    toda la tanda, sin repetir resolver_edicion/modulos_edicion/Nota por
    cada alumno."""
    if contexto is not None:
        pve, pv, programa, dmps = contexto["pve"], contexto["pv"], contexto["programa"], contexto["dmps"]
        d = contexto["detalle_por_alumno"].get(id_alumno)
        if not d:
            return None
        nota_map = contexto["notas_por_dpa"].get(d.id_detalle_programa_alumno, {})
    else:
        pve, pv, programa = resolver_edicion(db, id_edicion)
        d = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_programa_version_edicion == id_edicion,
            DetalleProgramaAlumno.id_alumno == id_alumno,
        ).first()
        if not d:
            return None

        dmps = modulos_edicion(db, id_edicion)
        nota_map = {
            n.id_detalle_programa_modulo: float(n.nota)
            for n in db.query(Nota).filter(Nota.id_detalle_programa_alumno == d.id_detalle_programa_alumno).all()
        }

    escala = pve.escala_calificacion
    nota_minima = _nota_minima_aprobacion(escala)

    modulos = []
    for dpm in dmps:
        nota = nota_map.get(dpm.id_detalle_programa_modulo)
        modulos.append({
            "nombre": _nombre_modulo(dpm),
            "sigla": dpm.modulo.sigla if dpm.modulo else "",
            "nota": nota,
            "aprobada": nota is not None and nota >= nota_minima,
            "clasificacion": _clasificar_con_escala(nota, escala) if nota is not None else None,
        })

    notas = [m["nota"] for m in modulos if m["nota"] is not None]
    return {
        "programa": programa.nombre_programa if programa else "",
        "version": pv.version if pv else 0,
        "edicion": pve.edicion,
        "semestre": pve.semestre,
        "anio": pve.anio,
        "modalidad": d.modalidad_academica.nombre_modalidad if d.modalidad_academica else None,
        "carrera": d.carrera.nombre if d.carrera else None,
        "estado_alumno": d.estado,
        "alumno": {
            "nombre": d.alumno.nombre,
            "apellido": d.alumno.apellido,
            "ci": d.alumno.ci,
        },
        "modulos": modulos,
        "promedio": redondear_nota(sum(notas) / len(notas)) if notas else None,
    }