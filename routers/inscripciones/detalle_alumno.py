from fastapi import APIRouter, Depends, HTTPException, Query
from datetime import date, datetime
from sqlalchemy.orm import Session, joinedload
import math
from database import get_db
from dependencies import get_current_user, require_permiso
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.orden_pago import OrdenPago
from models.modalidad_academica import ModalidadAcademica
from models.tipo_descuento import TipoDescuento
from models.modalidad_tipo_descuento import ModalidadTipoDescuento
from models.modalidad_tipo_programa import ModalidadTipoPrograma
from models.programa_version_edicion import ProgramaVersionEdicion
from models.programa_version import ProgramaVersion
from models.control_documentacion import ControlDocumentacion
from models.requisito import Requisito
from models.alumno import Alumno
from models.persona import Persona
from models.carrera import Carrera
from models.usuario import Usuario
from models.transaccion_pago import TransaccionPago
from models.modalidad_requisito import ModalidadRequisito
from models.historial_inscripcion import HistorialInscripcion
from models.respaldo_retiro import RespaldoRetiro
from models.nota import Nota
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from passlib.context import CryptContext
from schemas.detalle_programa_alumno import (
    DetalleProgramaAlumnoCreate, DetalleProgramaAlumnoUpdate, DetalleProgramaAlumnoResponse,
    DetalleProgramaAlumnoHistoricoCreate, InscripcionEdicionItem, PaginatedInscripcionesResponse, AlumnoBasico,
    FormularioDescuentoUpdate, RetirarRequest, RetiroAdministrativoRequest, CarpetaFisicaRequest,
)
from schemas.confirmacion_dpa import RechazarBecaRequest, ReactivarBecaRequest, AnularBecaRequest
from schemas.enums import clasificar_nota, ESTADOS_CON_CALIFICACION
from routers.pagos.matriz import _estado_financiero, clasificar_historial_deuda
from schemas.admin import AutoInscribirRequest
from schemas.auth import UserResponse
from routers._utils import resolver_modulo_inicio, validar_carrera_modalidad, guardar_documento_base64, fecha_limite_entrega_fisica, dias_totales_entrega_fisica, nombres_usuarios_batch

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

router = APIRouter(
    prefix="/detalle-programa-alumno",
    tags=["Detalle Programa Alumno"],
    dependencies=[Depends(get_current_user)]
)

TRANSICIONES_ESTADO = {
    "postulante": ["observado", "inscrito", "retirado"],
    "observado": ["inscrito", "postulante", "retirado"],
    "inscrito": ["incorporado", "finalizado", "retirado"],
    "incorporado": ["finalizado", "retirado"],
    "finalizado": ["graduado"],
    "graduado": [],
    "retirado": ["postulante"],
}


def _validar_transicion_estado(estado_actual, nuevo_estado):
    opciones = TRANSICIONES_ESTADO.get(estado_actual, [])
    valor = nuevo_estado.value if hasattr(nuevo_estado, 'value') else nuevo_estado
    if valor not in opciones:
        raise HTTPException(
            status_code=400,
            detail=f"No se puede cambiar de '{estado_actual}' a '{valor}'"
        )


ESTADOS_ACTIVOS_PROGRAMA = {"postulante", "observado", "inscrito", "incorporado", "finalizado", "graduado"}


def _validar_no_inscripcion_programa(id_alumno: int, id_programa_version_edicion: int, db: Session):
    """Un alumno no puede postularse a otra edición del mismo programa
    mientras tenga una inscripción activa (no retirada) en cualquier edición."""
    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_programa_version_edicion
    ).first()
    if not pve:
        return

    duplicado_programa = db.query(DetalleProgramaAlumno).join(
        ProgramaVersionEdicion,
        DetalleProgramaAlumno.id_programa_version_edicion == ProgramaVersionEdicion.id_programa_version_edicion
    ).filter(
        DetalleProgramaAlumno.id_alumno == id_alumno,
        ProgramaVersionEdicion.id_programa_version == pve.id_programa_version,
        DetalleProgramaAlumno.id_programa_version_edicion != id_programa_version_edicion,
        DetalleProgramaAlumno.estado.in_(ESTADOS_ACTIVOS_PROGRAMA),
    ).first()

    if duplicado_programa:
        raise HTTPException(
            status_code=400,
            detail="Ya tenés una inscripción activa en otra edición de este programa. "
                   "Esperá a que sea rechazada o retirada para postularse nuevamente."
        )


def _verificar_historial_deuda(id_alumno: int, justificacion: str | None, db: Session, *, bloqueo_duro: bool = False) -> dict | None:
    """Alerta de historial de deuda al re-inscribirse (SCRUM-18). Solo
    'deuda' bloquea — 'abandono'/'limpio' nunca impiden nada, son solo
    informativos del lado del frontend. En flujos con un admin del otro
    lado (bloqueo_duro=False) el 409 se puede superar mandando
    `justificacion`, que el caller debe guardar en HistorialInscripcion
    (tipo_movimiento='alerta_deuda_omitida') junto al resultado devuelto acá.
    En el auto-servicio del portal (bloqueo_duro=True) no hay forma de
    superarlo — no hay nadie del lado admin para justificarlo."""
    resultado = clasificar_historial_deuda(db, id_alumno)
    if resultado["nivel"] != "deuda":
        return None
    if bloqueo_duro:
        raise HTTPException(status_code=409, detail={
            "mensaje": "Tenés una deuda pendiente de una inscripción anterior. Contactate con administración para regularizarla.",
            "historial_deuda": resultado,
        })
    if not justificacion or not justificacion.strip():
        raise HTTPException(status_code=409, detail={
            "mensaje": "Este alumno tiene una deuda pendiente de una inscripción anterior.",
            "historial_deuda": resultado,
        })
    return resultado


def _validar_cupo(id_programa_version_edicion, db: Session):
    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_programa_version_edicion
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")
    if pve.es_historico:
        raise HTTPException(
            status_code=400,
            detail="No se puede inscribir en una edición histórica"
        )
    if pve.estado not in ("programado", "en_curso"):
        raise HTTPException(
            status_code=400,
            detail=f"No se puede inscribir en una edición con estado '{pve.estado}'"
        )
    inscritos = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == id_programa_version_edicion,
        DetalleProgramaAlumno.estado != "retirado",
    ).count()
    if pve.cupo_maximo is not None and inscritos >= pve.cupo_maximo:
        raise HTTPException(
            status_code=400,
            detail=f"No hay cupo disponible. Máximo: {pve.cupo_maximo}, inscritos: {inscritos}"
        )


def generar_control_documentacion(id_detalle: int, id_modalidad_academica: int, db: Session):
    from models.modalidad_requisito import ModalidadRequisito
    vinculos = db.query(ModalidadRequisito).filter(
        ModalidadRequisito.id_modalidad_academica == id_modalidad_academica,
    ).all()
    requisito_ids = [v.id_requisito for v in vinculos]
    if not requisito_ids:
        return
    requisitos = db.query(Requisito).filter(
        Requisito.id_requisito.in_(requisito_ids),
        Requisito.estado == "activo",
        Requisito.nombre != "Carta de Solicitud de Incorporación"
    ).all()
    db.flush()
    existentes = {
        e[0] for e in db.query(ControlDocumentacion.id_requisito).filter(
            ControlDocumentacion.id_detalle_programa_alumno == id_detalle,
            ControlDocumentacion.id_requisito.in_([r.id_requisito for r in requisitos]),
            ControlDocumentacion.origen == "inscripcion",
        ).all()
    }
    for requisito in requisitos:
        if requisito.id_requisito in existentes:
            continue
        control = ControlDocumentacion(
            id_detalle_programa_alumno=id_detalle,
            id_requisito=requisito.id_requisito,
            estado="pendiente",
            origen="inscripcion",
        )
        db.add(control)
    db.flush()


def generar_control_descuento(id_detalle: int, id_modalidad_academica: int, id_tipo_descuento: int, db: Session):
    vinculo = db.query(ModalidadTipoDescuento).filter(
        ModalidadTipoDescuento.id_modalidad_academica == id_modalidad_academica,
        ModalidadTipoDescuento.id_tipo_descuento == id_tipo_descuento,
    ).first()
    if not vinculo:
        return

    tipo_desc = db.query(TipoDescuento).options(
        joinedload(TipoDescuento.requisitos)
    ).filter(
        TipoDescuento.id_tipo_descuento == id_tipo_descuento
    ).first()

    db.flush()
    for requisito in tipo_desc.requisitos:
        existente = db.query(ControlDocumentacion).filter(
            ControlDocumentacion.id_detalle_programa_alumno == id_detalle,
            ControlDocumentacion.id_requisito == requisito.id_requisito,
            ControlDocumentacion.origen == "beca",
        ).first()
        if not existente:
            control = ControlDocumentacion(
                id_detalle_programa_alumno=id_detalle,
                id_requisito=requisito.id_requisito,
                estado="pendiente",
                origen="beca",
            )
            db.add(control)


def limpiar_control_descuento(id_detalle: int, id_tipo_descuento: int, db: Session):
    """Se corrigió la beca del alumno: los control_documentacion de origen='beca'
    quedan huérfanos (ya no hay beca a la que pertenezcan). Como todo requisito
    configurado es obligatorio por definición, no hay estado intermedio "ya no
    obligatorio" — la fila se elimina."""
    tipo_desc = db.query(TipoDescuento).options(
        joinedload(TipoDescuento.requisitos)
    ).filter(
        TipoDescuento.id_tipo_descuento == id_tipo_descuento
    ).first()
    if not tipo_desc:
        return
    requisito_ids = [r.id_requisito for r in tipo_desc.requisitos]
    if not requisito_ids:
        return
    db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id_detalle,
        ControlDocumentacion.id_requisito.in_(requisito_ids),
        ControlDocumentacion.origen == "beca",
    ).delete(synchronize_session=False)


def perder_becas_por_modulo_reprobado(id_detalle_programa_modulo: int, modulo_orden: int, db: Session):
    """Un módulo finaliza con nota insuficiente/abandono (SCRUM-9): el alumno
    pierde la beca automáticamente, sin excepción. Antes esto era un cálculo
    al vuelo solo en la matriz de pagos (routers/pagos/matriz.py), nunca
    reflejado en el resto del sistema — ahora se persiste y queda en
    historial_inscripcion para que Adm Contable pueda reactivarla a mano."""
    notas = db.query(Nota).filter(Nota.id_detalle_programa_modulo == id_detalle_programa_modulo).all()
    for nota in notas:
        cal = clasificar_nota(float(nota.nota)).value
        if cal not in ("insuficiente", "abandono"):
            continue
        detalle = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == nota.id_detalle_programa_alumno
        ).first()
        if not detalle or not detalle.id_tipo_descuento:
            continue
        perdido = detalle.id_tipo_descuento
        detalle.id_tipo_descuento_perdido = perdido
        detalle.id_tipo_descuento = None
        detalle.descuento_aplicado = 0.0
        detalle.beca_confirmada = False
        db.add(HistorialInscripcion(
            id_detalle_origen=detalle.id_detalle_programa_alumno,
            id_detalle_destino=detalle.id_detalle_programa_alumno,
            tipo_movimiento="beca_perdida",
            motivo=f"Reprobó el Módulo {modulo_orden} ({'Abandonó' if cal == 'abandono' else 'Insuficiente'})",
            cambios={"id_tipo_descuento": perdido},
        ))


def perder_becas_por_modulo_impago(id_detalle_programa_modulo: int, modulo_orden: int, db: Session):
    """Venció el plazo de pago del módulo (SCRUM-11) y el alumno no pagó la
    cuota: pierde la beca con el mismo mecanismo que
    perder_becas_por_modulo_reprobado (SCRUM-9), motivo distinto. No bloquea
    la calificación ni fuerza nada en el módulo — el alumno queda disponible
    en /solicitud/candidatos-migracion igual que cualquier DPA con nota
    faltante, sin cambios en esa consulta."""
    dpm = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id_detalle_programa_modulo
    ).first()
    if not dpm:
        return
    edicion = dpm.programa_version_edicion
    if not edicion:
        return
    dpm_list = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == dpm.id_programa_version_edicion
    ).all()
    alumnos = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == dpm.id_programa_version_edicion,
        DetalleProgramaAlumno.estado.in_(ESTADOS_CON_CALIFICACION),
    ).all()
    for detalle in alumnos:
        if not detalle.id_tipo_descuento:
            continue  # sin beca activa, nada que perder

        est = _estado_financiero(
            db, detalle, dpm_list, float(edicion.precio or 0), float(edicion.matricula or 0)
        )
        pagado = est["pagado_por_dpm"].get(id_detalle_programa_modulo, 0.0)
        esperado = est["expecteds"].get(id_detalle_programa_modulo, 0.0)
        if pagado >= esperado - 0.005:
            continue  # ya pagó, sin consecuencia

        perdido = detalle.id_tipo_descuento
        detalle.id_tipo_descuento_perdido = perdido
        detalle.id_tipo_descuento = None
        detalle.descuento_aplicado = 0.0
        detalle.beca_confirmada = False
        db.add(HistorialInscripcion(
            id_detalle_origen=detalle.id_detalle_programa_alumno,
            id_detalle_destino=detalle.id_detalle_programa_alumno,
            tipo_movimiento="beca_perdida",
            motivo=f"No pagó el Módulo {modulo_orden} dentro del plazo",
            cambios={"id_tipo_descuento": perdido},
        ))


def _reconciliar_requisitos(id_detalle: int, id_modalidad_academica: int, id_tipo_descuento: int | None, db: Session):
    """Elimina los controles cuyo requisito ya no aplica, por separado según su
    origen: inscripción contra lo que exige la modalidad académica, beca contra
    lo que exige el tipo de descuento (sin unirlos — cada origen es una fila
    independiente desde SCRUM-8). Todo requisito configurado es obligatorio por
    definición, así que no hay "ya no obligatorio" — si dejó de aplicar, se borra."""
    vinculos = db.query(ModalidadRequisito).filter(
        ModalidadRequisito.id_modalidad_academica == id_modalidad_academica,
    ).all()
    requisito_ids = [v.id_requisito for v in vinculos]
    requisitos_inscripcion = db.query(Requisito).filter(
        Requisito.id_requisito.in_(requisito_ids),
        Requisito.estado == "activo",
        Requisito.nombre != "Carta de Solicitud de Incorporación",
    ).all() if requisito_ids else []
    necesarios_inscripcion = {r.id_requisito for r in requisitos_inscripcion}

    necesarios_beca = set()
    if id_tipo_descuento:
        tipo_desc = db.query(TipoDescuento).options(
            joinedload(TipoDescuento.requisitos)
        ).filter(
            TipoDescuento.id_tipo_descuento == id_tipo_descuento
        ).first()
        if tipo_desc:
            necesarios_beca = {r.id_requisito for r in tipo_desc.requisitos}

    controles = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id_detalle,
    ).all()
    for ctrl in controles:
        necesarios = necesarios_beca if ctrl.origen == "beca" else necesarios_inscripcion
        if ctrl.id_requisito not in necesarios:
            db.delete(ctrl)
    db.flush()


def _campo_valores_legibles(detalle, db: Session) -> dict:
    modalidad = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.id_modalidad_academica == detalle.id_modalidad_academica
    ).first()
    carrera = None
    if detalle.id_carrera:
        carrera = db.query(Carrera).filter(Carrera.id_carrera == detalle.id_carrera).first()
    beca = None
    if detalle.id_tipo_descuento:
        beca = db.query(TipoDescuento).filter(
            TipoDescuento.id_tipo_descuento == detalle.id_tipo_descuento
        ).first()

    estado = detalle.estado.value if hasattr(detalle.estado, "value") else (detalle.estado or "")
    return {
        "Modalidad académica": modalidad.nombre_modalidad if modalidad else "—",
        "Carrera": carrera.nombre if carrera else "Sin carrera",
        "Beca / descuento": f"{beca.nombre} ({float(beca.porcentaje):g}%)" if beca else "Sin beca",
        "Descuento aplicado": f"{float(detalle.descuento_aplicado or 0):g}%",
        "Módulo de inicio": detalle.modulo_inicio if detalle.modulo_inicio else 1,
        "N° título de provisión nacional": detalle.numero_titulo_provision or "—",
        "N° formulario de descuento": detalle.numero_formulario_descuento or "—",
        "Estado": estado.capitalize(),
    }


def _cambios_entre(antes: dict, despues: dict) -> list[dict]:
    return [
        {"campo": campo, "antes": antes[campo], "despues": despues[campo]}
        for campo in despues
        if antes.get(campo) != despues.get(campo)
    ]


def _registrar_modificacion(db: Session, id_dpa: int, cambios: list[dict], motivo: str | None, id_usuario: int | None):
    db.add(HistorialInscripcion(
        id_detalle_origen=id_dpa,
        id_detalle_destino=id_dpa,
        id_solicitud=None,
        tipo_movimiento="modificacion",
        motivo=motivo or None,
        cambios=cambios or None,
        id_usuario=id_usuario,
    ))


def validar_modalidad_programa(id_modalidad_academica: int, id_programa_version_edicion: int, db: Session):
    pv = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_programa_version_edicion
    ).first()
    if not pv:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    id_tipo_programa = pv.programa_version.programa.id_tipo_programa

    vinculo = db.query(ModalidadTipoPrograma).filter(
        ModalidadTipoPrograma.id_modalidad_academica == id_modalidad_academica,
        ModalidadTipoPrograma.id_tipo_programa == id_tipo_programa,
    ).first()
    if not vinculo:
        modalidad = db.query(ModalidadAcademica).filter(
            ModalidadAcademica.id_modalidad_academica == id_modalidad_academica
        ).first()
        nombre_modalidad = modalidad.nombre_modalidad if modalidad else str(id_modalidad_academica)
        nombre_tipo = pv.programa_version.programa.tipo_programa.nombre
        raise HTTPException(
            status_code=400,
            detail=f"La modalidad '{nombre_modalidad}' no está permitida para el tipo de programa '{nombre_tipo}'"
        )


def _validar_descuento(id_tipo_descuento: int, id_modalidad_academica: int, id_alumno: int, db: Session):
    tipo_descuento = db.query(TipoDescuento).filter(
        TipoDescuento.id_tipo_descuento == id_tipo_descuento,
        TipoDescuento.estado == "activo"
    ).first()
    if not tipo_descuento:
        raise HTTPException(status_code=404, detail="Tipo de descuento no encontrado o inactivo")

    if tipo_descuento.uso_unico:
        usado = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == id_alumno,
            DetalleProgramaAlumno.id_tipo_descuento == id_tipo_descuento,
            DetalleProgramaAlumno.estado.notin_(["postulante", "observado"])
        ).with_for_update().first()
        if usado:
            raise HTTPException(
                status_code=400,
                detail=f"El alumno ya utilizó el beneficio '{tipo_descuento.nombre}' anteriormente"
            )

    vinculo = db.query(ModalidadTipoDescuento).filter(
        ModalidadTipoDescuento.id_modalidad_academica == id_modalidad_academica,
        ModalidadTipoDescuento.id_tipo_descuento == id_tipo_descuento,
    ).first()
    if not vinculo:
        raise HTTPException(
            status_code=400,
            detail=f"El descuento '{tipo_descuento.nombre}' no está disponible para esta modalidad"
        )

    return tipo_descuento


def _cargar_con_relations(query):
    return query.options(
        joinedload(DetalleProgramaAlumno.alumno),
        joinedload(DetalleProgramaAlumno.modalidad_academica),
        joinedload(DetalleProgramaAlumno.carrera),
        joinedload(DetalleProgramaAlumno.programa_version_edicion),
        joinedload(DetalleProgramaAlumno.tipo_descuento),
        joinedload(DetalleProgramaAlumno.control_documentacion).joinedload(ControlDocumentacion.requisito),
    )


@router.post("/", response_model=DetalleProgramaAlumnoResponse, status_code=201)
def crear(data: DetalleProgramaAlumnoCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.crear"))):
    modalidad = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.id_modalidad_academica == data.id_modalidad_academica
    ).first()
    if not modalidad:
        raise HTTPException(status_code=404, detail="Modalidad académica no encontrada")
    if modalidad.estado != "activo":
        raise HTTPException(status_code=400, detail="La modalidad académica no está activa")

    validar_modalidad_programa(data.id_modalidad_academica, data.id_programa_version_edicion, db)
    validar_carrera_modalidad(data.id_modalidad_academica, data.id_carrera, db)

    existente = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == data.id_alumno,
        DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
    ).first()
    if existente:
        raise HTTPException(
            status_code=400,
            detail="El alumno ya está inscrito en esta edición del programa"
        )

    _validar_no_inscripcion_programa(data.id_alumno, data.id_programa_version_edicion, db)

    historial_deuda = _verificar_historial_deuda(data.id_alumno, data.justificacion_deuda, db)

    _validar_cupo(data.id_programa_version_edicion, db)

    descuento_aplicado = 0.0
    if data.id_tipo_descuento:
        td = _validar_descuento(data.id_tipo_descuento, data.id_modalidad_academica, data.id_alumno, db)
        descuento_aplicado = td.porcentaje

    payload = data.model_dump()
    payload.pop("justificacion_deuda", None)
    numero_registro_nuevo = payload.pop("numero_registro", None)

    nombre_modalidad = (modalidad.nombre_modalidad or "").strip().lower()
    if nombre_modalidad == "educación continua":
        if not (numero_registro_nuevo or "").strip():
            raise HTTPException(status_code=400, detail="El número de registro es obligatorio para Educación Continua")
    elif nombre_modalidad == "profesionales":
        if not payload.get("numero_titulo_provision"):
            raise HTTPException(status_code=400, detail="El número de título de provisión nacional es obligatorio para profesionales")

    nuevo = DetalleProgramaAlumno(**payload)
    nuevo.descuento_aplicado = descuento_aplicado
    nuevo.estado = "postulante"
    nuevo.fecha_inscripcion = date.today()
    db.add(nuevo)
    db.flush()

    if historial_deuda:
        db.add(HistorialInscripcion(
            id_detalle_origen=nuevo.id_detalle_programa_alumno,
            id_detalle_destino=nuevo.id_detalle_programa_alumno,
            tipo_movimiento="alerta_deuda_omitida",
            motivo=data.justificacion_deuda.strip(),
            cambios={"inscripciones_con_deuda": historial_deuda["inscripciones_con_deuda"]},
            id_usuario=current_user.id_usuario,
        ))

    if numero_registro_nuevo:
        alumno_perfil = db.query(Alumno).filter(Alumno.id_alumno == data.id_alumno).first()
        if alumno_perfil:
            alumno_perfil.numero_registro = numero_registro_nuevo.strip() or None

    generar_control_documentacion(nuevo.id_detalle_programa_alumno, data.id_modalidad_academica, db)

    if data.id_tipo_descuento:
        generar_control_descuento(nuevo.id_detalle_programa_alumno, data.id_modalidad_academica, data.id_tipo_descuento, db)

    db.commit()
    db.refresh(nuevo)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == nuevo.id_detalle_programa_alumno
        )
    ).first()


@router.post("/historico", response_model=DetalleProgramaAlumnoResponse, status_code=201)
def inscribir_historico(
    data: DetalleProgramaAlumnoHistoricoCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("carga_historica")),
):
    """Carga histórica (backfill): inscribe directamente a un alumno en una edición
    histórica, con fecha de inscripción y sin controles de documentación. El estado
    de la inscripción lo elige quien carga (por defecto 'inscrito') — por ejemplo
    'finalizado' para un tramo de historia ya completo, o 'inscrito' si el alumno
    sigue cursando de verdad esa edición en paralelo a una migración en curso."""
    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")
    if not pve.es_historico:
        raise HTTPException(
            status_code=400,
            detail="La carga de datos solo está habilitada para ediciones históricas",
        )

    validar_modalidad_programa(data.id_modalidad_academica, data.id_programa_version_edicion, db)
    validar_carrera_modalidad(data.id_modalidad_academica, data.id_carrera, db)

    ci_norm = data.alumno.ci.strip() if data.alumno.ci else None
    correo_norm = data.alumno.correo.strip().lower()

    alumno = None
    if ci_norm:
        alumno = db.query(Alumno).join(Persona, Alumno.id_persona == Persona.id_persona).filter(Persona.ci == ci_norm).first()
    if not alumno:
        alumno = db.query(Alumno).join(Persona, Alumno.id_persona == Persona.id_persona).filter(Persona.correo == correo_norm).first()

    if not alumno:
        usuario_existente = db.query(Usuario).filter(Usuario.email == correo_norm).first()
        if usuario_existente:
            raise HTTPException(
                status_code=400,
                detail=f"Ya existe un usuario con el correo {correo_norm} pero no un alumno con ese CI",
            )
        persona_existente = db.query(Persona).filter(
            (Persona.ci == ci_norm) if ci_norm else (Persona.correo == correo_norm)
        ).first()
        if persona_existente:
            raise HTTPException(
                status_code=400,
                detail="Ya existe una persona registrada con ese CI, pero no como alumno — usá el buscador de personas",
            )
        password_inicial = ci_norm or (data.alumno.pasaporte or "").lower() or correo_norm
        usuario = Usuario(
            email=correo_norm,
            password_hash=pwd_context.hash(password_inicial),
            activo=True,
            must_change_password=True,
        )
        db.add(usuario)
        db.flush()
        rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
        if rol_alumno:
            db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=rol_alumno.id_rol))
        persona = Persona(
            ci=ci_norm,
            pasaporte=data.alumno.pasaporte,
            nombre=data.alumno.nombre,
            apellido=data.alumno.apellido,
            fecha_nacimiento=data.alumno.fecha_nacimiento,
            genero=data.alumno.genero,
            celular=data.alumno.celular,
            correo=correo_norm,
            direccion=data.alumno.direccion,
            id_usuario=usuario.id_usuario,
        )
        db.add(persona)
        db.flush()
        alumno = Alumno(id_persona=persona.id_persona, numero_registro=data.alumno.numero_registro)
        db.add(alumno)
        db.flush()
    elif data.alumno.numero_registro:
        # El alumno ya existía (se lo encontró por CI/correo) — igual que en el alta
        # normal, si viene un número de registro nuevo se actualiza sobre su perfil.
        alumno.numero_registro = data.alumno.numero_registro

    existente = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == alumno.id_alumno,
        DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
    ).first()
    if existente:
        raise HTTPException(
            status_code=400,
            detail="El alumno ya está cargado en esta edición",
        )

    nuevo = DetalleProgramaAlumno(
        id_programa_version_edicion=data.id_programa_version_edicion,
        id_alumno=alumno.id_alumno,
        id_modalidad_academica=data.id_modalidad_academica,
        id_carrera=data.id_carrera,
        numero_titulo_provision=data.numero_titulo_provision,
        descuento_aplicado=0.0,
        estado=data.estado.value,
        fecha_inscripcion=data.fecha_inscripcion or date.today(),
        carga_historica=True,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == nuevo.id_detalle_programa_alumno
        )
    ).first()


@router.get("/mis-inscripciones", response_model=list[DetalleProgramaAlumnoResponse])
def mis_inscripciones(db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == current_user.id_profile
        )
    ).all()


@router.get("/mi-inscripcion/{id}", response_model=DetalleProgramaAlumnoResponse)
def mi_inscripcion(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")
    detalle = _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id,
            DetalleProgramaAlumno.id_alumno == current_user.id_profile,
        )
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    fecha_limite = fecha_limite_entrega_fisica(detalle)
    detalle.fecha_limite_carpeta_fisica = fecha_limite
    detalle.dias_restantes_carpeta_fisica = (fecha_limite - date.today()).days if fecha_limite else None
    detalle.dias_totales_plazo_carpeta_fisica = dias_totales_entrega_fisica(detalle)
    return detalle


@router.post("/auto-inscribir", response_model=DetalleProgramaAlumnoResponse, status_code=201)
def auto_inscribir(data: AutoInscribirRequest, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")

    existente = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == current_user.id_profile,
        DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
    ).first()
    if existente:
        raise HTTPException(
            status_code=400,
            detail="Ya estás postulado a esta edición del programa"
        )

    _validar_no_inscripcion_programa(current_user.id_profile, data.id_programa_version_edicion, db)

    _verificar_historial_deuda(current_user.id_profile, None, db, bloqueo_duro=True)

    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
    ).first()
    es_incorporacion = pve and pve.estado == "en_curso"

    modalidad = db.query(ModalidadAcademica).filter(
        ModalidadAcademica.id_modalidad_academica == data.id_modalidad_academica
    ).first()
    if not modalidad:
        raise HTTPException(status_code=404, detail="Modalidad académica no encontrada")
    if modalidad.estado != "activo":
        raise HTTPException(status_code=400, detail="La modalidad académica no está activa")

    validar_modalidad_programa(data.id_modalidad_academica, data.id_programa_version_edicion, db)
    validar_carrera_modalidad(data.id_modalidad_academica, data.id_carrera, db)

    _validar_cupo(data.id_programa_version_edicion, db)

    if "numero_registro" in data.model_dump(exclude_unset=True):
        alumno_act = db.query(Alumno).filter(Alumno.id_alumno == current_user.id_profile).first()
        if alumno_act:
            alumno_act.numero_registro = data.numero_registro or None

    nombre_modalidad = (modalidad.nombre_modalidad or "").strip().lower()
    if nombre_modalidad == "educación continua":
        if not (data.numero_registro or "").strip():
            raise HTTPException(status_code=400, detail="El número de registro es obligatorio para Educación Continua")
    elif nombre_modalidad == "profesionales":
        if not (data.numero_titulo_provision or "").strip():
            raise HTTPException(status_code=400, detail="El número de título de provisión nacional es obligatorio para profesionales")

    descuento_aplicado = 0.0
    if data.id_tipo_descuento:
        td = _validar_descuento(data.id_tipo_descuento, data.id_modalidad_academica, current_user.id_profile, db)
        descuento_aplicado = td.porcentaje

    modulo_inicio_val = data.modulo_inicio if data.modulo_inicio >= 1 else 1
    id_mod, mod_orden = resolver_modulo_inicio(
        data.id_programa_version_edicion, data.id_modulo_inicio, db
    )
    if not id_mod:
        id_mod = None
        mod_orden = modulo_inicio_val

    nuevo = DetalleProgramaAlumno(
        id_programa_version_edicion=data.id_programa_version_edicion,
        id_alumno=current_user.id_profile,
        id_modalidad_academica=data.id_modalidad_academica,
        id_carrera=data.id_carrera,
        id_tipo_descuento=data.id_tipo_descuento,
        descuento_aplicado=descuento_aplicado,
        id_modulo_inicio=id_mod,
        modulo_inicio=mod_orden,
        estado="postulante",
        es_incorporacion=es_incorporacion,
        numero_titulo_provision=(data.numero_titulo_provision or "").strip() or None,
        numero_formulario_descuento=(data.numero_formulario_descuento or "").strip() or None,
        fecha_inscripcion=date.today(),
    )
    db.add(nuevo)
    db.flush()

    generar_control_documentacion(nuevo.id_detalle_programa_alumno, data.id_modalidad_academica, db)

    if data.id_tipo_descuento:
        generar_control_descuento(nuevo.id_detalle_programa_alumno, data.id_modalidad_academica, data.id_tipo_descuento, db)

    db.commit()
    db.refresh(nuevo)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == nuevo.id_detalle_programa_alumno
        )
    ).first()


@router.get("/", response_model=list[DetalleProgramaAlumnoResponse])
def listar(db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.ver"))):
    return _cargar_con_relations(db.query(DetalleProgramaAlumno)).all()


@router.get("/por-edicion/{id_edicion}", response_model=PaginatedInscripcionesResponse)
def inscripciones_por_edicion(
    id_edicion: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=500),
    estado: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_edicion
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    query = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == id_edicion
    )

    if estado:
        query = query.filter(DetalleProgramaAlumno.estado == estado)

    if search:
        like = f"%{search}%"
        query = query.join(Alumno, DetalleProgramaAlumno.id_alumno == Alumno.id_alumno).join(
            Persona, Alumno.id_persona == Persona.id_persona
        ).filter(
            Persona.nombre.ilike(like) | Persona.apellido.ilike(like)
            | Persona.ci.ilike(like) | Persona.celular.ilike(like)
            | Alumno.numero_registro.ilike(like)
        )

    total = query.count()
    pages = math.ceil(total / per_page) if total else 0
    offset = (page - 1) * per_page
    registros = query.order_by(DetalleProgramaAlumno.id_detalle_programa_alumno).offset(offset).limit(per_page).all()

    alumno_ids = {r.id_alumno for r in registros}
    modalidad_ids = {r.id_modalidad_academica for r in registros}
    carrera_ids = {r.id_carrera for r in registros if r.id_carrera}
    td_ids = {r.id_tipo_descuento for r in registros if r.id_tipo_descuento}
    reg_ids = [r.id_detalle_programa_alumno for r in registros]

    alumnos_map = {
        a.id_alumno: a
        for a in db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    } if alumno_ids else {}

    modalidades_map = {
        m.id_modalidad_academica: m
        for m in db.query(ModalidadAcademica).filter(
            ModalidadAcademica.id_modalidad_academica.in_(modalidad_ids)
        ).all()
    } if modalidad_ids else {}

    from models.carrera import Carrera
    carreras_map = {
        c.id_carrera: c
        for c in db.query(Carrera).filter(Carrera.id_carrera.in_(carrera_ids)).all()
    } if carrera_ids else {}

    td_map = {
        t.id_tipo_descuento: t
        for t in db.query(TipoDescuento).filter(TipoDescuento.id_tipo_descuento.in_(td_ids)).all()
    } if td_ids else {}

    controles_all = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno.in_(reg_ids)
    ).all() if reg_ids else []

    controles_por_detalle: dict[int, list[ControlDocumentacion]] = {}
    for c in controles_all:
        controles_por_detalle.setdefault(c.id_detalle_programa_alumno, []).append(c)

    items = []
    for reg in registros:
        alumno = alumnos_map.get(reg.id_alumno)
        modalidad = modalidades_map.get(reg.id_modalidad_academica)
        carrera = carreras_map.get(reg.id_carrera) if reg.id_carrera else None
        tipo_desc = td_map.get(reg.id_tipo_descuento) if reg.id_tipo_descuento else None
        controles = controles_por_detalle.get(reg.id_detalle_programa_alumno, [])
        docs_ok = sum(1 for c in controles if c.estado == "aceptado")

        items.append(InscripcionEdicionItem(
            id_detalle_programa_alumno=reg.id_detalle_programa_alumno,
            alumno=AlumnoBasico(
                id_alumno=alumno.id_alumno,
                nombre=alumno.nombre,
                apellido=alumno.apellido,
                ci=alumno.ci,
                numero_registro=alumno.numero_registro,
                expedido=alumno.expedido,
                correo=alumno.correo,
                celular=alumno.celular,
            ) if alumno else AlumnoBasico(id_alumno=0, nombre="N/A", apellido="", ci=None, correo=None),
            estado=reg.estado,
            modalidad=modalidad.nombre_modalidad if modalidad else "N/A",
            id_carrera=reg.id_carrera,
            carrera=carrera.nombre if carrera else None,
            descuento_aplicado=float(reg.descuento_aplicado) if reg.descuento_aplicado else 0,
            tipo_descuento=tipo_desc.nombre if tipo_desc else None,
            id_modulo_inicio=reg.id_modulo_inicio,
            modulo_inicio=reg.modulo_inicio,
            es_incorporacion=reg.es_incorporacion,
            numero_titulo_provision=reg.numero_titulo_provision,
            numero_formulario_descuento=reg.numero_formulario_descuento,
            fecha_inscripcion=str(reg.fecha_inscripcion) if reg.fecha_inscripcion else None,
            carga_historica=bool(reg.carga_historica),
            docs_completados=docs_ok,
            docs_total=len(controles),
        ))

    return PaginatedInscripcionesResponse(
        items=items, total=total, page=page, per_page=per_page, pages=pages
    )


@router.get("/{id}", response_model=DetalleProgramaAlumnoResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.ver"))):
    detalle = _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id
        )
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="No encontrado")
    return detalle


@router.patch("/{id}", response_model=DetalleProgramaAlumnoResponse)
def editar(id: int, data: DetalleProgramaAlumnoUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.editar"))):
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="No encontrado")

    antes = _campo_valores_legibles(detalle, db)
    set_explicit = data.model_fields_set
    campos_catalogo = {"id_modalidad_academica", "id_carrera", "id_tipo_descuento", "id_modulo_inicio", "modulo_inicio"}

    if campos_catalogo & set_explicit and detalle.estado not in ("postulante", "observado", "inscrito"):
        raise HTTPException(
            status_code=400,
            detail="Solo se puede corregir la inscripción mientras esté en 'postulante', "
                   "'observado' o 'inscrito' (y no haya pagos confirmados)."
        )

    modalidad_cambio = (
        "id_modalidad_academica" in set_explicit
        and data.id_modalidad_academica is not None
        and data.id_modalidad_academica != detalle.id_modalidad_academica
    )
    beca_cambio = (
        "id_tipo_descuento" in set_explicit
        and data.id_tipo_descuento != detalle.id_tipo_descuento
    )

    if (modalidad_cambio or beca_cambio):
        ya_pago = db.query(TransaccionPago).filter(
            TransaccionPago.id_detalle_programa_alumno == detalle.id_detalle_programa_alumno,
            TransaccionPago.estado == "confirmado",
        ).first()
        if ya_pago:
            raise HTTPException(
                status_code=400,
                detail="No se puede modificar la modalidad o la beca porque la inscripción ya tiene pagos registrados. "
                       "Este caso se administra manualmente."
            )

    if modalidad_cambio:
        modalidad_nueva = db.query(ModalidadAcademica).filter(
            ModalidadAcademica.id_modalidad_academica == data.id_modalidad_academica
        ).first()
        if not modalidad_nueva:
            raise HTTPException(status_code=404, detail="Modalidad académica no encontrada")
        if modalidad_nueva.estado != "activo":
            raise HTTPException(status_code=400, detail="La modalidad académica no está activa")

        validar_modalidad_programa(data.id_modalidad_academica, detalle.id_programa_version_edicion, db)
        nueva_carrera = detalle.id_carrera
        if "id_carrera" in set_explicit:
            nueva_carrera = data.id_carrera
        if nueva_carrera:
            validar_carrera_modalidad(data.id_modalidad_academica, nueva_carrera, db)
        else:
            validar_carrera_modalidad(data.id_modalidad_academica, None, db)

        nuevo_id_td = data.id_tipo_descuento if "id_tipo_descuento" in set_explicit else detalle.id_tipo_descuento
        if nuevo_id_td:
            vinculo = db.query(ModalidadTipoDescuento).filter(
                ModalidadTipoDescuento.id_modalidad_academica == data.id_modalidad_academica,
                ModalidadTipoDescuento.id_tipo_descuento == nuevo_id_td,
            ).first()
            if not vinculo:
                nombre_td = db.query(TipoDescuento).filter(
                    TipoDescuento.id_tipo_descuento == nuevo_id_td
                ).first()
                nombre = nombre_td.nombre if nombre_td else str(nuevo_id_td)
                raise HTTPException(
                    status_code=400,
                    detail=f"La beca '{nombre}' no está disponible en la modalidad "
                           f"'{modalidad_nueva.nombre_modalidad}'. Ajustá también la beca."
                )

        detalle.id_modalidad_academica = data.id_modalidad_academica

    old_id_tipo_descuento = detalle.id_tipo_descuento
    new_id_tipo_descuento = data.id_tipo_descuento if "id_tipo_descuento" in set_explicit else None

    update_data = data.model_dump(exclude_unset=True)
    update_data.pop("descuento_aplicado", None)
    update_data.pop("id_modalidad_academica", None)
    update_data.pop("motivo", None)

    if "id_modulo_inicio" in update_data and update_data["id_modulo_inicio"] is not None:
        id_mod, mod_orden = resolver_modulo_inicio(
            detalle.id_programa_version_edicion, update_data["id_modulo_inicio"], db
        )
        if id_mod:
            detalle.id_modulo_inicio = id_mod
            detalle.modulo_inicio = mod_orden
        update_data.pop("id_modulo_inicio", None)
        update_data.pop("modulo_inicio", None)
    elif "modulo_inicio" in update_data and update_data["modulo_inicio"] is not None:
        if update_data["modulo_inicio"] < 1:
            raise HTTPException(status_code=400, detail="El módulo de inicio debe ser >= 1")

    if "estado" in update_data and update_data["estado"] is not None:
        _validar_transicion_estado(detalle.estado, update_data["estado"])
        update_data["estado"] = update_data["estado"].value

    for key, value in update_data.items():
        setattr(detalle, key, value)

    if beca_cambio:
        if new_id_tipo_descuento:
            td = _validar_descuento(new_id_tipo_descuento, detalle.id_modalidad_academica, detalle.id_alumno, db)
            detalle.descuento_aplicado = float(td.porcentaje)
        else:
            detalle.descuento_aplicado = 0.0
    elif modalidad_cambio:
        if detalle.id_tipo_descuento:
            td = _validar_descuento(detalle.id_tipo_descuento, detalle.id_modalidad_academica, detalle.id_alumno, db)
            detalle.descuento_aplicado = float(td.porcentaje)
        else:
            detalle.descuento_aplicado = 0.0

    if modalidad_cambio or beca_cambio:
        if beca_cambio:
            if old_id_tipo_descuento:
                limpiar_control_descuento(detalle.id_detalle_programa_alumno, old_id_tipo_descuento, db)
            if new_id_tipo_descuento:
                generar_control_descuento(detalle.id_detalle_programa_alumno, detalle.id_modalidad_academica, new_id_tipo_descuento, db)
        elif detalle.id_tipo_descuento:
            generar_control_descuento(detalle.id_detalle_programa_alumno, detalle.id_modalidad_academica, detalle.id_tipo_descuento, db)

        generar_control_documentacion(detalle.id_detalle_programa_alumno, detalle.id_modalidad_academica, db)
        _reconciliar_requisitos(detalle.id_detalle_programa_alumno, detalle.id_modalidad_academica, detalle.id_tipo_descuento, db)

    motivo = (data.motivo or "").strip()
    despues = _campo_valores_legibles(detalle, db)
    cambios = _cambios_entre(antes, despues)
    if not cambios:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="No se detectaron cambios en la inscripción."
        )
    if not motivo:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="El motivo de la corrección es obligatorio: queda registrado en el historial para auditoría."
        )

    _registrar_modificacion(db, detalle.id_detalle_programa_alumno, cambios, motivo, current_user.id_usuario)
    db.commit()
    db.refresh(detalle)

    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id
        )
    ).first()


@router.patch("/{id}/formulario-descuento", response_model=DetalleProgramaAlumnoResponse)
def guardar_formulario_descuento(
    id: int,
    data: FormularioDescuentoUpdate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("documentos.aprobar_beca")),
):
    """Guarda el N° de Formulario de Descuento desde el control de documentación.

    Aplica a TODA inscripción (tenga o no descuento); el campo es opcional por
    lo que `None`/vacío lo limpia. No genera historial de modificación: es un
    dato de control documental, no una corrección de la inscripción (si el
    admin se equivoca, la corrección con respaldo se hace por el PATCH normal).
    """
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="No encontrado")

    detalle.numero_formulario_descuento = data.numero_formulario_descuento
    db.commit()
    db.refresh(detalle)

    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id
        )
    ).first()


def _registrar_retiro(db: Session, id_dpa: int, motivo: str | None = None, id_usuario: int | None = None) -> HistorialInscripcion:
    historial = HistorialInscripcion(
        id_detalle_origen=id_dpa,
        id_detalle_destino=id_dpa,
        id_solicitud=None,
        tipo_movimiento="retiro",
        motivo=motivo,
        id_usuario=id_usuario,
    )
    db.add(historial)
    return historial


@router.patch("/{id}/retirar", response_model=DetalleProgramaAlumnoResponse)
def retirar(id: int, data: RetirarRequest, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id,
        DetalleProgramaAlumno.id_alumno == current_user.id_profile,
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    _validar_transicion_estado(detalle.estado, "retirado")
    detalle.estado = "retirado"
    _registrar_retiro(db, id, data.motivo, current_user.id_usuario)
    db.commit()
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id
        )
    ).first()


@router.patch("/{id}/retirar-administrativo", response_model=DetalleProgramaAlumnoResponse)
def retirar_administrativo(
    id: int,
    data: RetiroAdministrativoRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.retirar_administrativo")),
):
    """Retiro administrativo (adm_director): a diferencia del autoservicio, valida su
    propio set de estados (no TRANSICIONES_ESTADO — ese dict no permite finalizado->retirado),
    anula la beca y rechaza la documentación pendiente/entregada en la misma transacción.
    También anula automáticamente cualquier orden de pago emitida y no cobrada que tuviera
    (no debería quedar una orden viva esperando cobro de alguien que ya no está). La
    redistribución de su deuda entre los alumnos activos restantes es manual, aparte
    (SCRUM-10, POST /redistribucion-deuda/)."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if detalle.estado not in ("postulante", "inscrito", "incorporado", "finalizado"):
        raise HTTPException(
            status_code=400,
            detail=f"No se puede retirar administrativamente una inscripción en estado "
                   f"'{detalle.estado}'. Solo aplica a postulante, inscrito, incorporado o finalizado."
        )

    ruta_respaldo = guardar_documento_base64(data.respaldo, media_subdir="retiros") if data.respaldo else None

    detalle.estado = "retirado"
    detalle.id_tipo_descuento = None
    detalle.descuento_aplicado = 0.0
    detalle.inscripcion_confirmada = False
    detalle.beca_confirmada = False

    db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id,
        ControlDocumentacion.estado.in_(["pendiente", "entregado"]),
    ).update({"estado": "rechazado"}, synchronize_session=False)

    orden_viva = db.query(OrdenPago).filter(
        OrdenPago.id_detalle_programa_alumno == id,
        OrdenPago.estado == "emitida",
    ).first()
    if orden_viva:
        orden_viva.estado = "anulada"
        orden_viva.motivo_anulacion = "Anulada automáticamente por retiro administrativo"
        orden_viva.anulado_por_id_usuario = current_user.id_usuario
        orden_viva.anulado_fecha = datetime.utcnow()

    historial = _registrar_retiro(db, id, data.motivo, current_user.id_usuario)
    db.flush()
    if ruta_respaldo:
        db.add(RespaldoRetiro(id_historial=historial.id_historial, ruta_archivo=ruta_respaldo))

    db.commit()
    db.refresh(detalle)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id
        )
    ).first()


TIPO_MOVIMIENTO_POR_AMBITO = {"inscripcion": "res_inscripcion", "beca": "res_beca"}


@router.post("/{id}/confirmar/{ambito}", response_model=DetalleProgramaAlumnoResponse)
def confirmar(
    id: int,
    ambito: str,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.confirmar_inscripcion_beca")),
):
    """Confirmación explícita del Director (SCRUM-8): reemplaza el auto-pase
    postulante->inscrito que existía antes. Cada ámbito (inscripción/beca) se
    confirma por separado, mirando solo los control_documentacion de ese origen."""
    if ambito not in ("inscripcion", "beca"):
        raise HTTPException(status_code=400, detail="Ámbito inválido")

    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    if ambito == "beca":
        if not detalle.id_tipo_descuento:
            raise HTTPException(status_code=400, detail="Este alumno no tiene beca asignada")
        pendientes = db.query(ControlDocumentacion).filter(
            ControlDocumentacion.id_detalle_programa_alumno == id,
            ControlDocumentacion.origen == "beca",
            ControlDocumentacion.estado != "aceptado",
        ).count()
        if pendientes:
            raise HTTPException(status_code=400, detail="Hay documentos de la beca sin aprobar")
        detalle.beca_confirmada = True
    else:
        if detalle.estado != "postulante":
            raise HTTPException(status_code=400, detail="Solo se puede proceder con la inscripción de un postulante")
        pendientes = db.query(ControlDocumentacion).filter(
            ControlDocumentacion.id_detalle_programa_alumno == id,
            ControlDocumentacion.origen == "inscripcion",
            ControlDocumentacion.estado != "aceptado",
        ).count()
        if pendientes:
            raise HTTPException(status_code=400, detail="Hay documentos de la inscripción sin aprobar")
        if detalle.id_tipo_descuento and not detalle.beca_confirmada:
            raise HTTPException(status_code=400, detail="La beca todavía no fue resuelta (aceptada o rechazada)")
        detalle.estado = "inscrito"
        detalle.inscripcion_confirmada = True
        detalle.fecha_confirmacion_inscripcion = datetime.utcnow()

    db.add(HistorialInscripcion(
        id_detalle_origen=id, id_detalle_destino=id, id_solicitud=None,
        tipo_movimiento=TIPO_MOVIMIENTO_POR_AMBITO[ambito],
        cambios={"accion": "aprobar", "ambito": ambito},
        id_usuario=current_user.id_usuario,
    ))
    db.commit()
    db.refresh(detalle)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(DetalleProgramaAlumno.id_detalle_programa_alumno == id)
    ).first()


@router.patch("/{id}/carpeta-fisica", response_model=DetalleProgramaAlumnoResponse)
def marcar_carpeta_fisica(
    id: int,
    data: CarpetaFisicaRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("documentos.revisar")),
):
    """Marca si la carpeta física del alumno llegó a la facultad (SCRUM-19) —
    cierra (o reabre, por error de carga) el plazo de entrega. No hay
    tracking digital de asistencia/entrega en el sistema fuera de este flag:
    es la única forma de que el aviso de vencimiento se apague."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    detalle.carpeta_fisica_recibida = data.recibida
    detalle.fecha_recepcion_carpeta = datetime.utcnow() if data.recibida else None
    db.commit()
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(DetalleProgramaAlumno.id_detalle_programa_alumno == id)
    ).first()


@router.patch("/{id}/rechazar-beca", response_model=DetalleProgramaAlumnoResponse)
def rechazar_beca(
    id: int,
    data: RechazarBecaRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.confirmar_inscripcion_beca")),
):
    """Rechazo definitivo solo de la beca (SCRUM-8/SCRUM-17): el alumno sigue
    activo, solo pierde el descuento. Distinto de retirar-administrativo, que
    rechaza la inscripción completa y arrastra la beca con ella."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if not detalle.id_tipo_descuento:
        raise HTTPException(status_code=400, detail="Este alumno no tiene beca asignada")
    if detalle.estado not in ("postulante", "observado"):
        raise HTTPException(
            status_code=400,
            detail="La beca solo se puede rechazar antes de confirmar la inscripción. "
            "Para un alumno ya inscrito, usá Corregir inscripción.",
        )

    detalle.id_tipo_descuento = None
    detalle.descuento_aplicado = 0.0
    detalle.beca_confirmada = False

    db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno == id,
        ControlDocumentacion.origen == "beca",
        ControlDocumentacion.estado.in_(["pendiente", "entregado"]),
    ).update({"estado": "rechazado"}, synchronize_session=False)

    db.add(HistorialInscripcion(
        id_detalle_origen=id, id_detalle_destino=id, id_solicitud=None,
        tipo_movimiento="res_beca", motivo=data.motivo,
        cambios={"accion": "rechazar", "ambito": "beca"},
        id_usuario=current_user.id_usuario,
    ))
    db.commit()
    db.refresh(detalle)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(DetalleProgramaAlumno.id_detalle_programa_alumno == id)
    ).first()


@router.patch("/{id}/reactivar-beca", response_model=DetalleProgramaAlumnoResponse)
def reactivar_beca(
    id: int,
    data: ReactivarBecaRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("becas.reactivar")),
):
    """Admin Económico reactiva una beca perdida por reprobación (SCRUM-9):
    discrecional, caso por caso, puede repetirse — vuelve a perderse sola si
    reprueba otro módulo (perder_becas_por_modulo_reprobado no distingue si
    ya fue reactivada antes)."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if not detalle.id_tipo_descuento_perdido:
        raise HTTPException(status_code=400, detail="Este alumno no tiene una beca perdida para reactivar")
    if not data.motivo.strip():
        raise HTTPException(status_code=400, detail="El motivo es obligatorio")
    if not data.respaldo.strip():
        raise HTTPException(status_code=400, detail="El comprobante es obligatorio")

    tipo_desc = db.query(TipoDescuento).filter(
        TipoDescuento.id_tipo_descuento == detalle.id_tipo_descuento_perdido
    ).first()
    if not tipo_desc or tipo_desc.estado != "activo":
        raise HTTPException(status_code=400, detail="El tipo de descuento ya no está activo")

    ruta_respaldo = guardar_documento_base64(data.respaldo, media_subdir="becas")

    detalle.id_tipo_descuento = detalle.id_tipo_descuento_perdido
    detalle.descuento_aplicado = float(tipo_desc.porcentaje)
    detalle.id_tipo_descuento_perdido = None
    detalle.beca_confirmada = True

    historial = HistorialInscripcion(
        id_detalle_origen=id, id_detalle_destino=id, id_solicitud=None,
        tipo_movimiento="beca_reactivada", motivo=data.motivo,
        cambios={"id_tipo_descuento": detalle.id_tipo_descuento},
        id_usuario=current_user.id_usuario,
    )
    db.add(historial)
    db.flush()
    db.add(RespaldoRetiro(id_historial=historial.id_historial, ruta_archivo=ruta_respaldo))
    db.commit()
    db.refresh(detalle)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(DetalleProgramaAlumno.id_detalle_programa_alumno == id)
    ).first()


@router.patch("/{id}/anular-beca", response_model=DetalleProgramaAlumnoResponse)
def anular_beca(
    id: int,
    data: AnularBecaRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("becas.anular")),
):
    """Anulación manual de la beca por abandono/falta grave (SCRUM-9): el
    alumno sigue activo en el programa, solo pierde el descuento — distinto
    de retirar-administrativo (retira la inscripción completa) y de
    rechazar-beca (SCRUM-8, solo antes de confirmar la inscripción). Misma
    mecánica que la pérdida automática por reprobación: queda guardada en
    id_tipo_descuento_perdido para poder reactivarla después si corresponde."""
    detalle = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id
    ).first()
    if not detalle:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    if not detalle.id_tipo_descuento:
        raise HTTPException(status_code=400, detail="Este alumno no tiene beca asignada")
    if not data.motivo.strip():
        raise HTTPException(status_code=400, detail="El motivo es obligatorio")
    if not data.respaldo.strip():
        raise HTTPException(status_code=400, detail="El comprobante es obligatorio")

    ruta_respaldo = guardar_documento_base64(data.respaldo, media_subdir="becas")

    perdido = detalle.id_tipo_descuento
    detalle.id_tipo_descuento_perdido = perdido
    detalle.id_tipo_descuento = None
    detalle.descuento_aplicado = 0.0
    detalle.beca_confirmada = False

    historial = HistorialInscripcion(
        id_detalle_origen=id, id_detalle_destino=id, id_solicitud=None,
        tipo_movimiento="beca_anulada", motivo=data.motivo,
        cambios={"id_tipo_descuento": perdido},
        id_usuario=current_user.id_usuario,
    )
    db.add(historial)
    db.flush()
    db.add(RespaldoRetiro(id_historial=historial.id_historial, ruta_archivo=ruta_respaldo))
    db.commit()
    db.refresh(detalle)
    return _cargar_con_relations(
        db.query(DetalleProgramaAlumno).filter(DetalleProgramaAlumno.id_detalle_programa_alumno == id)
    ).first()


@router.get("/{id}/historial-beca")
def historial_beca(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("pagos.ver")),
):
    """Historial de pérdida/anulación/reactivación de beca de UNA inscripción
    puntual, con el respaldo de anulación/reactivación si lo tiene — pensado
    para la vista de pagos (Adm Contable tiene pagos.ver pero no alumnos.ver,
    así que no puede usar /historial-movimientos/{id_alumno})."""
    movimientos = db.query(HistorialInscripcion).filter(
        (HistorialInscripcion.id_detalle_origen == id) | (HistorialInscripcion.id_detalle_destino == id),
        HistorialInscripcion.tipo_movimiento.in_(("beca_perdida", "beca_anulada", "beca_reactivada")),
    ).order_by(HistorialInscripcion.created_at.desc()).all()

    usuario_map = nombres_usuarios_batch(db, {m.id_usuario for m in movimientos if m.id_usuario})

    ids_con_respaldo = [m.id_historial for m in movimientos if m.tipo_movimiento in ("beca_anulada", "beca_reactivada")]
    respaldos = db.query(RespaldoRetiro).filter(
        RespaldoRetiro.id_historial.in_(ids_con_respaldo)
    ).all() if ids_con_respaldo else []
    respaldo_map = {r.id_historial: r.ruta_archivo for r in respaldos}

    return [
        {
            "id_historial": m.id_historial,
            "tipo_movimiento": m.tipo_movimiento,
            "motivo": m.motivo,
            "usuario": usuario_map.get(m.id_usuario),
            "comprobante_url": respaldo_map.get(m.id_historial),
            "fecha": str(m.created_at),
        }
        for m in movimientos
    ]


@router.get("/historial-movimientos/{id_alumno}")
def historial_movimientos(
    id_alumno: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver"))
):
    inscripciones = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == id_alumno,
    ).all()

    dpa_ids = [i.id_detalle_programa_alumno for i in inscripciones]
    movimientos = db.query(HistorialInscripcion).filter(
        (HistorialInscripcion.id_detalle_origen.in_(dpa_ids)) |
        (HistorialInscripcion.id_detalle_destino.in_(dpa_ids))
    ).all() if dpa_ids else []

    pve_ids = list({i.id_programa_version_edicion for i in inscripciones})
    pves = db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.programa_version)
            .joinedload(ProgramaVersion.programa)
    ).filter(
        ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids)
    ).all() if pve_ids else []
    pve_map = {p.id_programa_version_edicion: p for p in pves}

    ins_map = {}
    for i in inscripciones:
        pve = pve_map.get(i.id_programa_version_edicion)
        pv = pve.programa_version if pve else None
        prog = pv.programa if pv else None
        ins_map[i.id_detalle_programa_alumno] = {
            "id_detalle_programa_alumno": i.id_detalle_programa_alumno,
            "id_programa_version_edicion": i.id_programa_version_edicion,
            "edicion_numero": pve.edicion if pve else 0,
            "anio": pve.anio if pve else 0,
            "semestre": pve.semestre if pve else 0,
            "programa_nombre": prog.nombre_programa if prog else "N/A",
            "estado": i.estado,
            "modulo_inicio": i.modulo_inicio,
        }

    usuario_map = nombres_usuarios_batch(db, {m.id_usuario for m in movimientos if m.id_usuario})

    ids_con_respaldo = [
        m.id_historial for m in movimientos
        if m.tipo_movimiento in ("retiro", "beca_anulada", "beca_reactivada")
    ]
    respaldos = db.query(RespaldoRetiro).filter(
        RespaldoRetiro.id_historial.in_(ids_con_respaldo)
    ).all() if ids_con_respaldo else []
    respaldo_map = {r.id_historial: r.ruta_archivo for r in respaldos}

    historial_data = []
    for h in movimientos:
        historial_data.append({
            "id_historial": h.id_historial,
            "tipo_movimiento": h.tipo_movimiento,
            "id_solicitud": h.id_solicitud,
            "origen": ins_map.get(h.id_detalle_origen, {}),
            "destino": ins_map.get(h.id_detalle_destino, {}),
            "motivo": h.motivo,
            "cambios": h.cambios,
            "usuario": usuario_map.get(h.id_usuario),
            "comprobante_url": respaldo_map.get(h.id_historial),
            "fecha": str(h.created_at),
        })

    historial_data.sort(key=lambda x: x["fecha"])

    return {
        "id_alumno": id_alumno,
        "inscripciones": list(ins_map.values()),
        "movimientos": historial_data,
    }
