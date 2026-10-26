from sqlalchemy.orm import Session

from models.detalle_programa_modulo import DetalleProgramaModulo
from models.programa_version_edicion import ProgramaVersionEdicion
from routers.pagos.matriz import _estado_financiero, _PrefetchFinanciero


def saldo_pendiente_dpas(db: Session, id_edicion: int, dpas: list) -> dict:
    """Saldo pendiente (monto esperado - pagado confirmado) por DPA.

    Con un saldo > 0 el alumno NO tiene pagos completos, aunque no tenga
    ninguna orden emitida (corrige el bug de "sin órdenes = pago completo").
    """
    if not dpas:
        return {}

    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    precio = float(edicion.precio or 0) if edicion else 0.0
    matricula = float(edicion.matricula or 0) if edicion else 0.0

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == id_edicion
    ).order_by(DetalleProgramaModulo.orden).all()

    prefetch = _PrefetchFinanciero(db, [d.id_detalle_programa_alumno for d in dpas])
    saldos: dict = {}
    for d in dpas:
        est = _estado_financiero(db, d, dpm_list, precio, matricula, prefetch=prefetch)
        total_esperado = est["matricula_esperado"] + est["total_esperado_cuotas"]
        saldo = round(total_esperado - est["total_pagado"], 2)
        saldos[d.id_detalle_programa_alumno] = saldo
    return saldos


def estado_pagos_por_dpa(db: Session, id_edicion: int, dpas: list) -> dict:
    """Estado de pago por módulo y saldo/beca por DPA para el tablero de notas.

    Devuelve, por cada DPA: `pagos_modulos` (id_detalle_programa_modulo -> bool,
    indica si la cuota de ese módulo está cancelada), `saldo_pendiente`
    (monto esperado - pagado confirmado) y la beca (`beca_activa`/`beca_motivo`).
    Un módulo se considera pagado cuando lo confirmado cubre su cuota esperada
    (tolerancia de 5 Bs para redondeos de descuento).
    """
    if not dpas:
        return {}

    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    precio = float(edicion.precio or 0) if edicion else 0.0
    matricula = float(edicion.matricula or 0) if edicion else 0.0

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == id_edicion
    ).order_by(DetalleProgramaModulo.orden).all()

    prefetch = _PrefetchFinanciero(db, [d.id_detalle_programa_alumno for d in dpas])
    resultado: dict = {}
    for d in dpas:
        est = _estado_financiero(db, d, dpm_list, precio, matricula, prefetch=prefetch)
        total_esperado = est["matricula_esperado"] + est["total_esperado_cuotas"]
        saldo = round(total_esperado - est["total_pagado"], 2)
        pagos_modulos = {
            dpm.id_detalle_programa_modulo: (
                est["pagado_por_dpm"].get(dpm.id_detalle_programa_modulo, 0.0)
                >= est["expecteds"].get(dpm.id_detalle_programa_modulo, 0.0) - 0.005
            )
            for dpm in dpm_list
        }
        resultado[d.id_detalle_programa_alumno] = {
            "saldo_pendiente": saldo,
            "beca_activa": est["beca_activa"],
            "beca_motivo": est["beca_motivo"],
            "pagos_modulos": pagos_modulos,
        }
    return resultado
