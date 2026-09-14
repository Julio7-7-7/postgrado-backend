from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user, require_permiso
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.programa_version_edicion import ProgramaVersionEdicion
from models.orden_pago import OrdenPago
from models.transaccion_pago import TransaccionPago
from routers.pagos.matriz import _cargar_movimientos, _serializar_pago
from routers._utils import nombre_usuario
from schemas.auth import UserResponse
from schemas.transaccion_pago import TransaccionPagoBaja, TransaccionPagoResponse, TransaccionPagoHistoricoCreate

router = APIRouter(
    prefix="/pagos",
    tags=["Pagos · Transacciones"],
    dependencies=[Depends(get_current_user)]
)


def _serializar_transaccion(t: TransaccionPago, db: Session | None = None) -> dict:
    return {
        "id_transaccion": t.id_transaccion,
        "id_detalle_programa_alumno": t.id_detalle_programa_alumno,
        "id_orden_pago": t.id_orden_pago,
        "orden_numero": t.orden_pago.numero if t.orden_pago else None,
        "monto_total": float(t.monto_total),
        "fecha_pago": str(t.fecha_pago),
        "comprobante": t.comprobante,
        "codigo_boleta": t.codigo_boleta,
        "estado": t.estado,
        "motivo_anulacion": t.motivo_anulacion,
        "anulado_por_id_usuario": t.anulado_por_id_usuario,
        "anulado_fecha": t.anulado_fecha.isoformat() if t.anulado_fecha else None,
        "creado_por_id_usuario": t.creado_por_id_usuario,
        "creado_por": nombre_usuario(db, t.creado_por_id_usuario) if db else None,
        "cobrado_por_id_usuario": t.cobrado_por_id_usuario,
        "cobrado_por": nombre_usuario(db, t.cobrado_por_id_usuario) if db else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        "pagos": [_serializar_pago(p) for p in t.pagos],
    }


@router.get("/mis-pagos/{id_detalle}")
def mis_pagos(
    id_detalle: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user)
):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")

    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle,
        DetalleProgramaAlumno.id_alumno == current_user.id_profile,
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    movimientos = _cargar_movimientos(db, [id_detalle])
    total_pagado = sum(float(p.monto) for p, t in movimientos if t.estado == "confirmado")

    transacciones = {}
    for p, t in movimientos:
        transacciones[t.id_transaccion] = t
    lista = sorted(transacciones.values(), key=lambda t: t.fecha_pago, reverse=True)

    return {
        "transacciones": [_serializar_transaccion(t, db) for t in lista],
        "total_pagado": total_pagado,
    }


@router.post("/historico/{id_dpa}", response_model=TransaccionPagoResponse, status_code=201)
def pago_historico(
    id_dpa: int,
    data: TransaccionPagoHistoricoCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("carga_historica")),
):
    """Registra un pago histórico (backfill): transacción directa `confirmado`,
    sin orden de pago ni boleta, con fecha custom. Solo para inscripciones cargadas
    (carga_historica) en ediciones históricas."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_dpa
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).first()
    if not edicion or not edicion.es_historico or not detalle.carga_historica:
        raise HTTPException(
            status_code=400,
            detail="Los pagos históricos solo aplican a inscripciones de ediciones históricas",
        )

    tx = TransaccionPago(
        id_detalle_programa_alumno=id_dpa,
        id_orden_pago=None,
        monto_total=data.monto_total,
        fecha_pago=data.fecha_pago,
        estado="confirmado",
        creado_por_id_usuario=current_user.id_usuario,
        cobrado_por_id_usuario=current_user.id_usuario,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return _serializar_transaccion(tx, db)


@router.patch("/transacciones/{id}/anular", response_model=TransaccionPagoResponse)
def anular_transaccion(
    id: int,
    data: TransaccionPagoBaja,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.anular"))
):
    transaccion = db.query(TransaccionPago).filter(TransaccionPago.id_transaccion == id).first()
    if not transaccion:
        raise HTTPException(status_code=404, detail="Transacción de pago no encontrada")
    if transaccion.estado == "anulado":
        raise HTTPException(status_code=400, detail="La transacción ya está anulada")

    motivo = (data.motivo_anulacion or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="El motivo de la anulación es obligatorio")

    transaccion.estado = "anulado"
    transaccion.motivo_anulacion = motivo
    transaccion.anulado_por_id_usuario = current_user.id_usuario
    transaccion.anulado_fecha = datetime.utcnow()

    if transaccion.id_orden_pago:
        orden = db.query(OrdenPago).filter(
            OrdenPago.id_orden_pago == transaccion.id_orden_pago
        ).first()
        if orden and orden.estado == "pagada":
            orden.estado = "anulada"
            orden.motivo_anulacion = f"Anulación automática por anulación de transacción #{id}: {motivo}"
            orden.anulado_por_id_usuario = current_user.id_usuario
            orden.anulado_fecha = datetime.utcnow()

    db.flush()
    db.commit()
    db.refresh(transaccion)
    return _serializar_transaccion(transaccion, db)


@router.get("/{id}", response_model=TransaccionPagoResponse)
def obtener_transaccion(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver"))
):
    transaccion = db.query(TransaccionPago).filter(TransaccionPago.id_transaccion == id).first()
    if not transaccion:
        raise HTTPException(status_code=404, detail="Transacción de pago no encontrada")
    return _serializar_transaccion(transaccion, db)
