from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, not_
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import get_current_user, require_permiso
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.historial_modulo import HistorialModulo
from models.contratacion_docente import ContratacionDocente
from models.modulo import Modulo
from models.programa_version import ProgramaVersion
from models.programa_version_edicion import ProgramaVersionEdicion
from models.disposicion_horas import DisposicionHoras
from models.horario import Horario
from routers.academicos.horarios import calcular_horas_cubiertas
from schemas.detalle_programa_modulo import DetalleProgramaModuloCreate, DetalleProgramaModuloUpdate, DetalleProgramaModuloResponse, ReordenarRequest
from schemas.auth import UserResponse
from routers._edition_state import actualizar_estado_edicion
from routers._utils import sumar_dias_habiles

router = APIRouter(
    prefix="/detalle-programa-modulo",
    tags=["Detalle Programa Modulo"],
    dependencies=[Depends(get_current_user)]
)

def _dias_minimos_modulo(detalle: DetalleProgramaModulo, db: Session) -> int:
    """Piso de días corridos de calendario (fecha_fin - fecha_inicio) para un
    módulo, según la disposición de horas ACTIVA del tipo de programa al que
    pertenece — reemplaza al viejo DURACION_MINIMA_DIAS global, ahora
    configurable por tipo de programa (ver models/disposicion_horas.py)."""
    id_tipo_programa = detalle.programa_version_edicion.programa_version.programa.id_tipo_programa
    disposicion = db.query(DisposicionHoras).filter(
        DisposicionHoras.id_tipo_programa == id_tipo_programa,
        DisposicionHoras.estado == "activo",
    ).first()
    if not disposicion:
        raise HTTPException(
            status_code=400,
            detail="Configurá primero la disposición de horas para este tipo de programa",
        )
    return disposicion.dias_minimos_modulo

ESTADOS_CON_MOTIVO = {"reprogramado"}
MOTIVO_AUTO_EN_CURSO = "Cambiado a estado en curso por fechas"
MOTIVO_AUTO_FINALIZADO = "Finalizado por vencimiento del plazo de calificación"

ESTADO_TRANSICIONES = {
    "programado": {"en_curso"},
    "en_curso": {"reprogramado", "finalizado"},
    "reprogramado": {"en_curso"},
    "finalizado": set(),
}

def validar_transicion(estado_actual: str, estado_nuevo: str):
    permitidos = ESTADO_TRANSICIONES.get(estado_actual, set())
    if estado_nuevo not in permitidos:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No se puede cambiar de '{estado_actual}' a '{estado_nuevo}'. "
                f"Transiciones permitidas: {', '.join(sorted(permitidos)) if permitidos else 'ninguna'}"
            )
        )

def query_base(db):
    return db.query(DetalleProgramaModulo).options(
        joinedload(DetalleProgramaModulo.modulo),
        joinedload(DetalleProgramaModulo.contrataciones).joinedload(ContratacionDocente.docente),
        joinedload(DetalleProgramaModulo.programa_version_edicion)
            .joinedload(ProgramaVersionEdicion.programa_version)
            .joinedload(ProgramaVersion.programa),
    )

def poblar_docente_y_contratacion(detalles: list[DetalleProgramaModulo] | DetalleProgramaModulo):
    lista = detalles if isinstance(detalles, list) else [detalles]
    for d in lista:
        d.docente = None
        d.contratacion = None
        for c in d.contrataciones:
            if c.estado != "truncado":
                d.docente = c.docente
                d.contratacion = c
                break

def actualizar_estado_auto(detalle: DetalleProgramaModulo, db: Session) -> bool:
    hoy = date.today()

    if detalle.estado == "programado" and detalle.fecha_inicio and detalle.fecha_inicio <= hoy:
        detalle.estado = "en_curso"
        historial = HistorialModulo(
            id_detalle_programa_modulo=detalle.id_detalle_programa_modulo,
            estado_anterior="programado",
            estado_nuevo="en_curso",
            motivo=MOTIVO_AUTO_EN_CURSO,
            fecha_inicio_original=detalle.fecha_inicio,
            fecha_inicio_nuevo=detalle.fecha_inicio,
            fecha_fin_original=detalle.fecha_fin,
            fecha_fin_nuevo=detalle.fecha_fin,
        )
        db.add(historial)
        actualizar_estado_edicion(detalle.id_programa_version_edicion, db)
        return True

    if detalle.estado == "reprogramado" and detalle.fecha_inicio and detalle.fecha_inicio <= hoy:
        detalle.estado = "en_curso"
        historial = HistorialModulo(
            id_detalle_programa_modulo=detalle.id_detalle_programa_modulo,
            estado_anterior="reprogramado",
            estado_nuevo="en_curso",
            motivo=MOTIVO_AUTO_EN_CURSO,
            fecha_inicio_original=detalle.fecha_inicio,
            fecha_inicio_nuevo=detalle.fecha_inicio,
            fecha_fin_original=detalle.fecha_fin,
            fecha_fin_nuevo=detalle.fecha_fin,
        )
        db.add(historial)
        actualizar_estado_edicion(detalle.id_programa_version_edicion, db)
        return True

    if detalle.estado == "en_curso" and detalle.fecha_fin:
        # El plazo queda anclado en la edición al crearla (nunca se
        # recalcula si la norma cambia después, ver models/plazo_calificacion.py).
        # Fallback a 5 días hábiles para ediciones sin plazo anclado
        # (históricas, o tipo de programa sin configurar).
        plazo = detalle.programa_version_edicion.plazo_calificacion
        dias_plazo = plazo.dias_habiles_plazo if plazo else 5
        fecha_limite_notas = sumar_dias_habiles(detalle.fecha_fin, dias_plazo)
        if hoy > fecha_limite_notas:
            detalle.estado = "finalizado"
            historial = HistorialModulo(
                id_detalle_programa_modulo=detalle.id_detalle_programa_modulo,
                estado_anterior="en_curso",
                estado_nuevo="finalizado",
                motivo=MOTIVO_AUTO_FINALIZADO,
                fecha_inicio_original=detalle.fecha_inicio,
                fecha_inicio_nuevo=detalle.fecha_inicio,
                fecha_fin_original=detalle.fecha_fin,
                fecha_fin_nuevo=detalle.fecha_fin,
            )
            db.add(historial)
            actualizar_estado_edicion(detalle.id_programa_version_edicion, db)
            return True

    return False

@router.post("/", response_model=DetalleProgramaModuloResponse, status_code=201)
def crear(data: DetalleProgramaModuloCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("programacion_modulo.crear"))):
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
    ).first()
    if not edicion:
        raise HTTPException(status_code=400, detail="La edición especificada no existe")
    if not db.query(Modulo).filter(Modulo.id_modulo == data.id_modulo).first():
        raise HTTPException(status_code=400, detail="El módulo especificado no existe")
    orden_existente = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == data.id_programa_version_edicion,
        DetalleProgramaModulo.orden == data.orden
    ).first()
    if orden_existente:
        raise HTTPException(status_code=400, detail=f"Ya existe un módulo con orden {data.orden} en esta edición")
    datos = data.model_dump()
    # Mismo criterio que al lanzar la edición completa: si no se especifica
    # modalidad propia, el módulo hereda la de la edición en vez de quedar null.
    if datos.get("modalidad") is None:
        datos["modalidad"] = edicion.modalidad
    nuevo = DetalleProgramaModulo(**datos)
    db.add(nuevo)
    db.flush()
    actualizar_estado_auto(nuevo, db)
    db.commit()
    db.refresh(nuevo)
    detalle = query_base(db).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == nuevo.id_detalle_programa_modulo
    ).first()
    poblar_docente_y_contratacion(detalle)
    return detalle

@router.post("/reordenar", status_code=200)
def reordenar(data: ReordenarRequest, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("programacion_modulo.editar"))):
    ids_recibidos = {item.id_detalle for item in data.ordenes}
    ordenes_recibidos = [item.orden for item in data.ordenes]
    esperados = set(range(1, len(data.ordenes) + 1))

    if set(ordenes_recibidos) != esperados:
        raise HTTPException(status_code=400, detail="Los órdenes deben ser 1..N sin repetir")

    existentes = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == data.id_edicion
    ).all()

    ids_reales = {d.id_detalle_programa_modulo for d in existentes}
    if ids_recibidos != ids_reales:
        raise HTTPException(status_code=400, detail="Los módulos enviados no coinciden con los de la edición")

    dpm_map = {d.id_detalle_programa_modulo: d for d in existentes}

    for item in data.ordenes:
        d = dpm_map.get(item.id_detalle)
        if not d:
            continue
        if d.estado in ("en_curso", "finalizado") and item.orden != d.orden:
            etiqueta = "en curso" if d.estado == "en_curso" else "finalizado"
            raise HTTPException(
                status_code=400,
                detail=f"No se puede reordenar: no se puede mover un módulo {etiqueta}",
            )

    for item in data.ordenes:
        db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_detalle_programa_modulo == item.id_detalle
        ).update({"orden": -item.orden})

    db.flush()

    for item in data.ordenes:
        db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_detalle_programa_modulo == item.id_detalle
        ).update({"orden": item.orden})

    # Intercambio de fechas: las fechas quedan ancladas a la posición (slot).
    # Tras el reordenamiento, cada módulo hereda las fechas del slot donde queda.
    fechas_por_slot = {
        idx + 1: (d.fecha_inicio, d.fecha_fin)
        for idx, d in enumerate(sorted(existentes, key=lambda x: x.orden))
    }
    nuevo_orden_por_id = {item.id_detalle: item.orden for item in data.ordenes}

    hoy = date.today()
    modulos_afectados = []

    for d in existentes:
        nuevo_inicio, nuevo_fin = fechas_por_slot[nuevo_orden_por_id[d.id_detalle_programa_modulo]]

        # Un módulo programado/reprogramado nunca puede quedar con fechas pasadas:
        # si se adelanta su inicio, arranca desde hoy (nunca se marca finalizado solo).
        if d.estado in ("programado", "reprogramado") and nuevo_inicio and nuevo_inicio < hoy:
            duracion = (nuevo_fin - nuevo_inicio).days if nuevo_fin else 0
            nuevo_inicio = hoy
            nuevo_fin = hoy + timedelta(days=max(duracion, _dias_minimos_modulo(d, db)))

        if d.fecha_inicio == nuevo_inicio and d.fecha_fin == nuevo_fin:
            continue

        modulos_afectados.append({
            "id_detalle_programa_modulo": d.id_detalle_programa_modulo,
            "sigla": d.modulo.sigla if d.modulo else "",
            "fecha_inicio": nuevo_inicio,
            "fecha_fin": nuevo_fin,
        })

        historial = HistorialModulo(
            id_detalle_programa_modulo=d.id_detalle_programa_modulo,
            estado_anterior=None,
            estado_nuevo=None,
            motivo="Reordenamiento — fechas intercambiadas entre módulos",
            fecha_inicio_original=d.fecha_inicio,
            fecha_fin_original=d.fecha_fin,
            fecha_inicio_nuevo=nuevo_inicio,
            fecha_fin_nuevo=nuevo_fin,
        )
        db.add(historial)

        d.fecha_inicio = nuevo_inicio
        d.fecha_fin = nuevo_fin

        contratacion_activa = db.query(ContratacionDocente).filter(
            ContratacionDocente.id_detalle_modulo == d.id_detalle_programa_modulo,
            ContratacionDocente.estado != "truncado",
        ).first()
        if contratacion_activa:
            from routers.docentes.contrataciones import verificar_disponibilidad
            db.flush()
            verificar_disponibilidad(db, contratacion_activa.id_docente, d.id_detalle_programa_modulo)
            contratacion_activa.fecha_inicio = d.fecha_inicio
            contratacion_activa.fecha_fin = d.fecha_fin

    db.commit()

    return {
        "mensaje": "Orden y fechas actualizados correctamente",
        "modulos_afectados": modulos_afectados,
    }


@router.get("/", response_model=list[DetalleProgramaModuloResponse])
def listar(
    edicion_id: int | None = None,
    id_docente: int | None = None,
    programa_id: int | None = None,
    disponible: bool | None = None,
    db: Session = Depends(get_db),
current_user: UserResponse = Depends(require_permiso("programacion_modulo.ver")),
    ):
    query = query_base(db)
    if edicion_id:
        query = query.filter(DetalleProgramaModulo.id_programa_version_edicion == edicion_id)
    if id_docente:
        subq = select(ContratacionDocente.id_detalle_modulo).where(
            ContratacionDocente.id_docente == id_docente,
            ContratacionDocente.estado != "truncado",
        )
        query = query.filter(DetalleProgramaModulo.id_detalle_programa_modulo.in_(subq))
    if programa_id:
        query = (
            query
            .join(DetalleProgramaModulo.programa_version_edicion)
            .join(ProgramaVersionEdicion.programa_version)
            .filter(ProgramaVersion.id_programa == programa_id)
        )
    if disponible:
        subq_activa = select(ContratacionDocente.id_detalle_modulo).where(
            ContratacionDocente.estado != "truncado",
        )
        query = query.filter(
            not_(DetalleProgramaModulo.id_detalle_programa_modulo.in_(subq_activa))
        )
    resultados = query.all()
    cambios = False
    for d in resultados:
        if actualizar_estado_auto(d, db):
            cambios = True
    if cambios:
        db.commit()
        resultados = query.all()
    poblar_docente_y_contratacion(resultados)
    return resultados

@router.get("/{id}", response_model=DetalleProgramaModuloResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("programacion_modulo.ver"))):
    detalle = query_base(db).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="No encontrado")
    if actualizar_estado_auto(detalle, db):
        db.commit()
        detalle = query_base(db).filter(
            DetalleProgramaModulo.id_detalle_programa_modulo == id
        ).first()
    poblar_docente_y_contratacion(detalle)
    return detalle

@router.patch("/{id}", response_model=DetalleProgramaModuloResponse)
def editar(id: int, data: DetalleProgramaModuloUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("programacion_modulo.editar"))):
    detalle = query_base(db).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="No encontrado")

    estado_solicitado = data.estado
    fecha_inicio = data.fecha_inicio
    fecha_fin = data.fecha_fin

    estado_changed = estado_solicitado is not None and estado_solicitado != detalle.estado

    dias_minimos = _dias_minimos_modulo(detalle, db)

    # Auto-fechas al pasar a en_curso
    if estado_solicitado == "en_curso" and estado_changed:
        if fecha_inicio is None:
            fecha_inicio = date.today()
        if fecha_fin is None:
            fecha_fin = fecha_inicio + timedelta(days=dias_minimos)

    inicio_changed = fecha_inicio is not None and fecha_inicio != detalle.fecha_inicio
    fin_changed = fecha_fin is not None and fecha_fin != detalle.fecha_fin

    # Auto reprogramado al modificar fechas de un módulo en curso
    if detalle.estado == "en_curso" and not estado_changed and (inicio_changed or fin_changed):
        estado_solicitado = "reprogramado"
        estado_changed = True

    # Validar duración mínima si hay fechas
    if fecha_inicio and fecha_fin:
        diff = (fecha_fin - fecha_inicio).days
        if diff < dias_minimos:
            raise HTTPException(
                status_code=400,
                detail=f"La duración mínima del módulo es de {dias_minimos} días (actual: {diff})"
            )

    # Validar que las fechas del módulo estén dentro del rango de la edición
    edicion = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion
    ).first()
    fecha_ini_mod = fecha_inicio if inicio_changed else detalle.fecha_inicio
    fecha_fin_mod = fecha_fin if fin_changed else detalle.fecha_fin
    if edicion and edicion.fecha_inicio and fecha_ini_mod and fecha_ini_mod < edicion.fecha_inicio:
        raise HTTPException(
            status_code=400,
            detail=f"La fecha de inicio del módulo ({fecha_ini_mod.strftime('%d/%m/%Y')}) no puede ser anterior a la fecha de inicio de la edición ({edicion.fecha_inicio.strftime('%d/%m/%Y')})"
        )
    if edicion and edicion.fecha_fin and fecha_fin_mod and fecha_fin_mod > edicion.fecha_fin:
        raise HTTPException(
            status_code=400,
            detail=f"La fecha de fin del módulo ({fecha_fin_mod.strftime('%d/%m/%Y')}) no puede ser posterior a la fecha de fin de la edición ({edicion.fecha_fin.strftime('%d/%m/%Y')})"
        )

    # Validar que el horario armado cubra las horas académicas del módulo —
    # solo si ya hay franjas cargadas (si todavía no se armó el horario, no
    # hay nada que validar acá todavía). No es retroactivo: solo corre
    # cuando efectivamente se están fijando/cambiando las fechas.
    if fecha_ini_mod and fecha_fin_mod:
        horarios_activos = db.query(Horario).filter(
            Horario.id_detalle_programa_modulo == id,
            Horario.estado != "cancelado",
        ).all()
        if horarios_activos:
            horas_cubiertas = calcular_horas_cubiertas(horarios_activos, fecha_ini_mod, fecha_fin_mod)
            horas_requeridas = detalle.modulo.horas_academicas
            if horas_cubiertas < horas_requeridas:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"El horario cubre {horas_cubiertas:g} de las {horas_requeridas} horas académicas "
                        f"requeridas entre {fecha_ini_mod.strftime('%d/%m/%Y')} y {fecha_fin_mod.strftime('%d/%m/%Y')}. "
                        f"Agregá más franjas o extendé el rango de fechas."
                    ),
                )

    if estado_changed or inicio_changed or fin_changed:
        if estado_changed:
            validar_transicion(detalle.estado, estado_solicitado)

            if estado_solicitado in ESTADOS_CON_MOTIVO:
                if not data.motivo:
                    raise HTTPException(
                        status_code=400,
                        detail=f"El campo motivo es obligatorio cuando el estado es {estado_solicitado}"
                    )
                if len(data.motivo.strip()) < 5:
                    raise HTTPException(
                        status_code=400,
                        detail="El motivo debe tener al menos 5 caracteres"
                    )

        partes = []
        if estado_changed:
            partes.append(f"estado: '{detalle.estado}' → '{estado_solicitado}'")
        if inicio_changed:
            old_ini = detalle.fecha_inicio.strftime('%d/%m/%Y') if detalle.fecha_inicio else '—'
            partes.append(f"fecha inicio: {old_ini} → {fecha_inicio.strftime('%d/%m/%Y')}")
        if fin_changed:
            old_fin = detalle.fecha_fin.strftime('%d/%m/%Y') if detalle.fecha_fin else '—'
            partes.append(f"fecha fin: {old_fin} → {fecha_fin.strftime('%d/%m/%Y')}")

        if data.motivo:
            motivo = f"Cambio manual — {data.motivo.strip()}"
        elif estado_changed:
            motivo = f"Cambio manual — {', '.join(partes)}"
        else:
            motivo = "Modificación de " + ", ".join(partes)

        historial = HistorialModulo(
            id_detalle_programa_modulo=id,
            estado_anterior=detalle.estado if estado_changed else None,
            estado_nuevo=estado_solicitado if estado_changed else None,
            motivo=motivo,
            fecha_inicio_original=detalle.fecha_inicio if inicio_changed else None,
            fecha_inicio_nuevo=fecha_inicio if inicio_changed else None,
            fecha_fin_original=detalle.fecha_fin if fin_changed else None,
            fecha_fin_nuevo=fecha_fin if fin_changed else None,
        )
        db.add(historial)

        if estado_changed:
            detalle.estado = estado_solicitado
            actualizar_estado_edicion(detalle.id_programa_version_edicion, db)
        if inicio_changed:
            detalle.fecha_inicio = fecha_inicio
        if fin_changed:
            detalle.fecha_fin = fecha_fin

    # Re-validar conflictos de docente si cambian las fechas del módulo
    if inicio_changed or fin_changed:
        contratacion_activa = db.query(ContratacionDocente).filter(
            ContratacionDocente.id_detalle_modulo == id,
            ContratacionDocente.estado != "truncado",
        ).first()
        if contratacion_activa:
            from routers.docentes.contrataciones import verificar_disponibilidad
            db.flush()
            verificar_disponibilidad(db, contratacion_activa.id_docente, id)
            contratacion_activa.fecha_inicio = detalle.fecha_inicio
            contratacion_activa.fecha_fin = detalle.fecha_fin

    if data.orden is not None:
        orden_existente = db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_programa_version_edicion == detalle.id_programa_version_edicion,
            DetalleProgramaModulo.orden == data.orden,
            DetalleProgramaModulo.id_detalle_programa_modulo != id
        ).first()
        if orden_existente:
            raise HTTPException(status_code=400, detail=f"Ya existe un módulo con orden {data.orden} en esta edición")
        detalle.orden = data.orden

    if data.modalidad is not None:
        detalle.modalidad = data.modalidad.value

    db.commit()
    detalle = query_base(db).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id
    ).first()
    poblar_docente_y_contratacion(detalle)
    return detalle
