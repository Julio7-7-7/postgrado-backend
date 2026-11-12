from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user, require_permiso
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.programa_version_edicion import ProgramaVersionEdicion
from models.orden_pago import OrdenPago
from models.alumno import Alumno
from models.redistribucion_deuda import RedistribucionDeuda, RedistribucionDeudaOrigen, RedistribucionDeudaAjuste
from routers._utils import guardar_documento_base64, nombres_usuarios_batch
from routers.pagos.matriz import _estado_financiero, _round_entero
from schemas.auth import UserResponse
from schemas.redistribucion_deuda import (
    PendientesResponse, AlumnoRetiradoPendiente, ModuloEdicionOpcion,
    RedistribucionCalcularRequest, RedistribucionCrearRequest,
    RedistribucionPreviewResponse, AjusteAlumnoPreview,
    RedistribucionDeudaAnular, RedistribucionDeudaResponse,
)

router = APIRouter(
    prefix="/redistribucion-deuda",
    tags=["Pagos · Redistribución de deuda"],
    dependencies=[Depends(get_current_user)],
)


def _dpm_list(db: Session, id_edicion: int) -> list[DetalleProgramaModulo]:
    return db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == id_edicion
    ).order_by(DetalleProgramaModulo.orden).all()


def _ids_retirados_cubiertos(db: Session, id_edicion: int) -> set[int]:
    dpa_ids_edicion = {
        d.id_detalle_programa_alumno for d in db.query(DetalleProgramaAlumno.id_detalle_programa_alumno).filter(
            DetalleProgramaAlumno.id_programa_version_edicion == id_edicion
        ).all()
    }
    if not dpa_ids_edicion:
        return set()
    cubiertos = (
        db.query(RedistribucionDeudaOrigen.id_detalle_programa_alumno)
        .join(RedistribucionDeuda, RedistribucionDeuda.id_redistribucion == RedistribucionDeudaOrigen.id_redistribucion)
        .filter(
            RedistribucionDeudaOrigen.id_detalle_programa_alumno.in_(dpa_ids_edicion),
            RedistribucionDeuda.estado == "activa",
        )
        .all()
    )
    return {c[0] for c in cubiertos}


def _retirados_pendientes(db: Session, edicion: ProgramaVersionEdicion, dpm_list: list[DetalleProgramaModulo]) -> list[AlumnoRetiradoPendiente]:
    retirados = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == edicion.id_programa_version_edicion,
        DetalleProgramaAlumno.estado == "retirado",
    ).all()
    cubiertos = _ids_retirados_cubiertos(db, edicion.id_programa_version_edicion)
    precio = float(edicion.precio or 0)
    matricula = float(edicion.matricula or 0)
    pendientes = []
    for detalle in retirados:
        if detalle.id_detalle_programa_alumno in cubiertos:
            continue
        est = _estado_financiero(db, detalle, dpm_list, precio, matricula)
        deuda = max(0.0, est["matricula_esperado"] - est["matricula_pagado"] + est["total_esperado_cuotas"] - sum(est["pagado_por_dpm"].values()))
        if deuda <= 0.005:
            continue
        alumno = db.query(Alumno).filter(Alumno.id_alumno == detalle.id_alumno).first()
        pendientes.append(AlumnoRetiradoPendiente(
            id_detalle_programa_alumno=detalle.id_detalle_programa_alumno,
            id_alumno=detalle.id_alumno,
            nombre=alumno.nombre if alumno else "",
            apellido=alumno.apellido if alumno else "",
            ci=alumno.ci if alumno else None,
            deuda_total=round(deuda, 2),
        ))
    return pendientes


@router.get("/pendientes/{id_edicion}", response_model=PendientesResponse)
def pendientes(
    id_edicion: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver")),
):
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    if not edicion:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    dpm_list = _dpm_list(db, id_edicion)
    retirados = _retirados_pendientes(db, edicion, dpm_list)
    modulos = [
        ModuloEdicionOpcion(
            id_detalle_programa_modulo=d.id_detalle_programa_modulo,
            orden=d.orden,
            nombre=d.modulo.nombre_modulo if d.modulo else f"Módulo {d.orden}",
        )
        for d in dpm_list
    ]
    return PendientesResponse(retirados_pendientes=retirados, modulos=modulos)


def _calcular(db: Session, data: RedistribucionCalcularRequest) -> tuple[ProgramaVersionEdicion, list, float, list[AjusteAlumnoPreview], list[AlumnoRetiradoPendiente]]:
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
    ).first()
    if not edicion:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    corte = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == data.id_detalle_programa_modulo_corte,
        DetalleProgramaModulo.id_programa_version_edicion == data.id_programa_version_edicion,
    ).first()
    if not corte:
        raise HTTPException(status_code=400, detail="El módulo de corte no pertenece a esta edición")

    dpm_list = _dpm_list(db, data.id_programa_version_edicion)
    dpm_desde_corte = [d for d in dpm_list if d.orden >= corte.orden]
    if not dpm_desde_corte:
        raise HTTPException(status_code=400, detail="No hay módulos desde el corte elegido")

    precio = float(edicion.precio or 0)
    matricula = float(edicion.matricula or 0)

    retirados_pendientes = _retirados_pendientes(db, edicion, dpm_list)
    if not retirados_pendientes:
        raise HTTPException(status_code=400, detail="No hay deuda de alumnos retirados pendiente de redistribuir")

    monto_total = 0.0
    for r in retirados_pendientes:
        detalle_retirado = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == r.id_detalle_programa_alumno
        ).first()
        est = _estado_financiero(db, detalle_retirado, dpm_list, precio, matricula)
        deuda_desde_corte = sum(
            max(0.0, est["expecteds"].get(d.id_detalle_programa_modulo, 0.0) - est["pagado_por_dpm"].get(d.id_detalle_programa_modulo, 0.0))
            for d in dpm_desde_corte
        )
        r.deuda_total = round(deuda_desde_corte, 2)
        monto_total += deuda_desde_corte

    if monto_total <= 0.005:
        raise HTTPException(status_code=400, detail="La deuda desde el módulo elegido es cero — no hay nada que redistribuir")

    activos = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
        DetalleProgramaAlumno.estado != "retirado",
    ).all()
    if data.participantes == "sin_beca":
        activos = [a for a in activos if not a.id_tipo_descuento]
    if not activos:
        raise HTTPException(status_code=400, detail="No hay alumnos activos elegibles para recibir la redistribución")

    pesos: dict[int, float] = {}
    if data.metodo == "proporcional":
        for a in activos:
            est_a = _estado_financiero(db, a, dpm_list, precio, matricula)
            peso = sum(est_a["expecteds"].get(d.id_detalle_programa_modulo, 0.0) for d in dpm_desde_corte)
            pesos[a.id_detalle_programa_alumno] = peso
        total_pesos = sum(pesos.values())
        if total_pesos <= 0.005:
            raise HTTPException(status_code=400, detail="No se pudo calcular el reparto proporcional (ningún activo tiene cuota esperada en esos módulos)")
    else:
        for a in activos:
            pesos[a.id_detalle_programa_alumno] = 1.0
        total_pesos = float(len(activos))

    n_modulos_desde_corte = len(dpm_desde_corte)
    ajustes_preview: list[AjusteAlumnoPreview] = []
    ajustes_por_dpa_dpm: list[tuple[int, int, float]] = []
    for a in activos:
        monto_alumno = _round_entero(monto_total * pesos[a.id_detalle_programa_alumno] / total_pesos)
        if monto_alumno <= 0:
            continue
        monto_por_modulo = _round_entero(monto_alumno / n_modulos_desde_corte)
        for d in dpm_desde_corte:
            ajustes_por_dpa_dpm.append((a.id_detalle_programa_alumno, d.id_detalle_programa_modulo, float(monto_por_modulo)))
        ajustes_preview.append(AjusteAlumnoPreview(
            id_detalle_programa_alumno=a.id_detalle_programa_alumno,
            nombre=a.alumno.nombre if a.alumno else "",
            apellido=a.alumno.apellido if a.alumno else "",
            monto_total_alumno=float(monto_por_modulo * n_modulos_desde_corte),
            monto_por_modulo=float(monto_por_modulo),
            modulos_afectados=n_modulos_desde_corte,
        ))

    return edicion, ajustes_por_dpa_dpm, monto_total, ajustes_preview, retirados_pendientes


@router.post("/preview", response_model=RedistribucionPreviewResponse)
def preview(
    data: RedistribucionCalcularRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("deuda.redistribuir")),
):
    _edicion, _ajustes, monto_total, ajustes_preview, retirados_pendientes = _calcular(db, data)
    return RedistribucionPreviewResponse(
        monto_total=round(monto_total, 2),
        retirados_cubiertos=retirados_pendientes,
        ajustes_por_alumno=ajustes_preview,
    )


@router.post("/", status_code=201, response_model=RedistribucionDeudaResponse)
def crear(
    data: RedistribucionCrearRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("deuda.redistribuir")),
):
    edicion, ajustes_por_dpa_dpm, monto_total, _ajustes_preview, retirados_pendientes = _calcular(db, data)

    ruta_respaldo = guardar_documento_base64(data.respaldo, media_subdir="redistribuciones")

    evento = RedistribucionDeuda(
        id_programa_version_edicion=data.id_programa_version_edicion,
        id_detalle_programa_modulo_corte=data.id_detalle_programa_modulo_corte,
        participantes=data.participantes,
        metodo=data.metodo,
        monto_total=round(monto_total, 2),
        motivo=data.motivo.strip(),
        ruta_respaldo=ruta_respaldo,
        estado="activa",
        creado_por_id_usuario=current_user.id_usuario,
    )
    db.add(evento)
    db.flush()

    for r in retirados_pendientes:
        db.add(RedistribucionDeudaOrigen(
            id_redistribucion=evento.id_redistribucion,
            id_detalle_programa_alumno=r.id_detalle_programa_alumno,
            monto_deuda_cubierta=r.deuda_total,
        ))

        # El retirado ya no debería tener una orden viva esperando cobro —
        # si la tiene, se anula junto con la redistribución (motivo de la
        # redistribución, no requiere un segundo paso del admin).
        orden_viva = db.query(OrdenPago).filter(
            OrdenPago.id_detalle_programa_alumno == r.id_detalle_programa_alumno,
            OrdenPago.estado == "emitida",
        ).first()
        if orden_viva:
            orden_viva.estado = "anulada"
            orden_viva.motivo_anulacion = f"Anulada por redistribución de deuda #{evento.id_redistribucion}"
            orden_viva.anulado_por_id_usuario = current_user.id_usuario
            orden_viva.anulado_fecha = datetime.utcnow()

    for id_dpa, id_dpm, monto in ajustes_por_dpa_dpm:
        db.add(RedistribucionDeudaAjuste(
            id_redistribucion=evento.id_redistribucion,
            id_detalle_programa_alumno=id_dpa,
            id_detalle_programa_modulo=id_dpm,
            monto_adicional=monto,
        ))

    db.commit()
    db.refresh(evento)
    return _serializar_evento(db, evento)


def _serializar_evento(db: Session, evento: RedistribucionDeuda) -> RedistribucionDeudaResponse:
    usuario_ids = {evento.creado_por_id_usuario, evento.anulado_por_id_usuario}
    nombres = nombres_usuarios_batch(db, usuario_ids)
    corte = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == evento.id_detalle_programa_modulo_corte
    ).first()
    return RedistribucionDeudaResponse(
        id_redistribucion=evento.id_redistribucion,
        id_programa_version_edicion=evento.id_programa_version_edicion,
        id_detalle_programa_modulo_corte=evento.id_detalle_programa_modulo_corte,
        modulo_corte_nombre=(corte.modulo.nombre_modulo if corte and corte.modulo else None),
        participantes=evento.participantes,
        metodo=evento.metodo,
        monto_total=float(evento.monto_total),
        motivo=evento.motivo,
        estado=evento.estado,
        motivo_anulacion=evento.motivo_anulacion,
        anulado_por=nombres.get(evento.anulado_por_id_usuario),
        anulado_fecha=evento.anulado_fecha,
        creado_por=nombres.get(evento.creado_por_id_usuario),
        created_at=evento.created_at,
    )


@router.get("/por-edicion/{id_edicion}", response_model=list[RedistribucionDeudaResponse])
def por_edicion(
    id_edicion: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver")),
):
    eventos = db.query(RedistribucionDeuda).filter(
        RedistribucionDeuda.id_programa_version_edicion == id_edicion
    ).order_by(RedistribucionDeuda.created_at.desc()).all()
    return [_serializar_evento(db, e) for e in eventos]


@router.patch("/{id}/anular", response_model=RedistribucionDeudaResponse)
def anular(
    id: int,
    data: RedistribucionDeudaAnular,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("deuda.redistribuir")),
):
    evento = db.query(RedistribucionDeuda).filter(RedistribucionDeuda.id_redistribucion == id).first()
    if not evento:
        raise HTTPException(status_code=404, detail="Redistribución no encontrada")
    if evento.estado == "anulada":
        raise HTTPException(status_code=400, detail="La redistribución ya está anulada")

    evento.estado = "anulada"
    evento.motivo_anulacion = data.motivo_anulacion.strip()
    evento.anulado_por_id_usuario = current_user.id_usuario
    evento.anulado_fecha = datetime.utcnow()

    db.commit()
    db.refresh(evento)
    return _serializar_evento(db, evento)
