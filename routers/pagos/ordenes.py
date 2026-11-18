from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user, require_permiso
from models.control_documentacion import ControlDocumentacion
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.orden_pago import OrdenPago
from models.pago import Pago
from models.requisito import Requisito
from models.tipo_descuento_requisito import TipoDescuentoRequisito
from models.programa_version_edicion import ProgramaVersionEdicion
from models.transaccion_pago import TransaccionPago
from routers.pagos.matriz import _plan_exacto, _serializar_orden, _contextos_ordenes_batch, _round_entero, _estado_financiero
from routers.pagos.transacciones import _serializar_transaccion
from routers._utils import es_alumno_actual, guardar_documento_base64
from schemas.auth import UserResponse
from schemas.orden_pago import OrdenPagoBaja, OrdenPagoEmitir, OrdenPagoPagar, OrdenPagoResponse, OrdenPagoTutoria
from schemas.transaccion_pago import TransaccionPagoResponse

router = APIRouter(
    prefix="/ordenes-pago",
    tags=["Pagos · Órdenes"],
    dependencies=[Depends(get_current_user)]
)


def _generar_numero(db: Session) -> str:
    year = datetime.now().year
    count = db.query(OrdenPago).filter(OrdenPago.numero.like(f"ORD-{year}-%")).count()
    return f"ORD-{year}-{count + 1:04d}"


def _items_desde_plan(plan: list) -> list:
    return [
        {
            "tipo": "matricula" if dpm is None else "cuota",
            "id_detalle_programa_modulo": dpm.id_detalle_programa_modulo if dpm else None,
            "concepto": "Matrícula" if dpm is None else (
                f"Cuota {dpm.orden} del Módulo {dpm.modulo.nombre_modulo}"
                if dpm.modulo else f"Cuota {dpm.orden}"
            ),
            "monto": round(m, 2),
        }
        for dpm, m in plan
    ]


def _docs_beca_pendientes(db: Session, detalle: DetalleProgramaAlumno) -> list[dict]:
    """Controles de documentación de la beca (descuento) aún no aceptados.

    Si el alumno tiene un tipo de descuento asignado, quedan bloqueados los
    pagos hasta que TODOS los documentos exigidos por ese descuento estén en
    estado `aceptado`. Solo devuelve pendientes si descontar requiere docs.

    No retroactivo: un requisito vinculado al tipo de descuento DESPUÉS de la
    fecha de inscripción del alumno no le aplica (decisión de negocio:
    requisitos nuevos solo rigen para quienes se inscriban de ahí en más).
    """
    if not detalle.id_tipo_descuento:
        return []

    query = db.query(TipoDescuentoRequisito.id_requisito).filter(
        TipoDescuentoRequisito.id_tipo_descuento == detalle.id_tipo_descuento
    )
    if detalle.fecha_inscripcion:
        query = query.filter(func.date(TipoDescuentoRequisito.created_at) <= detalle.fecha_inscripcion)
    id_requisitos = [r[0] for r in query.all()]
    if not id_requisitos:
        return []

    controles = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == detalle.id_detalle_programa_alumno,
        ControlDocumentacion.id_requisito.in_(id_requisitos),
        ControlDocumentacion.origen == "beca",
    ).all()

    pendientes = [c for c in controles if c.estado != "aceptado"]
    faltantes = set(id_requisitos) - {c.id_requisito for c in controles}

    if not pendientes and not faltantes:
        return []

    nombres = {
        r.id_requisito: r.nombre
        for r in db.query(Requisito).filter(Requisito.id_requisito.in_(id_requisitos)).all()
    }

    resultado = [
        {
            "id_requisito": c.id_requisito,
            "nombre": nombres.get(c.id_requisito, f"Requisito {c.id_requisito}"),
            "estado": c.estado,
        }
        for c in pendientes
    ]
    for fr in sorted(faltantes):
        resultado.append({
            "id_requisito": fr,
            "nombre": nombres.get(fr, f"Requisito {fr}"),
            "estado": "pendiente",
        })
    return resultado


def _bloqueo_confirmacion(detalle: DetalleProgramaAlumno) -> str | None:
    """None si se puede cobrar. Si no, el mensaje de bloqueo.

    Reemplaza el chequeo viejo (solo miraba documentos de beca) por uno que
    exige la confirmación explícita del Director en ambos ámbitos (SCRUM-8)."""
    if not detalle.inscripcion_confirmada:
        return "No se puede emitir la orden: la inscripción todavía no fue confirmada por el Director."
    if detalle.id_tipo_descuento and not detalle.beca_confirmada:
        return "No se puede emitir la orden: la beca todavía no fue confirmada por el Director."
    return None


@router.post("/preview", status_code=200)
def preview_orden(data: OrdenPagoEmitir, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("pagos.registrar"))):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == data.id_detalle_programa_alumno
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).order_by(DetalleProgramaModulo.orden).all()

    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).first()
    precio = float(edicion.precio or 0) if edicion else 0.0
    matricula = float(edicion.matricula or 0) if edicion else 0.0

    plan, monto_total = _plan_exacto(
        db, detalle, dpm_list, precio, matricula, data.cubre_matricula, data.cantidad_modulos
    )

    return {"items": _items_desde_plan(plan), "monto_total": monto_total}


@router.post("/", status_code=201, response_model=OrdenPagoResponse)
def emitir_orden(data: OrdenPagoEmitir, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == data.id_detalle_programa_alumno
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    es_propia = es_alumno_actual(current_user, detalle.id_alumno, db)
    if not es_propia and not any(p.codigo == "pagos.registrar" for p in current_user.permisos):
        raise HTTPException(status_code=403, detail="No tenés permiso para emitir órdenes de pago")

    bloqueo = _bloqueo_confirmacion(detalle)
    if bloqueo:
        raise HTTPException(status_code=400, detail=bloqueo)

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).order_by(DetalleProgramaModulo.orden).all()

    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).first()
    precio = float(edicion.precio or 0) if edicion else 0.0
    matricula = float(edicion.matricula or 0) if edicion else 0.0

    plan, monto_total = _plan_exacto(
        db, detalle, dpm_list, precio, matricula, data.cubre_matricula, data.cantidad_modulos
    )

    activa = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno == detalle.id_detalle_programa_alumno,
        OrdenPago.estado == "emitida",
    ).first()
    if activa:
        raise HTTPException(
            status_code=400,
            detail=f"El alumno ya tiene una orden emitida sin cobrar ({activa.numero})",
        )

    orden = OrdenPago(
        numero=_generar_numero(db),
        id_detalle_programa_alumno=detalle.id_detalle_programa_alumno,
        fecha_emision=data.fecha_emision or date.today(),
        monto_total=monto_total,
        items=_items_desde_plan(plan),
        estado="emitida",
        creado_por_id_usuario=current_user.id_usuario,
    )
    db.add(orden)
    db.flush()
    db.commit()
    db.refresh(orden)
    return _serializar_orden(db, orden)


@router.post("/tutoria", status_code=201, response_model=OrdenPagoResponse)
def emitir_orden_tutoria(
    data: OrdenPagoTutoria,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.registrar")),
):
    """Activación manual de un cargo de tutoría (SCRUM-11): precio completo
    del módulo, sin descuento — es la sanción por impago, no debe heredar la
    beca que justamente se perdió. No pasa por _plan_exacto (esa función es
    de cuotas/matrícula pendientes, no de un cargo aparte) ni necesita
    congelamiento tipo HistorialPrecioCuota: se calcula una sola vez acá y
    el monto queda fijo en Pago.monto desde ese momento."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == data.id_detalle_programa_alumno
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    dpm = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == data.id_detalle_programa_modulo
    ).first()
    if not dpm or dpm.id_programa_version_edicion != detalle.id_programa_version_edicion:
        raise HTTPException(status_code=400, detail="El módulo no pertenece a la edición del alumno")

    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).first()
    n_modulos = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).count()
    if not edicion or n_modulos == 0:
        raise HTTPException(status_code=400, detail="La edición no tiene módulos o precio configurado")

    if not detalle.id_tipo_descuento_perdido:
        # Tutoría es específicamente "pagar sin el descuento que se perdió"
        # (SCRUM-11) — sin una beca efectivamente perdida no tiene sentido:
        # un alumno sin beca ya paga precio pleno en su cuota normal, y un
        # alumno con beca ACTIVA simplemente todavía no venció su plazo
        # (caso normal de todos los días, no corresponde sancionarlo).
        raise HTTPException(
            status_code=400,
            detail="Este alumno no tiene una beca perdida por impago — no corresponde cobrar tutoría.",
        )

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).order_by(DetalleProgramaModulo.orden).all()
    est = _estado_financiero(db, detalle, dpm_list, float(edicion.precio or 0), float(edicion.matricula or 0))
    pagado = est["pagado_por_dpm"].get(dpm.id_detalle_programa_modulo, 0.0)
    esperado = est["expecteds"].get(dpm.id_detalle_programa_modulo, 0.0)
    if pagado >= esperado - 0.005:
        raise HTTPException(
            status_code=400,
            detail="Este módulo ya tiene la cuota pagada — no corresponde cobrar tutoría.",
        )

    activa = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno == detalle.id_detalle_programa_alumno,
        OrdenPago.estado == "emitida",
    ).first()
    if activa:
        raise HTTPException(
            status_code=400,
            detail=f"El alumno ya tiene una orden emitida sin cobrar ({activa.numero})",
        )

    monto = _round_entero(float(edicion.precio or 0) / n_modulos)
    nombre_modulo = dpm.modulo.nombre_modulo if dpm.modulo else f"Módulo {dpm.orden}"
    item = {
        "tipo": "tutoria",
        "id_detalle_programa_modulo": dpm.id_detalle_programa_modulo,
        "concepto": f"Tutoría Módulo {dpm.orden} ({nombre_modulo}) — {data.motivo.strip()}",
        "monto": float(monto),
    }

    orden = OrdenPago(
        numero=_generar_numero(db),
        id_detalle_programa_alumno=detalle.id_detalle_programa_alumno,
        fecha_emision=data.fecha_emision or date.today(),
        monto_total=float(monto),
        items=[item],
        estado="emitida",
        creado_por_id_usuario=current_user.id_usuario,
    )
    db.add(orden)
    db.flush()
    db.commit()
    db.refresh(orden)
    return _serializar_orden(db, orden)


@router.get("/por-edicion/{id_edicion}")
def ordenes_por_edicion(
    id_edicion: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    if not edicion:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    dpa_ids = [
        d.id_detalle_programa_alumno
        for d in db.query(DetalleProgramaAlumno.id_detalle_programa_alumno).filter(
            DetalleProgramaAlumno.id_programa_version_edicion == id_edicion
        ).all()
    ]
    if not dpa_ids:
        return []

    ordenes = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno.in_(dpa_ids)
    ).order_by(OrdenPago.created_at.desc()).all()

    contextos = _contextos_ordenes_batch(db, ordenes)
    return [_serializar_orden(db, o, contexto_pre=contextos[o.id_orden_pago]) for o in ordenes]


@router.get("/dpa/{id_dpa}", response_model=list[OrdenPagoResponse])
def ordenes_por_dpa(
    id_dpa: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    ordenes = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno == id_dpa
    ).order_by(OrdenPago.created_at.desc()).all()
    contextos = _contextos_ordenes_batch(db, ordenes)
    return [_serializar_orden(db, o, contexto_pre=contextos[o.id_orden_pago]) for o in ordenes]


@router.get("/mis-ordenes/{id_dpa}", response_model=list[OrdenPagoResponse])
def mis_ordenes_por_dpa(
    id_dpa: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user)
):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_dpa
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if not es_alumno_actual(current_user, detalle.id_alumno, db):
        raise HTTPException(status_code=403, detail="No tenés acceso a esta inscripción")
    ordenes = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno == id_dpa
    ).order_by(OrdenPago.created_at.desc()).all()
    contextos = _contextos_ordenes_batch(db, ordenes)
    return [_serializar_orden(db, o, contexto_pre=contextos[o.id_orden_pago]) for o in ordenes]


@router.get("/puede-emitir/{id_dpa}")
def puede_emitir(
    id_dpa: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user)
):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_dpa
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if not es_alumno_actual(current_user, detalle.id_alumno, db):
        raise HTTPException(status_code=403, detail="No tenés acceso a esta inscripción")
    pendientes = _docs_beca_pendientes(db, detalle)
    bloqueo = _bloqueo_confirmacion(detalle)
    return {
        "puede_emitir": bloqueo is None and len(pendientes) == 0,
        "motivo_bloqueo": bloqueo,
        "documentos_beca_pendientes": pendientes,
    }


@router.get("/{id}", response_model=OrdenPagoResponse)
def obtener_orden(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    orden = db.query(OrdenPago).filter(OrdenPago.id_orden_pago == id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden de pago no encontrada")
    return _serializar_orden(db, orden)


@router.patch("/{id}/anular", response_model=OrdenPagoResponse)
def anular_orden(
    id: int,
    data: OrdenPagoBaja,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.anular"))
):
    orden = db.query(OrdenPago).filter(OrdenPago.id_orden_pago == id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden de pago no encontrada")
    if orden.estado == "pagada":
        raise HTTPException(status_code=400, detail="La orden ya fue cobrada; anulá la transacción, no la orden")
    if orden.estado == "anulada":
        raise HTTPException(status_code=400, detail="La orden ya está anulada")

    motivo = (data.motivo_anulacion or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="El motivo de la anulación es obligatorio")

    orden.estado = "anulada"
    orden.motivo_anulacion = motivo
    orden.anulado_por_id_usuario = current_user.id_usuario
    orden.anulado_fecha = datetime.utcnow()

    db.flush()
    db.commit()
    db.refresh(orden)
    return _serializar_orden(db, orden)


@router.post("/{id}/pagar", status_code=201, response_model=TransaccionPagoResponse)
def pagar_orden(
    id: int,
    data: OrdenPagoPagar,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.registrar"))
):
    orden = db.query(OrdenPago).filter(OrdenPago.id_orden_pago == id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden de pago no encontrada")
    if orden.estado == "pagada":
        raise HTTPException(status_code=400, detail="La orden ya fue cobrada")
    if orden.estado == "anulada":
        raise HTTPException(status_code=400, detail="La orden está anulada")

    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == orden.id_detalle_programa_alumno
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if es_alumno_actual(current_user, detalle.id_alumno, db):
        raise HTTPException(status_code=403, detail="No podés registrar pagos para tu propia inscripción")

    codigo_boleta = (data.codigo_boleta or "").strip()
    if not codigo_boleta:
        raise HTTPException(status_code=400, detail="El código de boleta es obligatorio")

    # El código de boleta es la PK de la boleta real en el sistema de la UAGRM —
    # no puede repetirse entre dos transacciones VIGENTES. Una transacción
    # anulada sí libera el número (se corrigió un error de digitación, no un
    # cobro real duplicado).
    ya_existe = db.query(TransaccionPago).filter(
        TransaccionPago.codigo_boleta == codigo_boleta,
        TransaccionPago.estado == "confirmado",
    ).first()
    if ya_existe:
        raise HTTPException(
            status_code=400,
            detail=f"El código de boleta '{codigo_boleta}' ya está registrado en otra transacción.",
        )

    comprobante = None
    if data.comprobante:
        comprobante = guardar_documento_base64(data.comprobante, media_subdir="pagos")

    transaccion = TransaccionPago(
        id_detalle_programa_alumno=orden.id_detalle_programa_alumno,
        id_orden_pago=orden.id_orden_pago,
        monto_total=float(orden.monto_total),
        fecha_pago=data.fecha_pago,
        comprobante=comprobante,
        codigo_boleta=codigo_boleta,
        estado="confirmado",
        creado_por_id_usuario=current_user.id_usuario,
        cobrado_por_id_usuario=current_user.id_usuario,
    )
    db.add(transaccion)

    try:
        db.flush()

        for item in orden.items:
            db.add(Pago(
                id_transaccion=transaccion.id_transaccion,
                id_detalle_programa_modulo=item.get("id_detalle_programa_modulo"),
                monto=round(float(item["monto"]), 2),
                concepto=item["concepto"],
                tipo_concepto=item.get("tipo") or "cuota",
            ))

        orden.estado = "pagada"
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"El código de boleta '{codigo_boleta}' ya está registrado en otra transacción.",
        )

    db.refresh(transaccion)
    return _serializar_transaccion(transaccion, db)
