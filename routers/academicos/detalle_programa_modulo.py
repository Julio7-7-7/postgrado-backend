from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, not_
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import get_current_user, require_permiso
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.alumno import Alumno
from models.historial_modulo import HistorialModulo
from models.lista_modulo_generada import ListaModuloGenerada
from models.contratacion_docente import ContratacionDocente
from models.modulo import Modulo
from models.programa_version import ProgramaVersion
from models.programa_version_edicion import ProgramaVersionEdicion
from models.disposicion_horas import DisposicionHoras
from models.horario import Horario
from routers.academicos.horarios import calcular_horas_cubiertas
from routers.pagos.matriz import _estado_financiero, congelar_precios_modulo_finalizado
from schemas.detalle_programa_modulo import DetalleProgramaModuloCreate, DetalleProgramaModuloUpdate, DetalleProgramaModuloResponse, ReordenarRequest
from schemas.detalle_programa_alumno import AlumnoBasico
from schemas.lista_modulo_generada import (
    ListaModuloGenerarRequest, ListaModuloGenerarResponse, ListaModuloHistorialResponse, AlumnoListaModulo,
)
from schemas.auth import UserResponse
from schemas.enums import ESTADOS_CON_CALIFICACION
from routers._edition_state import actualizar_estado_edicion
from routers.inscripciones.detalle_alumno import perder_becas_por_modulo_reprobado, perder_becas_por_modulo_impago
from routers._utils import sumar_dias_habiles, nombre_usuario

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

    impago_procesado = False
    if detalle.estado == "en_curso" and detalle.fecha_inicio:
        # Plazo de pago de la cuota del módulo (SCRUM-11), independiente del
        # plazo de calificación de abajo — no cambia detalle.estado, solo
        # dispara la pérdida de beca por impago. Sin fallback por defecto: si
        # la edición no ancló este plazo, no se aplica ninguna consecuencia.
        plazo_pago = detalle.programa_version_edicion.plazo_pago_modulo
        if plazo_pago:
            fecha_limite_pago = sumar_dias_habiles(detalle.fecha_inicio, plazo_pago.dias_habiles_plazo)
            if hoy > fecha_limite_pago:
                # Devuelve True aunque ningún alumno haya perdido la beca en
                # esta corrida puntual (ya la tenía perdida, o no tiene beca):
                # los callers de esta función (listar()/obtener()) solo hacen
                # commit() si el retorno es True, y sin esto las mutaciones
                # quedarían pendientes en la sesión y se descartarían sin
                # persistir (bug real encontrado por QA, SCRUM-11 Ronda 1).
                perder_becas_por_modulo_impago(detalle.id_detalle_programa_modulo, detalle.orden, db)
                impago_procesado = True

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
            # Congelar ANTES de aplicar la pérdida de beca: el módulo recién
            # finalizado se cursó bajo el descuento vigente hasta ahora, no
            # con el que le queda después de perderlo por reprobar este mismo
            # módulo (SCRUM-9).
            congelar_precios_modulo_finalizado(db, detalle)
            perder_becas_por_modulo_reprobado(detalle.id_detalle_programa_modulo, detalle.orden, db)
            return True

    return impago_procesado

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


def _listar_candidatos_lista_modulo(db: Session, id: int) -> tuple[DetalleProgramaModulo, list[dict]]:
    """Candidatos para la lista de programación de un módulo (SCRUM-20): alumnos
    de la edición en ESTADOS_CON_CALIFICACION (inscrito/incorporado/finalizado/
    graduado — mismo set que ya usa notas para "quién cursa módulos"), con su
    estado de pago para ESTE módulo (misma cuenta que la matriz de pagos, via
    _estado_financiero). Un postulante/observado todavía no fue confirmado para
    cursar nada — no corresponde programarlo en un módulo (bug real 2026-11:
    aparecía un postulante en la lista); un retirado tampoco. No persiste nada —
    el llamador decide qué hacer con la lista (mostrarla para selección manual,
    o filtrarla y generar el registro de auditoría)."""
    dpm = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id
    ).first()
    if not dpm:
        raise HTTPException(status_code=404, detail="Módulo no encontrado")

    edicion = dpm.programa_version_edicion
    precio = float(edicion.precio or 0)
    matricula = float(edicion.matricula or 0)

    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == edicion.id_programa_version_edicion
    ).all()
    dpas = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == edicion.id_programa_version_edicion,
        DetalleProgramaAlumno.estado.in_(ESTADOS_CON_CALIFICACION),
    ).all()
    alumnos_map = {
        a.id_alumno: a
        for a in db.query(Alumno).filter(Alumno.id_alumno.in_({d.id_alumno for d in dpas})).all()
    } if dpas else {}

    candidatos = []
    for dpa in dpas:
        est = _estado_financiero(db, dpa, dpm_list, precio, matricula)
        esperado = est["expecteds"].get(id, 0.0)
        pagado = est["pagado_por_dpm"].get(id, 0.0)
        pago_ok = (pagado >= esperado - 0.005) if esperado else True
        alumno = alumnos_map.get(dpa.id_alumno)
        if not alumno:
            continue
        candidatos.append({
            "id_detalle_programa_alumno": dpa.id_detalle_programa_alumno,
            "alumno": AlumnoBasico(
                id_alumno=alumno.id_alumno, nombre=alumno.nombre, apellido=alumno.apellido,
                ci=alumno.ci, numero_registro=alumno.numero_registro, expedido=alumno.expedido,
                correo=alumno.correo, celular=alumno.celular,
            ).model_dump(),
            "pago_ok": pago_ok,
        })
    return dpm, candidatos


@router.get("/{id}/lista-programacion/candidatos", response_model=list[AlumnoListaModulo])
def candidatos_lista_programacion(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("programacion_modulo.editar")),
):
    """Vista previa de candidatos antes de generar (SCRUM-20): no persiste nada —
    el frontend la usa para armar la selección manual (tildar/destildar por
    alumno) antes de confirmar con POST /lista-programacion."""
    _, candidatos = _listar_candidatos_lista_modulo(db, id)
    return candidatos


@router.post("/{id}/lista-programacion", response_model=ListaModuloGenerarResponse, status_code=201)
def generar_lista_programacion(
    id: int,
    data: ListaModuloGenerarRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("programacion_modulo.editar")),
):
    """Genera la lista de programación del módulo para CPD (SCRUM-20) a partir de
    una selección explícita de alumnos (ids_alumnos) — el usuario arma esa
    selección a mano en el frontend sobre /lista-programacion/candidatos,
    pudiendo incluir puntualmente a alguien que no pagó o excluir a alguien que
    sí pagó. incluyo_no_pagados queda derivado de si la selección final
    contiene algún pago_ok=False. Cada generación queda auditada en
    lista_modulo_generada — append-only, no se edita ni se borra."""
    dpm, candidatos = _listar_candidatos_lista_modulo(db, id)
    candidatos_por_id = {c["id_detalle_programa_alumno"]: c for c in candidatos}

    ids_unicos = dict.fromkeys(data.ids_alumnos)  # dedupe preservando orden (QA F-01: un id repetido duplicaba la fila en el snapshot)
    alumnos_out = [candidatos_por_id[i] for i in ids_unicos if i in candidatos_por_id]
    if not alumnos_out:
        raise HTTPException(status_code=400, detail="Seleccioná al menos un alumno para la lista")

    registro = ListaModuloGenerada(
        id_detalle_programa_modulo=id,
        id_usuario=current_user.id_usuario,
        incluyo_no_pagados=any(not a["pago_ok"] for a in alumnos_out),
        alumnos=alumnos_out,
        cantidad_alumnos=len(alumnos_out),
    )
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return _lista_modulo_a_response(registro, dpm, db)


def _lista_modulo_a_response(registro: ListaModuloGenerada, dpm: DetalleProgramaModulo, db: Session) -> ListaModuloGenerarResponse:
    return ListaModuloGenerarResponse(
        id_lista_modulo=registro.id_lista_modulo,
        incluyo_no_pagados=registro.incluyo_no_pagados,
        cantidad_alumnos=registro.cantidad_alumnos,
        created_at=registro.created_at,
        alumnos=registro.alumnos,
        programa=dpm.programa_nombre,
        programa_codigo=dpm.programa_codigo,
        modulo_nombre=dpm.modulo.nombre_modulo,
        modulo_sigla=dpm.modulo.sigla,
        modulo_orden=dpm.orden,
        edicion=dpm.edicion,
        generado_por=nombre_usuario(db, registro.id_usuario),
    )


@router.get("/{id}/lista-programacion/historial", response_model=list[ListaModuloHistorialResponse])
def historial_lista_programacion(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("programacion_modulo.ver")),
):
    registros = db.query(ListaModuloGenerada).filter(
        ListaModuloGenerada.id_detalle_programa_modulo == id
    ).order_by(ListaModuloGenerada.created_at.desc()).all()
    return [
        ListaModuloHistorialResponse(
            id_lista_modulo=r.id_lista_modulo,
            incluyo_no_pagados=r.incluyo_no_pagados,
            cantidad_alumnos=r.cantidad_alumnos,
            created_at=r.created_at,
            generado_por=nombre_usuario(db, r.id_usuario),
        )
        for r in registros
    ]


@router.get("/{id}/lista-programacion/{id_lista}", response_model=ListaModuloGenerarResponse)
def obtener_lista_programacion(
    id: int,
    id_lista: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("programacion_modulo.ver")),
):
    """Reimpresión de una lista ya generada (historial), con el detalle completo de alumnos."""
    registro = db.query(ListaModuloGenerada).filter(
        ListaModuloGenerada.id_lista_modulo == id_lista,
        ListaModuloGenerada.id_detalle_programa_modulo == id,
    ).first()
    if not registro:
        raise HTTPException(status_code=404, detail="Lista no encontrada")
    return _lista_modulo_a_response(registro, registro.detalle_programa_modulo, db)
