from datetime import date
from sqlalchemy.orm import Session

from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from routers.pagos.matriz import _expecteds_cuotas


def construir_contexto_merge(db: Session, id_detalle_programa_alumno: int) -> dict[str, str]:
    """Campos de fusión del compromiso de pago (SCRUM-12): cada clave es el
    token {{clave}} que el editor inserta literal. Reusa el cálculo de
    cuotas de _expecteds_cuotas (routers/pagos/matriz.py) — no se recalcula
    el monto de cuota aparte, es el mismo que ya muestra la matriz de pagos."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle_programa_alumno
    ).first()
    if not detalle:
        return {}

    persona = detalle.alumno.persona
    edicion = detalle.programa_version_edicion
    programa_version = edicion.programa_version
    programa = programa_version.programa

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).all()
    precio = float(edicion.precio or 0)
    descuento_porcentaje = float(detalle.descuento_aplicado or 0)
    factor = 1 - (descuento_porcentaje / 100)
    _expecteds, total_con_descuento = _expecteds_cuotas(precio, factor, dpm_list)
    numero_cuotas = len(dpm_list)
    monto_cuota = round(total_con_descuento / numero_cuotas) if numero_cuotas else 0

    return {
        "alumno_nombre_completo": f"{persona.apellido} {persona.nombre}",
        "alumno_ci": persona.ci or persona.pasaporte or "",
        "alumno_numero_registro": detalle.alumno.numero_registro or "",
        "programa_nombre": programa.nombre_programa,
        "programa_version": str(programa_version.version),
        "programa_edicion": str(edicion.edicion),
        "programa_anio": str(edicion.anio),
        "programa_carrera": detalle.carrera.nombre if detalle.carrera else "",
        "descuento_nombre": detalle.tipo_descuento.nombre if detalle.tipo_descuento else "",
        "descuento_porcentaje": f"{descuento_porcentaje:g}",
        "descuento_numero_formulario": detalle.numero_formulario_descuento or "",
        "pago_precio": f"{precio:,.2f}",
        "pago_matricula": f"{float(edicion.matricula or 0):,.2f}",
        "pago_monto_con_descuento": f"{total_con_descuento:,.2f}",
        "pago_numero_cuotas": str(numero_cuotas),
        "pago_monto_cuota": f"{monto_cuota:,.2f}",
        "fecha_hoy": date.today().strftime("%d/%m/%Y"),
    }
