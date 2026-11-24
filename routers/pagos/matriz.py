import math

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from database import get_db
from dependencies import get_current_user, require_permiso
from models.administrativo import Administrativo
from models.alumno import Alumno
from models.persona import Persona
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.historial_inscripcion import HistorialInscripcion
from models.historial_precio_cuota import HistorialPrecioCuota
from models.redistribucion_deuda import RedistribucionDeuda, RedistribucionDeudaAjuste
from models.modulo import Modulo
from models.orden_pago import OrdenPago
from models.pago import Pago
from models.programa import Programa
from models.programa_version import ProgramaVersion
from models.programa_version_edicion import ProgramaVersionEdicion
from models.transaccion_pago import TransaccionPago
from models.usuario import Usuario
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/pagos",
    tags=["Pagos"],
    dependencies=[Depends(get_current_user)]
)

def _descuento_porcentaje(detalle) -> float:
    return max(0.0, min(100.0, float(detalle.descuento_aplicado or 0)))


def _contexto(db: Session, detalle: DetalleProgramaAlumno) -> dict:
    alumno = db.query(Alumno).filter(Alumno.id_alumno == detalle.id_alumno).first()
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).first()
    programa = None
    tipo_programa = None
    if edicion and edicion.programa_version and edicion.programa_version.programa:
        programa = edicion.programa_version.programa.nombre_programa
        tipo_programa = edicion.programa_version.programa.tipo_programa.nombre
    return {
        "alumno": {
            "id_alumno": detalle.id_alumno,
            "nombre": alumno.nombre if alumno else "N/A",
            "apellido": alumno.apellido if alumno else "N/A",
            "ci": alumno.ci if alumno else None,
            "numero_registro": alumno.numero_registro if alumno else None,
        },
        "edicion": {
            "programa": programa,
            "tipo_programa": tipo_programa,
            "edicion": edicion.edicion if edicion else None,
            "anio": edicion.anio if edicion else None,
            "semestre": edicion.semestre if edicion else None,
        },
    }


def _serializar_orden(db: Session, orden: OrdenPago, *, contexto_pre: dict | None = None) -> dict:
    """Sin `contexto_pre` (default), hace sus propias consultas — el
    comportamiento de siempre, para cuando se serializa una sola orden. Con
    `contexto_pre` (ver _contextos_ordenes_batch), usa datos ya cargados por
    lote para varias órdenes a la vez — mismo resultado, sin repetir
    consultas por orden."""
    if contexto_pre is not None:
        contexto = contexto_pre["contexto"]
        anulado_por = contexto_pre["anulado_por"]
        creado_por = contexto_pre["creado_por"]
    else:
        detalle = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == orden.id_detalle_programa_alumno
        ).first()
        contexto = _contexto(db, detalle) if detalle else {"alumno": None, "edicion": None}
        anulado_por = _nombre_usuario(db, orden.anulado_por_id_usuario)
        creado_por = _nombre_usuario(db, orden.creado_por_id_usuario)
    return {
        "id_orden_pago": orden.id_orden_pago,
        "numero": orden.numero,
        "id_detalle_programa_alumno": orden.id_detalle_programa_alumno,
        "fecha_emision": str(orden.fecha_emision),
        "monto_total": float(orden.monto_total),
        "items": orden.items,
        "estado": orden.estado,
        "motivo_anulacion": orden.motivo_anulacion,
        "anulado_por_id_usuario": orden.anulado_por_id_usuario,
        "anulado_por": anulado_por,
        "anulado_fecha": orden.anulado_fecha.isoformat() if orden.anulado_fecha else None,
        "creado_por_id_usuario": orden.creado_por_id_usuario,
        "creado_por": creado_por,
        "created_at": orden.created_at.isoformat() if orden.created_at else None,
        "updated_at": orden.updated_at.isoformat() if orden.updated_at else None,
        "id_transaccion": orden.transaccion.id_transaccion if orden.transaccion else None,
        **contexto,
    }


def _origenes_transitivos(db: Session, id_destino: int) -> list[int]:
    """DPAs de ediciones anteriores del alumno (migración/incorporación), transitivo."""
    cola = [id_destino]
    vistos = set()
    orden: list[int] = []
    while cola:
        d = cola.pop(0)
        if d in vistos:
            continue
        vistos.add(d)
        filas = db.query(HistorialInscripcion.id_detalle_origen).filter(
            HistorialInscripcion.id_detalle_destino == d
        ).all()
        for (o,) in filas:
            if o not in vistos:
                orden.append(o)
                cola.append(o)
    return orden


def _round_entero(x: float) -> int:
    """Redondeo al entero más cercano (0.5 hacia arriba), para montos en Bs."""
    return int(math.floor(float(x) + 0.5))


def _expecteds_cuotas(precio: float, factor: float, dpm_list: list) -> tuple[dict, float]:
    total_cuotas = max(0.0, float(precio or 0)) * factor
    n = len(dpm_list)
    expecteds: dict[int, float] = {}
    if n == 0:
        return expecteds, 0.0
    cuota = _round_entero(total_cuotas / n)
    for dpm in dpm_list:
        expecteds[dpm.id_detalle_programa_modulo] = cuota
    return expecteds, float(cuota * n)


def congelar_precios_modulo_finalizado(db: Session, dpm: DetalleProgramaModulo):
    """Al finalizar un módulo (SCRUM-9): congela para cada alumno inscrito el
    monto esperado de esa cuota con el descuento vigente EN ESE MOMENTO. Una
    vez congelada, _estado_financiero ya no la recalcula — si la beca del
    alumno cambia después (pierde/anula/reactiva), lo ya cursado no se
    repriced retroactivamente. Llamar ANTES de aplicar cualquier pérdida de
    beca que dispare esta misma finalización (reprobación), para que el
    módulo recién finalizado congele con el descuento que tenía hasta
    cursarlo, no con el que le queda después de perderlo."""
    from schemas.enums import ESTADOS_CON_CALIFICACION

    edicion = dpm.programa_version_edicion
    if not edicion:
        return
    precio = float(edicion.precio or 0)
    n_modulos = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == dpm.id_programa_version_edicion
    ).count()
    if n_modulos == 0:
        return

    alumnos = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == dpm.id_programa_version_edicion,
        DetalleProgramaAlumno.estado.in_(ESTADOS_CON_CALIFICACION),
    ).all()
    dpa_ids_existentes = {
        fila.id_detalle_programa_alumno
        for fila in db.query(HistorialPrecioCuota.id_detalle_programa_alumno).filter(
            HistorialPrecioCuota.id_detalle_programa_alumno.in_([a.id_detalle_programa_alumno for a in alumnos]),
            HistorialPrecioCuota.id_detalle_programa_modulo == dpm.id_detalle_programa_modulo,
        )
    }
    for detalle in alumnos:
        if detalle.id_detalle_programa_alumno in dpa_ids_existentes:
            continue
        desc = _descuento_porcentaje(detalle) if detalle.id_tipo_descuento else 0.0
        factor = 1 - desc / 100.0
        monto = _round_entero(precio * factor / n_modulos)
        db.add(HistorialPrecioCuota(
            id_detalle_programa_alumno=detalle.id_detalle_programa_alumno,
            id_detalle_programa_modulo=dpm.id_detalle_programa_modulo,
            precio_base=precio,
            descuento_aplicado=desc,
            monto_esperado=float(monto),
        ))


def _cargar_movimientos(db: Session, dpa_ids: list[int]) -> list[tuple[Pago, TransaccionPago]]:
    """Pares (fila de pago, transacción) para los DPAs dados."""
    if not dpa_ids:
        return []
    filas = (
        db.query(Pago, TransaccionPago)
        .join(TransaccionPago, TransaccionPago.id_transaccion == Pago.id_transaccion)
        .filter(TransaccionPago.id_detalle_programa_alumno.in_(dpa_ids))
        .all()
    )
    return [(p, t) for p, t in filas]


def _origenes_transitivos_batch(db: Session, dpa_ids: list[int]) -> dict[int, list[int]]:
    """Versión por lote de _origenes_transitivos(): mismo resultado, mismo
    orden de descubrimiento por alumno (BFS), pero resuelve cada nivel del
    BFS con UNA consulta compartida entre todos los alumnos en vez de una
    consulta por alumno por nivel."""
    resultado: dict[int, list[int]] = {d: [] for d in dpa_ids}
    vistos: dict[int, set[int]] = {d: {d} for d in dpa_ids}
    frontera: dict[int, list[int]] = {d: [d] for d in dpa_ids}

    while True:
        activos = {d: lst for d, lst in frontera.items() if lst}
        if not activos:
            break
        todos_destinos = {x for lst in activos.values() for x in lst}
        filas = db.query(
            HistorialInscripcion.id_detalle_destino, HistorialInscripcion.id_detalle_origen
        ).filter(HistorialInscripcion.id_detalle_destino.in_(todos_destinos)).all()
        edges: dict[int, list[int]] = {}
        for dest, orig in filas:
            edges.setdefault(dest, []).append(orig)

        nueva_frontera: dict[int, list[int]] = {}
        for d, nivel_actual in activos.items():
            siguientes = []
            for actual in nivel_actual:
                for o in edges.get(actual, []):
                    if o not in vistos[d]:
                        vistos[d].add(o)
                        resultado[d].append(o)
                        siguientes.append(o)
            if siguientes:
                nueva_frontera[d] = siguientes
        frontera = nueva_frontera

    return resultado


def _movimientos_batch(db: Session, dpa_ids: list[int]) -> dict[int, list[tuple[Pago, TransaccionPago]]]:
    """Versión por lote de _cargar_movimientos(): una sola consulta para
    todos los DPAs dados (propios + orígenes de todos los alumnos de la
    edición), agrupada por DPA."""
    if not dpa_ids:
        return {}
    resultado: dict[int, list[tuple[Pago, TransaccionPago]]] = {}
    filas = (
        db.query(Pago, TransaccionPago)
        .join(TransaccionPago, TransaccionPago.id_transaccion == Pago.id_transaccion)
        .filter(TransaccionPago.id_detalle_programa_alumno.in_(dpa_ids))
        .all()
    )
    for p, t in filas:
        resultado.setdefault(t.id_detalle_programa_alumno, []).append((p, t))
    return resultado


def _congelados_batch(db: Session, dpa_ids: list[int]) -> dict[int, dict[int, float]]:
    """Versión por lote de los precios congelados (ver
    congelar_precios_modulo_finalizado): una sola consulta para todos los
    DPAs dados, agrupada por DPA y luego por módulo."""
    if not dpa_ids:
        return {}
    resultado: dict[int, dict[int, float]] = {}
    filas = db.query(HistorialPrecioCuota).filter(
        HistorialPrecioCuota.id_detalle_programa_alumno.in_(dpa_ids)
    ).all()
    for f in filas:
        resultado.setdefault(f.id_detalle_programa_alumno, {})[f.id_detalle_programa_modulo] = float(f.monto_esperado)
    return resultado


def _ajustes_redistribucion_batch(db: Session, dpa_ids: list[int]) -> dict[int, dict[int, float]]:
    """Versión por lote de los ajustes de redistribución de deuda (SCRUM-10):
    una sola consulta para todos los DPAs dados, agrupada por DPA y luego por
    módulo. Solo cuenta eventos con estado='activa' — anular un evento apaga
    su efecto acá sin tocar las filas ya escritas. Un alumno puede tener más
    de un ajuste acumulado de eventos distintos, por eso se suma en vez de
    pisarse (a diferencia de _congelados_batch, que reemplaza)."""
    if not dpa_ids:
        return {}
    resultado: dict[int, dict[int, float]] = {}
    filas = (
        db.query(RedistribucionDeudaAjuste)
        .join(RedistribucionDeuda, RedistribucionDeuda.id_redistribucion == RedistribucionDeudaAjuste.id_redistribucion)
        .filter(
            RedistribucionDeudaAjuste.id_detalle_programa_alumno.in_(dpa_ids),
            RedistribucionDeuda.estado == "activa",
        )
        .all()
    )
    for f in filas:
        por_modulo = resultado.setdefault(f.id_detalle_programa_alumno, {})
        por_modulo[f.id_detalle_programa_modulo] = por_modulo.get(f.id_detalle_programa_modulo, 0.0) + float(f.monto_adicional)
    return resultado


class _PrefetchFinanciero:
    """Datos de migraciones/pagos de TODOS los alumnos de una edición,
    cargados por lote (ver _origenes_transitivos_batch/_movimientos_batch) —
    se le pasa a _estado_financiero() para que no repita una consulta por
    alumno. Mismo resultado que sin prefetch, solo cambia de dónde sale el
    dato."""

    def __init__(self, db: Session, dpa_ids: list[int]):
        self.origenes = _origenes_transitivos_batch(db, dpa_ids)
        todos_origenes = {o for lst in self.origenes.values() for o in lst}
        self.movimientos = _movimientos_batch(db, list(set(dpa_ids) | todos_origenes))
        self.congelados = _congelados_batch(db, dpa_ids)
        self.ajustes_redistribucion = _ajustes_redistribucion_batch(db, dpa_ids)

        if todos_origenes:
            origin_dpas = db.query(DetalleProgramaAlumno).filter(
                DetalleProgramaAlumno.id_detalle_programa_alumno.in_(todos_origenes)
            ).all()
            self.dpas_por_id = {d.id_detalle_programa_alumno: d for d in origin_dpas}
            origin_edicion_ids = {d.id_programa_version_edicion for d in origin_dpas}
            ediciones = db.query(ProgramaVersionEdicion).filter(
                ProgramaVersionEdicion.id_programa_version_edicion.in_(origin_edicion_ids)
            ).all() if origin_edicion_ids else []
            self.ediciones_por_id = {e.id_programa_version_edicion: e for e in ediciones}
            origin_dpm_ids = {
                p.id_detalle_programa_modulo
                for o in todos_origenes
                for p, _ in self.movimientos.get(o, [])
                if p.id_detalle_programa_modulo
            }
            dpms = db.query(DetalleProgramaModulo).filter(
                DetalleProgramaModulo.id_detalle_programa_modulo.in_(origin_dpm_ids)
            ).all() if origin_dpm_ids else []
            self.dpms_por_id = {d.id_detalle_programa_modulo: d for d in dpms}
        else:
            self.dpas_por_id = {}
            self.ediciones_por_id = {}
            self.dpms_por_id = {}


def _estado_financiero(
    db: Session, detalle, dpm_list: list, precio: float, matricula: float = 0.0,
    *, prefetch: "_PrefetchFinanciero | None" = None,
) -> dict:
    """Expecteds + pagado por cuota/matrícula para un alumno (incluye pagos de ediciones origen).

    Sin `prefetch` (default), hace sus propias consultas por alumno — el
    comportamiento de siempre, usado por la matriz de una sola edición. Con
    `prefetch` (ver _PrefetchFinanciero), usa datos ya cargados por lote
    para toda la edición — mismo resultado, usado por resumen_ediciones()
    para no pagar una consulta por alumno al recorrer todas las ediciones."""
    dpm_dest_por_id_modulo = {d.id_modulo: d for d in dpm_list}
    dpm_dest_por_orden = {d.orden: d for d in dpm_list}

    beca_activa = bool(detalle.id_tipo_descuento)
    beca_motivo = "Beca perdida o anulada — reactivable por Adm Económico" if detalle.id_tipo_descuento_perdido else None
    beca_tipo = detalle.tipo_descuento.nombre if detalle.tipo_descuento else None

    desc = _descuento_porcentaje(detalle)
    factor = (1 - desc / 100.0) if beca_activa else 1.0
    expecteds, total_esperado_cuotas = _expecteds_cuotas(precio, factor, dpm_list)

    if prefetch is not None:
        congelados = prefetch.congelados.get(detalle.id_detalle_programa_alumno, {})
    else:
        congelados = _congelados_batch(db, [detalle.id_detalle_programa_alumno]).get(detalle.id_detalle_programa_alumno, {})
    if congelados:
        for id_dpm, monto in congelados.items():
            if id_dpm in expecteds:
                expecteds[id_dpm] = monto
        total_esperado_cuotas = sum(expecteds.values())

    if prefetch is not None:
        ajustes_redistribucion = prefetch.ajustes_redistribucion.get(detalle.id_detalle_programa_alumno, {})
    else:
        ajustes_redistribucion = _ajustes_redistribucion_batch(db, [detalle.id_detalle_programa_alumno]).get(detalle.id_detalle_programa_alumno, {})
    if ajustes_redistribucion:
        # Suma (no reemplaza, a diferencia de congelados arriba): un recargo
        # de redistribución (SCRUM-10) se agrega ENCIMA del esperado normal
        # (congelado o en vivo) de ese módulo puntual.
        for id_dpm, monto in ajustes_redistribucion.items():
            if id_dpm in expecteds:
                expecteds[id_dpm] += monto
        total_esperado_cuotas = sum(expecteds.values())

    if prefetch is not None:
        origen_ids = prefetch.origenes.get(detalle.id_detalle_programa_alumno, [])
    else:
        origen_ids = _origenes_transitivos(db, detalle.id_detalle_programa_alumno)
    origin_dpm_por_id: dict[int, DetalleProgramaModulo] = {}
    origin_edicion_por_dpa: dict[int, dict] = {}
    if origen_ids:
        if prefetch is not None:
            origin_dpas = [prefetch.dpas_por_id[o] for o in origen_ids if o in prefetch.dpas_por_id]
            edicion_por_id = prefetch.ediciones_por_id
        else:
            origin_dpas = db.query(DetalleProgramaAlumno).filter(
                DetalleProgramaAlumno.id_detalle_programa_alumno.in_(origen_ids)
            ).all()
            origin_edicion_ids = {d.id_programa_version_edicion for d in origin_dpas}
            origin_ediciones = db.query(ProgramaVersionEdicion).filter(
                ProgramaVersionEdicion.id_programa_version_edicion.in_(origin_edicion_ids)
            ).all() if origin_edicion_ids else []
            edicion_por_id = {e.id_programa_version_edicion: e for e in origin_ediciones}
        for d in origin_dpas:
            e = edicion_por_id.get(d.id_programa_version_edicion)
            origin_edicion_por_dpa[d.id_detalle_programa_alumno] = (
                {"edicion": e.edicion, "anio": e.anio, "semestre": e.semestre} if e else None
            )
        if prefetch is not None:
            origin_dpm_ids = {
                p.id_detalle_programa_modulo
                for o in origen_ids
                for p, _ in prefetch.movimientos.get(o, [])
                if p.id_detalle_programa_modulo
            }
            origin_dpm_por_id = {
                dpm_id: prefetch.dpms_por_id[dpm_id]
                for dpm_id in origin_dpm_ids
                if dpm_id in prefetch.dpms_por_id
            }
        else:
            origin_dpm_ids = {p.id_detalle_programa_modulo for p, _ in _cargar_movimientos(db, origen_ids) if p.id_detalle_programa_modulo}
            origin_dpms = db.query(DetalleProgramaModulo).filter(
                DetalleProgramaModulo.id_detalle_programa_modulo.in_(origin_dpm_ids)
            ).all() if origin_dpm_ids else []
            origin_dpm_por_id = {d.id_detalle_programa_modulo: d for d in origin_dpms}

    pagado_por_dpm: dict[int, float] = {d.id_detalle_programa_modulo: 0.0 for d in dpm_list}
    cuota_pagos: dict[int, list] = {d.id_detalle_programa_modulo: [] for d in dpm_list}
    matricula_pagos: list = []
    otros_pagos: list = []
    total_pagado = 0.0

    def _entry(p: Pago, t: TransaccionPago, es_origen: bool) -> dict:
        return {
            "id_pago": p.id_pago,
            "id_transaccion": t.id_transaccion,
            "monto": float(p.monto),
            "fecha_pago": str(t.fecha_pago),
            "concepto": p.concepto,
            "estado": t.estado,
            "comprobante": t.comprobante,
            "origen": (origin_edicion_por_dpa.get(t.id_detalle_programa_alumno) if es_origen else None),
        }

    def _target_de(p: Pago, es_origen: bool):
        if p.id_detalle_programa_modulo is None:
            return "matricula"
        if p.tipo_concepto != "cuota":
            # Un cargo de tutoría (SCRUM-11) o cualquier otro concepto que no
            # sea la cuota normal del módulo cae en el bucket "otros" ya
            # existente — nunca debe contarse como pago de la cuota, o
            # tapa/ensucia el cálculo de deuda/avance del módulo.
            return "otros"
        if not es_origen:
            return p.id_detalle_programa_modulo
        odpm = origin_dpm_por_id.get(p.id_detalle_programa_modulo)
        if odpm:
            dest = dpm_dest_por_id_modulo.get(odpm.id_modulo)
            if dest:
                return dest.id_detalle_programa_modulo
            dest2 = dpm_dest_por_orden.get(odpm.orden)
            if dest2:
                return dest2.id_detalle_programa_modulo
        return "otros"

    def _aplicar(p: Pago, t: TransaccionPago, es_origen: bool):
        nonlocal total_pagado
        target = _target_de(p, es_origen)
        entry = _entry(p, t, es_origen)
        if target == "matricula":
            matricula_pagos.append(entry)
        elif target not in cuota_pagos:
            otros_pagos.append(entry)
        else:
            cuota_pagos[target].append(entry)
        if t.estado != "confirmado":
            return
        total_pagado += float(p.monto)
        if target != "matricula" and target in pagado_por_dpm:
            pagado_por_dpm[target] += float(p.monto)

    if prefetch is not None:
        movimientos = prefetch.movimientos.get(detalle.id_detalle_programa_alumno, [])
        movimientos_origen = [m for o in origen_ids for m in prefetch.movimientos.get(o, [])]
    else:
        movimientos = _cargar_movimientos(db, [detalle.id_detalle_programa_alumno])
        movimientos_origen = _cargar_movimientos(db, origen_ids)
    for p, t in movimientos:
        _aplicar(p, t, False)
    for p, t in movimientos_origen:
        _aplicar(p, t, True)

    matricula_pagado = sum(
        float(p.monto)
        for p, t in movimientos + movimientos_origen
        if t.estado == "confirmado" and p.id_detalle_programa_modulo is None
    )
    otros_pagado = sum(e["monto"] for e in otros_pagos if e["estado"] == "confirmado")

    return {
        "expecteds": expecteds,
        "total_esperado_cuotas": total_esperado_cuotas,
        "matricula_esperado": float(matricula or 0),
        "matricula_pagado": matricula_pagado,
        "matricula_pagos": matricula_pagos,
        "pagado_por_dpm": pagado_por_dpm,
        "cuota_pagos": cuota_pagos,
        "otros_pagado": otros_pagado,
        "otros_pagos": otros_pagos,
        "beca_activa": beca_activa,
        "beca_motivo": beca_motivo,
        "beca_tipo": beca_tipo,
        "tiene_beca_perdida": bool(detalle.id_tipo_descuento_perdido),
        "total_pagado": round(total_pagado, 2),
    }


def _plan_exacto(db: Session, detalle, dpm_list: list, precio: float, matricula: float, cubre_matricula: bool, cantidad_modulos: int):
    """Plan exacto de una orden/pago: matrícula completa (si pendiente y pedida) +
    N cuotas íntegras y contiguas desde la primera pendiente. Sin montos libres
    ni cuotas parciales (descuento/beca del estado financiero)."""
    est = _estado_financiero(db, detalle, dpm_list, precio, matricula)

    resto_mat = max(0.0, est["matricula_esperado"] - est["matricula_pagado"])

    cuotas_pendientes: list[tuple] = []
    for dpm in dpm_list:
        resto = max(
            0.0,
            est["expecteds"].get(dpm.id_detalle_programa_modulo, 0.0)
            - est["pagado_por_dpm"].get(dpm.id_detalle_programa_modulo, 0.0),
        )
        if resto <= 0:
            continue
        cuotas_pendientes.append((dpm, resto))

    if resto_mat > 0 and not cubre_matricula and cantidad_modulos > 0:
        raise HTTPException(
            status_code=400,
            detail="La matrícula pendiente debe incluirse en la orden",
        )

    if cantidad_modulos > len(cuotas_pendientes):
        raise HTTPException(
            status_code=400,
            detail=f"Solo hay {len(cuotas_pendientes)} cuota(s) pendiente(s) por cobrar",
        )

    for dpm, resto in cuotas_pendientes[:cantidad_modulos]:
        esperado = est["expecteds"].get(dpm.id_detalle_programa_modulo, 0.0)
        if abs(resto - esperado) > 0.005:
            raise HTTPException(
                status_code=400,
                detail=f"La cuota {dpm.orden} tiene un pago parcial previo; debe completarse en su totalidad",
            )

    asignaciones: list[tuple] = []
    if cubre_matricula and resto_mat > 0:
        asignaciones.append((None, resto_mat))
    for dpm, resto in cuotas_pendientes[:cantidad_modulos]:
        asignaciones.append((dpm, resto))

    if not asignaciones:
        raise HTTPException(status_code=400, detail="La orden no cubre ningún concepto")

    monto_total = round(sum(m for _, m in asignaciones), 2)
    return asignaciones, monto_total


def _serializar_pago(p: Pago) -> dict:
    return {
        "id_pago": p.id_pago,
        "id_transaccion": p.id_transaccion,
        "id_detalle_programa_modulo": p.id_detalle_programa_modulo,
        "monto": float(p.monto),
        "concepto": p.concepto,
        "tipo_concepto": p.tipo_concepto,
    }


def _serializar_fila(
    db: Session,
    detalle: DetalleProgramaAlumno,
    dpm_list: list,
    modulos: list[dict],
    precio: float,
    matricula: float,
    ordenes_emitidas: dict[int, dict],
    *,
    alumnos_por_id: dict[int, "Alumno"] | None = None,
    prefetch: "_PrefetchFinanciero | None" = None,
) -> dict:
    """Fila de la matriz de pagos para un DPA (reusado por por-edicion y buscar).

    Sin `alumnos_por_id`/`prefetch` (default), consulta por su cuenta — el
    comportamiento de siempre. Con ambos cargados por lote (ver
    _PrefetchFinanciero, y el batch de Alumno hecho por el caller), no repite
    consultas por cada fila de la matriz."""
    if alumnos_por_id is not None:
        alumno = alumnos_por_id.get(detalle.id_alumno)
    else:
        alumno = db.query(Alumno).filter(Alumno.id_alumno == detalle.id_alumno).first()
    est = _estado_financiero(db, detalle, dpm_list, precio, matricula, prefetch=prefetch)

    total_esperado = round(est["matricula_esperado"] + est["total_esperado_cuotas"], 2)
    pct_total = round(min(100.0, est["total_pagado"] / total_esperado * 100), 1) if total_esperado else 0.0

    cuotas = []
    for dpm in dpm_list:
        esperado = est["expecteds"].get(dpm.id_detalle_programa_modulo, 0.0)
        pagado = round(est["pagado_por_dpm"].get(dpm.id_detalle_programa_modulo, 0.0), 2)
        cuotas.append({
            "id_detalle_programa_modulo": dpm.id_detalle_programa_modulo,
            "id_modulo": dpm.id_modulo,
            "orden": dpm.orden,
            "nombre": next((m["nombre"] for m in modulos if m["id_detalle_programa_modulo"] == dpm.id_detalle_programa_modulo), ""),
            "sigla": next((m["sigla"] for m in modulos if m["id_detalle_programa_modulo"] == dpm.id_detalle_programa_modulo), ""),
            "esperado": esperado,
            "pagado": pagado,
            "pct": round(min(100.0, pagado / esperado * 100), 1) if esperado else 0.0,
            "pagos": est["cuota_pagos"].get(dpm.id_detalle_programa_modulo, []),
        })

    return {
        "id_detalle_programa_alumno": detalle.id_detalle_programa_alumno,
        "orden_activa": ordenes_emitidas.get(detalle.id_detalle_programa_alumno),
        "alumno": {
            "id_alumno": alumno.id_alumno if alumno else None,
            "nombre": alumno.nombre if alumno else "N/A",
            "apellido": alumno.apellido if alumno else "N/A",
            "ci": alumno.ci if alumno else None,
            "numero_registro": alumno.numero_registro if alumno else None,
        } if alumno else None,
        "estado": detalle.estado,
        "descuento_aplicado": _descuento_porcentaje(detalle),
        "beca_activa": est["beca_activa"],
        "beca_motivo": est["beca_motivo"],
        "beca_tipo": est["beca_tipo"],
        "tiene_beca_perdida": est["tiene_beca_perdida"],
        "matricula": {
            "esperado": est["matricula_esperado"],
            "pagado": round(est["matricula_pagado"], 2),
            "pct": round(min(100.0, est["matricula_pagado"] / est["matricula_esperado"] * 100), 1) if est["matricula_esperado"] else 0.0,
            "pagos": est["matricula_pagos"],
        },
        "cuotas": cuotas,
        "otros": {
            "pagado": round(est["otros_pagado"], 2),
            "pagos": est["otros_pagos"],
        },
        "total_esperado": total_esperado,
        "total_pagado": est["total_pagado"],
        "pct_total": pct_total,
    }


def _nombre_usuario(db: Session, id_usuario: int | None) -> str | None:
    if not id_usuario:
        return None
    adm = db.query(Administrativo).join(Persona, Administrativo.id_persona == Persona.id_persona).filter(
        Persona.id_usuario == id_usuario
    ).first()
    if adm:
        return f"{adm.nombre} {adm.apellido}".strip()
    usr = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    return usr.email if usr else None


def _modulos_batch(db: Session, dpm_list: list) -> list[dict]:
    """Nombre/sigla de módulo para varios DPM de una sola consulta — antes era
    una consulta a Modulo por cada fila de dpm_list."""
    if not dpm_list:
        return []
    mod_ids = {d.id_modulo for d in dpm_list}
    mod_por_id = {m.id_modulo: m for m in db.query(Modulo).filter(Modulo.id_modulo.in_(mod_ids)).all()}
    return [
        {
            "id_detalle_programa_modulo": d.id_detalle_programa_modulo,
            "id_modulo": d.id_modulo,
            "nombre": mod_por_id[d.id_modulo].nombre_modulo if d.id_modulo in mod_por_id else f"Módulo #{d.id_modulo}",
            "sigla": mod_por_id[d.id_modulo].sigla if d.id_modulo in mod_por_id else "",
            "orden": d.orden,
        }
        for d in dpm_list
    ]


def _nombres_usuarios_batch(db: Session, ids_usuario: set[int]) -> dict[int, str]:
    """Versión por lote de _nombre_usuario(): dos consultas para todos los
    ids en vez de hasta dos consultas por id."""
    ids_usuario = {i for i in ids_usuario if i}
    if not ids_usuario:
        return {}
    resultado: dict[int, str] = {}
    admins = (
        db.query(Administrativo, Persona)
        .join(Persona, Administrativo.id_persona == Persona.id_persona)
        .filter(Persona.id_usuario.in_(ids_usuario))
        .all()
    )
    for adm, persona in admins:
        resultado[persona.id_usuario] = f"{adm.nombre} {adm.apellido}".strip()
    faltan = ids_usuario - resultado.keys()
    if faltan:
        for u in db.query(Usuario).filter(Usuario.id_usuario.in_(faltan)).all():
            resultado[u.id_usuario] = u.email
    return resultado


def _contextos_ordenes_batch(db: Session, ordenes: list) -> dict[int, dict]:
    """Contexto (alumno + edición) y nombres de creado_por/anulado_por para
    varias órdenes de pago de una sola tanda de consultas — versión por lote
    de _contexto()/_nombre_usuario(), antes repetidas por cada orden (hasta
    ~5 consultas c/u: DetalleProgramaAlumno, Alumno, ProgramaVersionEdicion,
    y dos _nombre_usuario). Usado por _serializar_orden(contexto_pre=...)."""
    dpa_ids = {o.id_detalle_programa_alumno for o in ordenes}
    detalles = (
        db.query(DetalleProgramaAlumno)
        .filter(DetalleProgramaAlumno.id_detalle_programa_alumno.in_(dpa_ids))
        .all()
    ) if dpa_ids else []
    detalle_por_id = {d.id_detalle_programa_alumno: d for d in detalles}

    alumno_ids = {d.id_alumno for d in detalles}
    alumno_por_id = {
        a.id_alumno: a for a in db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    } if alumno_ids else {}

    edicion_ids = {d.id_programa_version_edicion for d in detalles}
    ediciones = (
        db.query(ProgramaVersionEdicion)
        .options(
            joinedload(ProgramaVersionEdicion.programa_version)
            .joinedload(ProgramaVersion.programa)
            .joinedload(Programa.tipo_programa)
        )
        .filter(ProgramaVersionEdicion.id_programa_version_edicion.in_(edicion_ids))
        .all()
    ) if edicion_ids else []
    edicion_por_id = {e.id_programa_version_edicion: e for e in ediciones}

    usuario_ids = {o.anulado_por_id_usuario for o in ordenes if o.anulado_por_id_usuario}
    usuario_ids |= {o.creado_por_id_usuario for o in ordenes if o.creado_por_id_usuario}
    nombres = _nombres_usuarios_batch(db, usuario_ids)

    resultado: dict[int, dict] = {}
    for o in ordenes:
        detalle = detalle_por_id.get(o.id_detalle_programa_alumno)
        alumno = alumno_por_id.get(detalle.id_alumno) if detalle else None
        edicion = edicion_por_id.get(detalle.id_programa_version_edicion) if detalle else None
        programa = None
        tipo_programa = None
        if edicion and edicion.programa_version and edicion.programa_version.programa:
            programa = edicion.programa_version.programa.nombre_programa
            tipo_programa = edicion.programa_version.programa.tipo_programa.nombre
        resultado[o.id_orden_pago] = {
            "contexto": {
                "alumno": {
                    "id_alumno": detalle.id_alumno if detalle else None,
                    "nombre": alumno.nombre if alumno else "N/A",
                    "apellido": alumno.apellido if alumno else "N/A",
                    "ci": alumno.ci if alumno else None,
                    "numero_registro": alumno.numero_registro if alumno else None,
                },
                "edicion": {
                    "programa": programa,
                    "tipo_programa": tipo_programa,
                    "edicion": edicion.edicion if edicion else None,
                    "anio": edicion.anio if edicion else None,
                    "semestre": edicion.semestre if edicion else None,
                },
            } if detalle else {"alumno": None, "edicion": None},
            "anulado_por": nombres.get(o.anulado_por_id_usuario) if o.anulado_por_id_usuario else None,
            "creado_por": nombres.get(o.creado_por_id_usuario) if o.creado_por_id_usuario else None,
        }
    return resultado


@router.get("/resumen-ediciones")
def resumen_ediciones(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    """Total recaudado y deuda pendiente por edición, para las tarjetas de
    /pagos — reusa _estado_financiero() (la misma cuenta que usa la matriz
    de /pagos/:id) en vez de aproximar con una suma liviana, para no mostrar
    un monto que después no coincida con el detalle real de la edición."""
    ediciones = db.query(ProgramaVersionEdicion).all()
    resultado = []
    for edicion in ediciones:
        precio = float(edicion.precio or 0)
        matricula = float(edicion.matricula or 0)
        dpm_list = db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_programa_version_edicion == edicion.id_programa_version_edicion
        ).all()
        detalles = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_programa_version_edicion == edicion.id_programa_version_edicion,
            DetalleProgramaAlumno.estado != "retirado",
        ).all()

        prefetch = _PrefetchFinanciero(db, [d.id_detalle_programa_alumno for d in detalles])

        total_recaudado = 0.0
        total_esperado_acum = 0.0
        for detalle in detalles:
            est = _estado_financiero(db, detalle, dpm_list, precio, matricula, prefetch=prefetch)
            total_esperado_acum += est["matricula_esperado"] + est["total_esperado_cuotas"]
            total_recaudado += est["total_pagado"]

        resultado.append({
            "id_programa_version_edicion": edicion.id_programa_version_edicion,
            "total_recaudado": round(total_recaudado, 2),
            "deuda_pendiente": max(0.0, round(total_esperado_acum - total_recaudado, 2)),
        })
    return resultado


@router.get("/por-edicion/{id_edicion}")
def pagos_por_edicion(
    id_edicion: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    if not edicion:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    precio = float(edicion.precio or 0)
    matricula = float(edicion.matricula or 0)

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == id_edicion
    ).order_by(DetalleProgramaModulo.orden).all()

    modulos = _modulos_batch(db, dpm_list)

    detalles = (
        db.query(DetalleProgramaAlumno)
        .options(joinedload(DetalleProgramaAlumno.tipo_descuento))
        .filter(DetalleProgramaAlumno.id_programa_version_edicion == id_edicion)
        .order_by(DetalleProgramaAlumno.id_detalle_programa_alumno)
        .all()
    )

    dpa_ids = [d.id_detalle_programa_alumno for d in detalles]
    ordenes_emitidas: dict[int, dict] = {}
    if dpa_ids:
        activas = db.query(OrdenPago).filter(
            OrdenPago.id_detalle_programa_alumno.in_(dpa_ids),
            OrdenPago.estado == "emitida",
        ).all()
        contextos = _contextos_ordenes_batch(db, activas)
        for o in activas:
            ordenes_emitidas[o.id_detalle_programa_alumno] = _serializar_orden(
                db, o, contexto_pre=contextos[o.id_orden_pago]
            )

    alumno_ids = {d.id_alumno for d in detalles}
    alumnos_por_id = {
        a.id_alumno: a for a in db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    } if alumno_ids else {}
    prefetch = _PrefetchFinanciero(db, dpa_ids)

    resultado = [
        _serializar_fila(
            db, detalle, dpm_list, modulos, precio, matricula, ordenes_emitidas,
            alumnos_por_id=alumnos_por_id, prefetch=prefetch,
        )
        for detalle in detalles
    ]

    return {
        "id_programa_version_edicion": id_edicion,
        "precio": precio,
        "matricula": matricula,
        "modulos": modulos,
        "alumnos": resultado,
    }


@router.get("/buscar")
def buscar_alumnos(
    q: str = Query("", max_length=100),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    """Búsqueda global por apellido/nombre/CI sobre ediciones activas. Cada hit
    trae la fila completa de la matriz + el contexto de su edición para abrir
    el dialog de orden directamente."""
    if not q or len(q.strip()) < 2:
        return {"items": []}

    termino = q.strip()
    like = f"%{termino}%"
    detalles = (
        db.query(DetalleProgramaAlumno)
        .join(Alumno, DetalleProgramaAlumno.id_alumno == Alumno.id_alumno)
        .join(Persona, Alumno.id_persona == Persona.id_persona)
        .join(ProgramaVersionEdicion, DetalleProgramaAlumno.id_programa_version_edicion == ProgramaVersionEdicion.id_programa_version_edicion)
        .filter(ProgramaVersionEdicion.estado != "finalizado")
        .filter(DetalleProgramaAlumno.estado != "retirado")
        .filter(
            Persona.nombre.ilike(like)
            | Persona.apellido.ilike(like)
            | Persona.ci.ilike(like)
            | Persona.celular.ilike(like)
            | Alumno.numero_registro.ilike(like)
        )
        .order_by(Persona.apellido, Persona.nombre)
        .limit(limit)
        .all()
    )

    if not detalles:
        return {"items": []}

    pve_ids = {d.id_programa_version_edicion for d in detalles}
    ediciones = (
        db.query(ProgramaVersionEdicion)
        .options(
            joinedload(ProgramaVersionEdicion.programa_version)
            .joinedload(ProgramaVersion.programa)
            .joinedload(Programa.tipo_programa)
        )
        .filter(ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids))
        .all()
    )

    dpm_todos = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion.in_(pve_ids)
    ).order_by(DetalleProgramaModulo.orden).all()
    dpm_por_edicion: dict[int, list] = {}
    for d in dpm_todos:
        dpm_por_edicion.setdefault(d.id_programa_version_edicion, []).append(d)

    contextos: dict[int, dict] = {}
    modulos_por_edicion: dict[int, tuple[list, list]] = {}
    for e in ediciones:
        pv = e.programa_version
        programa = pv.programa if pv else None
        contextos[e.id_programa_version_edicion] = {
            "id_programa_version_edicion": e.id_programa_version_edicion,
            "programa": programa.nombre_programa if programa else "Programa",
            "tipo_programa": programa.tipo_programa.nombre if programa and programa.tipo_programa else "",
            "edicion": e.edicion,
            "anio": e.anio,
            "semestre": e.semestre,
            "modalidad": e.modalidad,
            "precio": float(e.precio or 0),
            "matricula": float(e.matricula or 0),
        }
        dpm_list = dpm_por_edicion.get(e.id_programa_version_edicion, [])
        modulos_por_edicion[e.id_programa_version_edicion] = (dpm_list, _modulos_batch(db, dpm_list))

    dpa_ids = [d.id_detalle_programa_alumno for d in detalles]
    activas = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno.in_(dpa_ids),
        OrdenPago.estado == "emitida",
    ).all()
    contextos_ordenes = _contextos_ordenes_batch(db, activas)
    ordenes_emitidas = {
        o.id_detalle_programa_alumno: _serializar_orden(db, o, contexto_pre=contextos_ordenes[o.id_orden_pago])
        for o in activas
    }

    alumno_ids = {d.id_alumno for d in detalles}
    alumnos_por_id = {
        a.id_alumno: a for a in db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    } if alumno_ids else {}
    prefetch = _PrefetchFinanciero(db, dpa_ids)

    items = []
    for detalle in detalles:
        ctx = contextos[detalle.id_programa_version_edicion]
        dpm_list, modulos = modulos_por_edicion[detalle.id_programa_version_edicion]
        fila = _serializar_fila(
            db, detalle, dpm_list, modulos, ctx["precio"], ctx["matricula"], ordenes_emitidas,
            alumnos_por_id=alumnos_por_id, prefetch=prefetch,
        )
        items.append({
            **fila,
            "id_programa_version_edicion": ctx["id_programa_version_edicion"],
            "programa": ctx["programa"],
            "tipo_programa": ctx["tipo_programa"],
            "edicion": ctx["edicion"],
            "anio": ctx["anio"],
            "semestre": ctx["semestre"],
            "modalidad": ctx["modalidad"],
            "precio": ctx["precio"],
            "matricula_precio": ctx["matricula"],
            "modulos": modulos,
        })

    return {"items": items}


def clasificar_historial_deuda(db: Session, id_alumno: int) -> dict:
    """Recorre TODAS las inscripciones retiradas de un alumno, en cualquier
    programa/edición (SCRUM-18), y clasifica su historial para la alerta al
    re-inscribirse: 'deuda' si alguna quedó con saldo pendiente, 'abandono'
    si alguna se retiró sin deber nada, 'limpio' si no tiene ninguna
    retirada. 'deuda' domina sobre 'abandono' si el alumno tiene de las dos.
    Mismo cálculo de deuda que _retirados_pendientes (routers/pagos/redistribucion.py,
    SCRUM-10), pero sin acotar a una sola edición."""
    retiradas = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == id_alumno,
        DetalleProgramaAlumno.estado == "retirado",
    ).all()

    con_deuda: list[dict] = []
    sin_deuda: list[dict] = []
    for detalle in retiradas:
        edicion = detalle.programa_version_edicion
        if not edicion:
            continue
        dpm_list = db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
        ).all()
        est = _estado_financiero(db, detalle, dpm_list, float(edicion.precio or 0), float(edicion.matricula or 0))
        deuda = max(0.0, est["matricula_esperado"] - est["matricula_pagado"] + est["total_esperado_cuotas"] - sum(est["pagado_por_dpm"].values()))
        item = {
            "id_detalle_programa_alumno": detalle.id_detalle_programa_alumno,
            "deuda": round(deuda, 2),
            "fecha_inscripcion": str(detalle.fecha_inscripcion) if detalle.fecha_inscripcion else None,
            **_contexto(db, detalle)["edicion"],
        }
        (con_deuda if deuda > 0.005 else sin_deuda).append(item)

    nivel = "deuda" if con_deuda else ("abandono" if sin_deuda else "limpio")
    return {
        "nivel": nivel,
        "inscripciones_con_deuda": con_deuda,
        "inscripciones_abandono": sin_deuda,
    }


@router.get("/transcript/{id_alumno}")
def transcript_pagos(
    id_alumno: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user)
):
    es_el_alumno = current_user.profile_type == "alumno" and current_user.id_profile == id_alumno
    if not es_el_alumno:
        if not any(p.codigo == "pagos.ver" for p in current_user.permisos):
            raise HTTPException(status_code=403, detail="No tenés permiso para ver pagos")

    detalles = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == id_alumno
    ).order_by(DetalleProgramaAlumno.fecha_inscripcion).all()

    pve_ids = {d.id_programa_version_edicion for d in detalles}
    ediciones = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids)
    ).all() if pve_ids else []
    edicion_por_id = {e.id_programa_version_edicion: e for e in ediciones}

    inscripciones = []
    for detalle in detalles:
        edicion = edicion_por_id.get(detalle.id_programa_version_edicion)
        dpm_list = db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
        ).order_by(DetalleProgramaModulo.orden).all()
        modulos_nombre = {m["id_detalle_programa_modulo"]: m["nombre"] for m in _modulos_batch(db, dpm_list)}
        orden_por_id = {d.id_detalle_programa_modulo: d.orden for d in dpm_list}

        movimientos = _cargar_movimientos(db, [detalle.id_detalle_programa_alumno])
        nombres_usuario = _nombres_usuarios_batch(db, {
            id_usuario
            for _, t in movimientos
            for id_usuario in (t.anulado_por_id_usuario, t.creado_por_id_usuario, t.cobrado_por_id_usuario)
        })

        transacciones = []
        for p, t in movimientos:
            if t.id_transaccion not in {x["id_transaccion"] for x in transacciones}:
                transacciones.append({
                    "id_transaccion": t.id_transaccion,
                    "id_orden_pago": t.id_orden_pago,
                    "orden_numero": t.orden_pago.numero if t.orden_pago else None,
                    "fecha_pago": str(t.fecha_pago),
                    "monto_total": float(t.monto_total),
                    "comprobante": t.comprobante,
                    "codigo_boleta": t.codigo_boleta,
                    "estado": t.estado,
                    "motivo_anulacion": t.motivo_anulacion,
                    "anulado_fecha": t.anulado_fecha.isoformat() if t.anulado_fecha else None,
                    "anulado_por": nombres_usuario.get(t.anulado_por_id_usuario),
                    "creado_por": nombres_usuario.get(t.creado_por_id_usuario),
                    "cobrado_por": nombres_usuario.get(t.cobrado_por_id_usuario),
                    "asignaciones": [],
                })
        trans_by_id = {x["id_transaccion"]: x for x in transacciones}
        for p, t in movimientos:
            trans_by_id[t.id_transaccion]["asignaciones"].append({
                "id_pago": p.id_pago,
                "id_detalle_programa_modulo": p.id_detalle_programa_modulo,
                "concepto": p.concepto,
                "orden": orden_por_id.get(p.id_detalle_programa_modulo) or 0,
                "modulo_nombre": modulos_nombre.get(p.id_detalle_programa_modulo),
                "monto": float(p.monto),
            })

        total_pagado = sum(x["monto_total"] for x in transacciones if x["estado"] == "confirmado")

        precio = float(edicion.precio or 0) if edicion else 0.0
        matricula_monto = float(edicion.matricula or 0) if edicion else 0.0
        est = _estado_financiero(db, detalle, dpm_list, precio, matricula_monto)
        esperado_mat = est["matricula_esperado"]
        pagado_mat = est["matricula_pagado"]
        esperado_cuotas = float(sum(est["expecteds"].values()))
        pagado_cuotas = float(sum(v for v in est["pagado_por_dpm"].values()))
        total_esperado = esperado_mat + esperado_cuotas
        pct = round(min(100.0, (est["total_pagado"] / total_esperado) * 100), 1) if total_esperado > 0 else 0
        financiero = {
            "matricula": {
                "esperado": round(esperado_mat, 2),
                "pagado": round(pagado_mat, 2),
                "saldo": round(esperado_mat - pagado_mat, 2),
            },
            "cuotas": {
                "esperado": round(esperado_cuotas, 2),
                "pagado": round(pagado_cuotas, 2),
                "saldo": round(esperado_cuotas - pagado_cuotas, 2),
            },
            "otros_pagado": round(est["otros_pagado"], 2),
            "total_esperado": round(total_esperado, 2),
            "total_pagado": est["total_pagado"],
            "saldo": round(total_esperado - est["total_pagado"], 2),
            "pct": pct,
            "beca_activa": est["beca_activa"],
            "beca_motivo": est["beca_motivo"],
            "beca_tipo": est["beca_tipo"],
            "tiene_beca_perdida": est["tiene_beca_perdida"],
            "descuento_aplicado": _descuento_porcentaje(detalle),
        }

        inscripciones.append({
            "id_detalle_programa_alumno": detalle.id_detalle_programa_alumno,
            "id_programa_version_edicion": detalle.id_programa_version_edicion,
            "programa_nombre": edicion.programa_version.programa.nombre_programa if edicion and edicion.programa_version else None,
            "edicion_numero": edicion.edicion if edicion else None,
            "edicion_anio": edicion.anio if edicion else None,
            "edicion_semestre": edicion.semestre if edicion else None,
            "estado": detalle.estado,
            "es_incorporacion": detalle.es_incorporacion,
            "total_pagado": total_pagado,
            "transacciones": transacciones,
            "financiero": financiero,
        })

    return {"id_alumno": id_alumno, "inscripciones": inscripciones}

