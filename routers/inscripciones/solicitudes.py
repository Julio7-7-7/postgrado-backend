from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func as sql_func
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.solicitud import Solicitud
from models.tipo_solicitud import TipoSolicitud
from models.solicitud_incorporacion import SolicitudIncorporacion
from models.solicitud_migracion import SolicitudMigracion
from models.documento_solicitud import DocumentoSolicitud
from models.solicitud_requisito import SolicitudRequisito
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.programa_version_edicion import ProgramaVersionEdicion
from models.programa_version import ProgramaVersion
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.alumno import Alumno
from models.requisito import Requisito
from models.historial_inscripcion import HistorialInscripcion
from models.modalidad_academica import ModalidadAcademica
from routers._utils import resolver_modulo_inicio, validar_carrera_modalidad
from schemas.solicitud import (
    SolicitudCreate,
    SolicitudAdminCreate,
    AprobarSolicitudRequest,
    SolicitudResponse,
    SolicitudConDetalle,
    SolicitudIncorporacionResponse,
    SolicitudMigracionResponse,
    DocumentoSolicitudResponse,
    ModuloPendiente,
    ModuloCoincidencia,
    DestinoRecomendado,
    DestinosRecomendadosResponse,
    CandidatoMigracion,
    CandidatoReincorporacion,
)
from schemas.auth import UserResponse
from routers._utils import (
    guardar_documento_base64, inferir_tipo_movimiento, resolver_modulo_inicio,
    nombre_usuario, nombres_usuarios_batch,
)

router = APIRouter(
    prefix="/solicitud",
    tags=["Solicitudes"],
    dependencies=[Depends(get_current_user)],
)

# "borrador" = creada pero sin todos los documentos requeridos subidos todavía
# (no aparece en la cola del Director). "pendiente" = completa, esperando
# aprobación. Ambos cuentan como "activa" para deduplicar y para permitir
# seguir gestionando documentos — solo "pendiente" habilita aprobar/rechazar.
ESTADOS_SOLICITUD_ACTIVA = ("pendiente", "borrador")


def _build_docs_response(documentos, db, *, req_names: dict | None = None, nombres_usuario: dict | None = None):
    """Sin `req_names`/`nombres_usuario` (default), consulta por su cuenta —
    el comportamiento de siempre, para una sola solicitud. Con ambos
    cargados por lote (ver _load_con_detalle), no repite consultas por
    cada solicitud de una lista."""
    if req_names is None:
        req_ids = {d.id_requisito for d in documentos}
        requisitos = db.query(Requisito).filter(
            Requisito.id_requisito.in_(req_ids)
        ).all() if req_ids else []
        req_names = {r.id_requisito: r.nombre for r in requisitos}

    return [
        DocumentoSolicitudResponse(
            id_solicitud_documento=d.id_solicitud_documento,
            id_requisito=d.id_requisito,
            nombre_requisito=req_names.get(d.id_requisito, f"Requisito #{d.id_requisito}"),
            url_documento=d.url_documento,
            estado=d.estado,
            fecha_entrega=d.fecha_entrega,
            subido_por_id_usuario=d.subido_por_id_usuario,
            subido_por=(
                nombres_usuario.get(d.subido_por_id_usuario)
                if nombres_usuario is not None
                else nombre_usuario(db, d.subido_por_id_usuario)
            ),
        )
        for d in documentos
    ]


def _crear_documentos(solicitud_id, id_tipo_solicitud, carta_url, db):
    configs = db.query(SolicitudRequisito).filter(
        SolicitudRequisito.estado == "activo",
        SolicitudRequisito.id_tipo_solicitud == id_tipo_solicitud,
    ).all()

    if not configs:
        requisito_default = db.query(Requisito).filter(Requisito.id_requisito == 6).first()
        if requisito_default:
            doc = DocumentoSolicitud(
                id_solicitud=solicitud_id,
                id_requisito=6,
                url_documento=carta_url,
                estado="pendiente",
            )
            db.add(doc)
        return

    for cfg in configs:
        url = carta_url if cfg.id_requisito == 6 else ""
        doc = DocumentoSolicitud(
            id_solicitud=solicitud_id,
            id_requisito=cfg.id_requisito,
            url_documento=url if url else "",
            estado="pendiente",
        )
        db.add(doc)


def _verificar_solicitud_completa(id_solicitud: int, db: Session) -> None:
    """Si todos los documentos requeridos ya tienen archivo, promueve la
    solicitud de 'borrador' a 'pendiente' (recién ahí la ve el Director).
    Si a una solicitud 'pendiente' le falta un documento (se quitó uno),
    la regresa a 'borrador'. No toca solicitudes ya aprobadas/rechazadas.
    Mirror de _verificar_formalizacion_automatica (contrataciones)."""
    solicitud = db.query(Solicitud).filter(Solicitud.id_solicitud == id_solicitud).first()
    if not solicitud or solicitud.estado not in ESTADOS_SOLICITUD_ACTIVA:
        return

    documentos = db.query(DocumentoSolicitud).filter(
        DocumentoSolicitud.id_solicitud == id_solicitud
    ).all()
    completa = bool(documentos) and all(d.url_documento for d in documentos)

    nuevo_estado = "pendiente" if completa else "borrador"
    if solicitud.estado != nuevo_estado:
        solicitud.estado = nuevo_estado
        db.commit()


def _raise_solicitud_duplicada(mensaje: str, id_solicitud_existente: int):
    raise HTTPException(
        status_code=400,
        detail={"mensaje": mensaje, "id_solicitud_existente": id_solicitud_existente},
    )


def _dpa_ids_ya_migrados(ids, db) -> set:
    """DPA ids que ya fueron el origen de una migración aprobada. No deben
    contar como "inscripción activa bloqueante" para una migración nueva,
    aunque su estado técnico (ej. 'inscrito') nunca se actualice tras la
    migración — el alumno puede seguir recibiendo notas ahí con normalidad
    mientras ya avanzó a otra edición."""
    if not ids:
        return set()
    return {
        row[0] for row in db.query(HistorialInscripcion.id_detalle_origen).filter(
            HistorialInscripcion.id_detalle_origen.in_(ids),
            HistorialInscripcion.tipo_movimiento == "migracion",
        ).all()
    }


def _determinar_tipo(alumno_id, id_pve_edicion, db):
    if not id_pve_edicion:
        dpa_origen = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == alumno_id,
            DetalleProgramaAlumno.estado.in_(["finalizado", "incorporado", "inscrito"]),
        ).order_by(DetalleProgramaAlumno.id_detalle_programa_alumno.desc()).first()
        if dpa_origen:
            return ("migracion", dpa_origen.id_detalle_programa_alumno)
        dpa_retirado = db.query(DetalleProgramaAlumno).join(
            ProgramaVersionEdicion,
        ).filter(
            DetalleProgramaAlumno.id_alumno == alumno_id,
            DetalleProgramaAlumno.estado == "retirado",
            ProgramaVersionEdicion.estado.notin_(["en_curso", "reprogramado"]),
        ).order_by(DetalleProgramaAlumno.id_detalle_programa_alumno.desc()).first()
        if dpa_retirado:
            return ("migracion", dpa_retirado.id_detalle_programa_alumno)
        return ("migracion", None)

    pve = db.query(ProgramaVersionEdicion).get(id_pve_edicion)
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    dpa_retirado = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == alumno_id,
        DetalleProgramaAlumno.id_programa_version_edicion == id_pve_edicion,
        DetalleProgramaAlumno.estado == "retirado",
    ).first()
    if dpa_retirado:
        return ("reincorporacion", dpa_retirado.id_detalle_programa_alumno)

    dpa_existente = db.query(DetalleProgramaAlumno).join(
        ProgramaVersionEdicion,
    ).filter(
        DetalleProgramaAlumno.id_alumno == alumno_id,
        ProgramaVersionEdicion.id_programa_version == pve.id_programa_version,
        DetalleProgramaAlumno.id_programa_version_edicion != id_pve_edicion,
        DetalleProgramaAlumno.estado != "retirado",
    ).first()
    if dpa_existente:
        return ("migracion", dpa_existente.id_detalle_programa_alumno)

    return ("incorporacion", None)


def _pve_from_solicitud(solicitud):
    pve_id = None
    if solicitud.incorporacion:
        pve_id = solicitud.incorporacion.id_programa_version_edicion
    elif solicitud.migracion:
        pve_id = solicitud.migracion.id_edicion_destino
    return pve_id


def _load_con_detalle(solicitudes, db):
    pve_ids = set()
    dpa_ids = set()
    alumno_ids = set()

    for s in solicitudes:
        if s.incorporacion:
            pve_ids.add(s.incorporacion.id_programa_version_edicion)
        if s.migracion:
            pve_ids.add(s.migracion.id_edicion_destino)
        if s.id_detalle_origen:
            dpa_ids.add(s.id_detalle_origen)
        alumno_ids.add(s.id_alumno)

    dpas = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno.in_(dpa_ids)
    ).all() if dpa_ids else []
    dpa_map = {d.id_detalle_programa_alumno: d for d in dpas}

    for d in dpas:
        pve_ids.add(d.id_programa_version_edicion)

    pves = db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa)
    ).filter(
        ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids)
    ).all() if pve_ids else []
    pve_map = {p.id_programa_version_edicion: p for p in pves}

    alumnos_map = {
        a.id_alumno: a
        for a in db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    } if alumno_ids else {}

    tipo_ids = {s.id_tipo_solicitud for s in solicitudes}
    tipo_codigo_map = {
        t.id_tipo_solicitud: t.codigo
        for t in db.query(TipoSolicitud).filter(TipoSolicitud.id_tipo_solicitud.in_(tipo_ids)).all()
    } if tipo_ids else {}

    todos_documentos = [d for s in solicitudes for d in s.documentos]
    req_ids = {d.id_requisito for d in todos_documentos}
    req_names = {
        r.id_requisito: r.nombre
        for r in db.query(Requisito).filter(Requisito.id_requisito.in_(req_ids)).all()
    } if req_ids else {}

    usuario_ids = {s.creado_por_id_usuario for s in solicitudes if s.creado_por_id_usuario}
    usuario_ids |= {s.revisado_por_id_usuario for s in solicitudes if s.revisado_por_id_usuario}
    usuario_ids |= {d.subido_por_id_usuario for d in todos_documentos if d.subido_por_id_usuario}
    nombres_usuario = nombres_usuarios_batch(db, usuario_ids)

    items = []
    for s in solicitudes:
        dpa = dpa_map.get(s.id_detalle_origen) if s.id_detalle_origen else None
        alumno = alumnos_map.get(s.id_alumno)
        pve_id = _pve_from_solicitud(s)
        if not pve_id and dpa:
            pve_id = dpa.id_programa_version_edicion
        pve = pve_map.get(pve_id) if pve_id else None
        pv = pve.programa_version if pve else None
        prog = pv.programa if pv else None

        docs_total = len(s.documentos)
        docs_completados = sum(1 for d in s.documentos if d.url_documento)

        items.append(SolicitudConDetalle(
            id_solicitud=s.id_solicitud,
            id_tipo_solicitud=s.id_tipo_solicitud,
            tipo_codigo=tipo_codigo_map.get(s.id_tipo_solicitud, ""),
            id_alumno=s.id_alumno,
            alumno_nombre=alumno.nombre if alumno else None,
            alumno_apellido=alumno.apellido if alumno else None,
            alumno_ci=alumno.ci if alumno else None,
            estado=s.estado,
            motivo=s.motivo,
            motivo_rechazo=s.motivo_rechazo,
            id_detalle_origen=s.id_detalle_origen,
            edicion_numero=pve.edicion if pve else None,
            edicion_anio=pve.anio if pve else None,
            edicion_semestre=pve.semestre if pve else None,
            programa_nombre=prog.nombre_programa if prog else None,
            dpa_estado=dpa.estado if dpa else None,
            dpa_modulo_inicio=dpa.modulo_inicio if dpa else None,
            dpa_id_modulo_inicio=dpa.id_modulo_inicio if dpa else None,
            creado_por_id_usuario=s.creado_por_id_usuario,
            creado_por=nombres_usuario.get(s.creado_por_id_usuario),
            revisado_por_id_usuario=s.revisado_por_id_usuario,
            revisado_por=nombres_usuario.get(s.revisado_por_id_usuario),
            fecha_revision=s.fecha_revision,
            created_at=s.created_at,
            docs_completados=docs_completados,
            docs_total=docs_total,
            documentos=_build_docs_response(s.documentos, db, req_names=req_names, nombres_usuario=nombres_usuario),
            incorporacion=SolicitudIncorporacionResponse.model_validate(s.incorporacion) if s.incorporacion else None,
            migracion=SolicitudMigracionResponse.model_validate(s.migracion) if s.migracion else None,
        ))

    return items


def _solicitud_a_response(solicitud: Solicitud, tipo_codigo: str, db: Session) -> SolicitudResponse:
    return SolicitudResponse(
        id_solicitud=solicitud.id_solicitud,
        id_tipo_solicitud=solicitud.id_tipo_solicitud,
        tipo_codigo=tipo_codigo,
        id_alumno=solicitud.id_alumno,
        id_detalle_origen=solicitud.id_detalle_origen,
        estado=solicitud.estado,
        motivo=solicitud.motivo,
        motivo_rechazo=solicitud.motivo_rechazo,
        created_at=solicitud.created_at,
        updated_at=solicitud.updated_at,
        docs_completados=sum(1 for d in solicitud.documentos if d.url_documento),
        docs_total=len(solicitud.documentos),
        documentos=_build_docs_response(solicitud.documentos, db),
        incorporacion=SolicitudIncorporacionResponse.model_validate(solicitud.incorporacion) if solicitud.incorporacion else None,
        migracion=SolicitudMigracionResponse.model_validate(solicitud.migracion) if solicitud.migracion else None,
    )


def _crear_solicitud_interna(
    alumno_id: int, data: SolicitudCreate, db: Session, permitir_no_en_curso: bool = False
) -> tuple[Solicitud, str]:
    """Núcleo de la creación de Solicitud, sin asumir current_user — lo usan
    tanto el endpoint autenticado (/solicitar) como la postulación pública
    (routers/auth/postulacion.py), que todavía no tiene Usuario en ese punto.

    permitir_no_en_curso: la postulación pública usa SIEMPRE este camino
    (Solicitud + revisión de documentos), incluso para una edición que
    todavía no arrancó — el alumno autenticado para ese caso tiene el atajo
    de auto-inscribir (sin esta revisión), pero un postulante público nunca
    debe tener ese atajo: todo postulante público pasa por revisión."""
    tipo_codigo, id_origen = _determinar_tipo(alumno_id, data.id_programa_version_edicion, db)

    tipo = db.query(TipoSolicitud).filter(TipoSolicitud.codigo == tipo_codigo).first()
    if not tipo:
        raise HTTPException(status_code=400, detail=f"Tipo de solicitud inválido: {tipo_codigo}")

    if tipo_codigo == "incorporacion":
        pve = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
        ).first()
        if not pve:
            raise HTTPException(status_code=404, detail="Edición no encontrada")
        estados_validos = ("en_curso", "programado", "reprogramado") if permitir_no_en_curso else ("en_curso",)
        if pve.estado not in estados_validos:
            raise HTTPException(
                status_code=400,
                detail="La solicitud de incorporación solo está disponible para ediciones en curso"
                if not permitir_no_en_curso else
                "Esta edición ya no admite nuevas postulaciones"
            )
        if not data.id_modalidad_academica:
            raise HTTPException(status_code=400, detail="Se requiere modalidad académica")
        validar_carrera_modalidad(data.id_modalidad_academica, data.id_carrera, db)

        pv = pve.programa_version
        inscripcion_activa = db.query(DetalleProgramaAlumno).join(
            ProgramaVersionEdicion,
        ).filter(
            DetalleProgramaAlumno.id_alumno == alumno_id,
            ProgramaVersionEdicion.id_programa_version == pv.id_programa_version,
            DetalleProgramaAlumno.estado.in_({"postulante", "observado", "inscrito"}),
            ProgramaVersionEdicion.id_programa_version_edicion != data.id_programa_version_edicion,
        ).first()
        if inscripcion_activa:
            raise HTTPException(
                status_code=400,
                detail="Ya tenés una inscripción activa en otra edición de este programa"
            )

        activa = db.query(Solicitud).join(TipoSolicitud).join(
            SolicitudIncorporacion
        ).filter(
            Solicitud.id_alumno == alumno_id,
            TipoSolicitud.codigo == "incorporacion",
            Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
            SolicitudIncorporacion.id_programa_version_edicion == data.id_programa_version_edicion,
        ).first()
        if activa:
            _raise_solicitud_duplicada(
                "Ya tenés una solicitud de incorporación en curso para esta edición",
                activa.id_solicitud,
            )

    elif tipo_codigo == "migracion":
        activa = db.query(Solicitud).join(TipoSolicitud).filter(
            Solicitud.id_alumno == alumno_id,
            TipoSolicitud.codigo == "migracion",
            Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
        ).first()
        if activa:
            _raise_solicitud_duplicada(
                "Ya tenés una solicitud de migración en curso",
                activa.id_solicitud,
            )

        activas = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == alumno_id,
            DetalleProgramaAlumno.estado.in_({"postulante", "observado", "inscrito"}),
        ).all()
        ya_migradas = _dpa_ids_ya_migrados(
            [a.id_detalle_programa_alumno for a in activas], db
        )
        # No cuentan como bloqueantes: la propia inscripción de origen de ESTA
        # migración (recién se está migrando de ahí, todavía no hay historial),
        # ni las que ya migraron antes (quedaron "inscrito" mientras terminan
        # de recibir notas, pero ya no son la línea activa del alumno).
        if any(
            a.id_detalle_programa_alumno != id_origen and a.id_detalle_programa_alumno not in ya_migradas
            for a in activas
        ):
            raise HTTPException(
                status_code=400,
                detail="Tenés una inscripción activa en otra edición. Retirate o esperá a que termine."
            )

    elif tipo_codigo == "reincorporacion":
        if not id_origen:
            raise HTTPException(status_code=400, detail="No se encontró inscripción para reincorporar")

        dpa = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id_origen,
            DetalleProgramaAlumno.id_alumno == alumno_id,
            DetalleProgramaAlumno.estado == "retirado",
        ).first()
        if not dpa:
            raise HTTPException(status_code=400, detail="La inscripción no está en estado retirado")

        pve = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version_edicion == dpa.id_programa_version_edicion
        ).first()
        if not pve or pve.estado not in ("en_curso", "reprogramado"):
            raise HTTPException(
                status_code=400,
                detail="La edición ya no está activa. Solicitá migración en su lugar."
            )

        activa = db.query(Solicitud).join(TipoSolicitud).filter(
            Solicitud.id_detalle_origen == id_origen,
            TipoSolicitud.codigo == "reincorporacion",
            Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
        ).first()
        if activa:
            _raise_solicitud_duplicada(
                "Ya tenés una solicitud de reincorporación en curso para esta inscripción",
                activa.id_solicitud,
            )

    carta_url = guardar_documento_base64(data.url_documento, "solicitudes") if data.url_documento else ""

    if "numero_registro" in data.model_dump(exclude_unset=True):
        alumno_act = db.query(Alumno).filter(Alumno.id_alumno == alumno_id).first()
        if alumno_act:
            alumno_act.numero_registro = data.numero_registro or None

    solicitud = Solicitud(
        id_tipo_solicitud=tipo.id_tipo_solicitud,
        id_alumno=alumno_id,
        id_detalle_origen=id_origen,
        estado="borrador",
        motivo=data.motivo,
    )
    db.add(solicitud)
    db.flush()

    if tipo_codigo == "incorporacion":
        incorporacion = SolicitudIncorporacion(
            id_solicitud=solicitud.id_solicitud,
            id_programa_version_edicion=data.id_programa_version_edicion,
            id_modalidad_academica=data.id_modalidad_academica,
            id_carrera=data.id_carrera,
            id_tipo_descuento=data.id_tipo_descuento,
        )
        db.add(incorporacion)

    _crear_documentos(solicitud.id_solicitud, tipo.id_tipo_solicitud, carta_url, db)
    db.commit()
    _verificar_solicitud_completa(solicitud.id_solicitud, db)
    db.refresh(solicitud)

    return solicitud, tipo_codigo


@router.post("/solicitar", response_model=SolicitudResponse, status_code=201)
def solicitar(
    data: SolicitudCreate = Body(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")

    solicitud_rechazada = db.query(Solicitud).filter(
        Solicitud.id_alumno == current_user.id_profile,
        Solicitud.estado == "rechazado",
    ).first()
    dpa_ids_alumno = [
        d[0] for d in db.query(DetalleProgramaAlumno.id_detalle_programa_alumno).filter(
            DetalleProgramaAlumno.id_alumno == current_user.id_profile
        ).all()
    ]
    retiro_administrativo = db.query(HistorialInscripcion).filter(
        HistorialInscripcion.id_detalle_origen.in_(dpa_ids_alumno),
        HistorialInscripcion.tipo_movimiento == "retiro",
        HistorialInscripcion.id_usuario.isnot(None),
        HistorialInscripcion.id_usuario != current_user.id_usuario,
    ).first() if dpa_ids_alumno else None
    if solicitud_rechazada or retiro_administrativo:
        raise HTTPException(status_code=400, detail=(
            "Tenés una solicitud rechazada por administración. "
            "Contactá a la institución para gestionar una nueva solicitud."
        ))

    solicitud, tipo_codigo = _crear_solicitud_interna(current_user.id_profile, data, db)
    return _solicitud_a_response(solicitud, tipo_codigo, db)


@router.post("/crear-admin", response_model=SolicitudConDetalle, status_code=201)
def crear_admin(
    data: SolicitudAdminCreate = Body(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.editar")),
):
    """Réplica, iniciada por el admin en nombre del alumno, de lo que ya hace
    /solicitud/solicitar (self-service). Usa la misma _determinar_tipo() para
    clasificar el trámite como incorporación/migración/reincorporación —
    nunca se auto-aprueba: siempre queda pendiente para el Director."""
    from routers.inscripciones.detalle_alumno import (
        validar_modalidad_programa,
        _validar_no_inscripcion_programa,
        _validar_cupo,
        _validar_descuento,
        generar_control_documentacion,
        generar_control_descuento,
    )

    alumno = db.query(Alumno).filter(Alumno.id_alumno == data.id_alumno).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="Alumno no encontrado")

    if "numero_registro" in data.model_dump(exclude_unset=True):
        alumno.numero_registro = data.numero_registro or None

    tipo_codigo, id_origen = _determinar_tipo(data.id_alumno, data.id_programa_version_edicion, db)

    if tipo_codigo == "migracion":
        activa = db.query(Solicitud).join(TipoSolicitud).filter(
            Solicitud.id_alumno == data.id_alumno,
            TipoSolicitud.codigo == "migracion",
            Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
        ).first()
        if activa:
            _raise_solicitud_duplicada(
                "El alumno ya tiene una solicitud de migración en curso",
                activa.id_solicitud,
            )

        activas = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == data.id_alumno,
            DetalleProgramaAlumno.estado.in_({"postulante", "observado", "inscrito"}),
        ).all()
        ya_migradas = _dpa_ids_ya_migrados(
            [a.id_detalle_programa_alumno for a in activas], db
        )
        if any(
            a.id_detalle_programa_alumno != id_origen and a.id_detalle_programa_alumno not in ya_migradas
            for a in activas
        ):
            raise HTTPException(
                status_code=400,
                detail="El alumno tiene una inscripción activa en otra edición. Retiralo o esperá a que termine."
            )

        tipo = db.query(TipoSolicitud).filter(TipoSolicitud.codigo == "migracion").first()
        if not tipo:
            raise HTTPException(status_code=400, detail="Tipo de solicitud 'migracion' no encontrado en el sistema")

        solicitud = Solicitud(
            id_tipo_solicitud=tipo.id_tipo_solicitud,
            id_alumno=data.id_alumno,
            id_detalle_origen=id_origen,
            estado="borrador",
            motivo=data.motivo or "Migración iniciada desde administración",
            creado_por_id_usuario=current_user.id_usuario,
        )
        db.add(solicitud)
        db.flush()
        _crear_documentos(solicitud.id_solicitud, tipo.id_tipo_solicitud, "", db)
        db.commit()
        _verificar_solicitud_completa(solicitud.id_solicitud, db)
        db.refresh(solicitud)

        return SolicitudConDetalle(
            tipo_creacion="solicitud",
            id_solicitud=solicitud.id_solicitud,
            id_tipo_solicitud=solicitud.id_tipo_solicitud,
            tipo_codigo="migracion",
            id_alumno=solicitud.id_alumno,
            id_detalle_origen=solicitud.id_detalle_origen,
            estado=solicitud.estado,
            motivo=solicitud.motivo,
            motivo_rechazo=solicitud.motivo_rechazo,
            created_at=solicitud.created_at,
            updated_at=solicitud.updated_at,
            documentos=_build_docs_response(solicitud.documentos, db),
            incorporacion=None,
            migracion=None,
            alumno_nombre=alumno.nombre,
            alumno_apellido=alumno.apellido,
            alumno_ci=alumno.ci,
            creado_por_id_usuario=solicitud.creado_por_id_usuario,
            creado_por=nombre_usuario(db, solicitud.creado_por_id_usuario),
        )

    if tipo_codigo == "reincorporacion":
        if not id_origen:
            raise HTTPException(status_code=400, detail="No se encontró inscripción para reincorporar")

        dpa = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == id_origen,
            DetalleProgramaAlumno.id_alumno == data.id_alumno,
            DetalleProgramaAlumno.estado == "retirado",
        ).first()
        if not dpa:
            raise HTTPException(status_code=400, detail="La inscripción no está en estado retirado")

        pve_origen = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version_edicion == dpa.id_programa_version_edicion
        ).first()
        if not pve_origen or pve_origen.estado not in ("en_curso", "reprogramado"):
            raise HTTPException(
                status_code=400,
                detail="La edición ya no está activa. Corresponde una migración en su lugar."
            )

        activa = db.query(Solicitud).join(TipoSolicitud).filter(
            Solicitud.id_detalle_origen == id_origen,
            TipoSolicitud.codigo == "reincorporacion",
            Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
        ).first()
        if activa:
            _raise_solicitud_duplicada(
                "Ya existe una solicitud de reincorporación en curso para esta inscripción",
                activa.id_solicitud,
            )

        tipo = db.query(TipoSolicitud).filter(TipoSolicitud.codigo == "reincorporacion").first()
        if not tipo:
            raise HTTPException(status_code=400, detail="Tipo de solicitud 'reincorporacion' no encontrado en el sistema")

        solicitud = Solicitud(
            id_tipo_solicitud=tipo.id_tipo_solicitud,
            id_alumno=data.id_alumno,
            id_detalle_origen=id_origen,
            estado="borrador",
            motivo=data.motivo or "Reincorporación iniciada desde administración",
            creado_por_id_usuario=current_user.id_usuario,
        )
        db.add(solicitud)
        db.flush()
        _crear_documentos(solicitud.id_solicitud, tipo.id_tipo_solicitud, "", db)
        db.commit()
        _verificar_solicitud_completa(solicitud.id_solicitud, db)
        db.refresh(solicitud)

        return SolicitudConDetalle(
            tipo_creacion="solicitud",
            id_solicitud=solicitud.id_solicitud,
            id_tipo_solicitud=solicitud.id_tipo_solicitud,
            tipo_codigo="reincorporacion",
            id_alumno=solicitud.id_alumno,
            id_detalle_origen=solicitud.id_detalle_origen,
            estado=solicitud.estado,
            motivo=solicitud.motivo,
            motivo_rechazo=solicitud.motivo_rechazo,
            created_at=solicitud.created_at,
            updated_at=solicitud.updated_at,
            documentos=_build_docs_response(solicitud.documentos, db),
            incorporacion=None,
            migracion=None,
            alumno_nombre=alumno.nombre,
            alumno_apellido=alumno.apellido,
            alumno_ci=alumno.ci,
            creado_por_id_usuario=solicitud.creado_por_id_usuario,
            creado_por=nombre_usuario(db, solicitud.creado_por_id_usuario),
        )

    # tipo_codigo == "incorporacion"
    if not data.id_programa_version_edicion:
        raise HTTPException(status_code=400, detail="Se requiere una edición para una incorporación")
    if not data.id_modalidad_academica:
        raise HTTPException(status_code=400, detail="Se requiere modalidad académica")

    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")
    if pve.estado not in ("programado", "en_curso"):
        raise HTTPException(
            status_code=400,
            detail="La inscripción desde admin solo está disponible para ediciones programadas o en curso"
        )

    validar_modalidad_programa(data.id_modalidad_academica, data.id_programa_version_edicion, db)
    validar_carrera_modalidad(data.id_modalidad_academica, data.id_carrera, db)

    es_en_curso = pve.estado == "en_curso"

    if not es_en_curso:
        existente = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == data.id_alumno,
            DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe una inscripción de este alumno en esta edición")

        _validar_no_inscripcion_programa(data.id_alumno, data.id_programa_version_edicion, db)
        _validar_cupo(data.id_programa_version_edicion, db)

        descuento_aplicado = 0.0
        if data.id_tipo_descuento:
            td = _validar_descuento(data.id_tipo_descuento, data.id_modalidad_academica, data.id_alumno, db)
            descuento_aplicado = td.porcentaje

        id_mod, mod_orden = resolver_modulo_inicio(
            data.id_programa_version_edicion, data.id_modulo_inicio, db
        )
        if not id_mod:
            id_mod = None
            mod_orden = 1

        from routers.inscripciones.detalle_alumno import _verificar_historial_deuda
        historial_deuda = _verificar_historial_deuda(data.id_alumno, data.justificacion_deuda, db)

        nuevo = DetalleProgramaAlumno(
            id_programa_version_edicion=data.id_programa_version_edicion,
            id_alumno=data.id_alumno,
            id_modalidad_academica=data.id_modalidad_academica,
            id_carrera=data.id_carrera,
            id_tipo_descuento=data.id_tipo_descuento,
            descuento_aplicado=descuento_aplicado,
            id_modulo_inicio=id_mod,
            modulo_inicio=mod_orden,
            estado="postulante",
            es_incorporacion=False,
            fecha_inscripcion=date.today(),
        )
        db.add(nuevo)
        db.flush()

        generar_control_documentacion(nuevo.id_detalle_programa_alumno, data.id_modalidad_academica, db)
        if data.id_tipo_descuento:
            generar_control_descuento(nuevo.id_detalle_programa_alumno, data.id_modalidad_academica, data.id_tipo_descuento, db)

        if historial_deuda:
            db.add(HistorialInscripcion(
                id_detalle_origen=nuevo.id_detalle_programa_alumno,
                id_detalle_destino=nuevo.id_detalle_programa_alumno,
                tipo_movimiento="alerta_deuda_omitida",
                motivo=data.justificacion_deuda.strip(),
                cambios={"inscripciones_con_deuda": historial_deuda["inscripciones_con_deuda"]},
                id_usuario=current_user.id_usuario,
            ))

        db.commit()
        db.refresh(nuevo)

        return SolicitudConDetalle(
            tipo_creacion="directa",
            id_solicitud=None,
            id_tipo_solicitud=0,
            tipo_codigo="inscripcion",
            id_alumno=data.id_alumno,
            estado="postulante",
            motivo="Inscripción directa desde administración",
            created_at=nuevo.created_at,
            documentos=[],
            alumno_nombre=alumno.nombre,
            alumno_apellido=alumno.apellido,
            alumno_ci=alumno.ci,
            id_detalle_programa_alumno=nuevo.id_detalle_programa_alumno,
        )

    existente_misma_edicion = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno == data.id_alumno,
        DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
    ).first()
    if existente_misma_edicion:
        raise HTTPException(status_code=400, detail="El alumno ya tiene una inscripción en esta edición")

    activa = db.query(Solicitud).join(TipoSolicitud).join(
        SolicitudIncorporacion
    ).filter(
        Solicitud.id_alumno == data.id_alumno,
        TipoSolicitud.codigo == "incorporacion",
        Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
        SolicitudIncorporacion.id_programa_version_edicion == data.id_programa_version_edicion,
    ).first()
    if activa:
        _raise_solicitud_duplicada(
            "El alumno ya tiene una solicitud de incorporación en curso para esta edición",
            activa.id_solicitud,
        )

    tipo = db.query(TipoSolicitud).filter(TipoSolicitud.codigo == "incorporacion").first()
    if not tipo:
        raise HTTPException(status_code=400, detail="Tipo de solicitud 'incorporacion' no encontrado en el sistema")

    solicitud = Solicitud(
        id_tipo_solicitud=tipo.id_tipo_solicitud,
        id_alumno=data.id_alumno,
        estado="borrador",
        motivo=data.motivo or "Incorporación directa desde administración",
        creado_por_id_usuario=current_user.id_usuario,
    )
    db.add(solicitud)
    db.flush()

    incorporacion = SolicitudIncorporacion(
        id_solicitud=solicitud.id_solicitud,
        id_programa_version_edicion=data.id_programa_version_edicion,
        id_modalidad_academica=data.id_modalidad_academica,
        id_carrera=data.id_carrera,
        id_tipo_descuento=data.id_tipo_descuento,
    )
    db.add(incorporacion)
    db.flush()

    _crear_documentos(solicitud.id_solicitud, tipo.id_tipo_solicitud, "", db)

    db.commit()
    _verificar_solicitud_completa(solicitud.id_solicitud, db)
    db.refresh(solicitud)

    return SolicitudConDetalle(
        tipo_creacion="solicitud",
        id_solicitud=solicitud.id_solicitud,
        id_tipo_solicitud=solicitud.id_tipo_solicitud,
        tipo_codigo="incorporacion",
        id_alumno=solicitud.id_alumno,
        id_detalle_origen=solicitud.id_detalle_origen,
        estado=solicitud.estado,
        motivo=solicitud.motivo,
        motivo_rechazo=solicitud.motivo_rechazo,
        created_at=solicitud.created_at,
        updated_at=solicitud.updated_at,
        documentos=_build_docs_response(solicitud.documentos, db),
        incorporacion=SolicitudIncorporacionResponse.model_validate(solicitud.incorporacion) if solicitud.incorporacion else None,
        migracion=None,
        alumno_nombre=alumno.nombre,
        alumno_apellido=alumno.apellido,
        alumno_ci=alumno.ci,
        creado_por_id_usuario=solicitud.creado_por_id_usuario,
        creado_por=nombre_usuario(db, solicitud.creado_por_id_usuario),
    )


@router.get("/candidatos-migracion", response_model=list[CandidatoMigracion])
def candidatos_migracion(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.editar")),
):
    # "inscrito" también es un origen válido de migración (igual que ya
    # contempla _determinar_tipo): cubre al alumno que sigue activo de verdad
    # en la edición de origen (ej. terminando su último módulo pendiente) y
    # necesita empezar la migración ya, para no perder cupo en la edición
    # destino, antes de que la de origen termine.
    finalizados_o_incorporados = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.estado.in_(["finalizado", "incorporado", "inscrito"])
    ).all()

    # Retirado de una edición donde ya no corresponde reincorporación (no está
    # en_curso/reprogramado) — le queda migración como único camino.
    retirados_no_reincorporables = db.query(DetalleProgramaAlumno).join(
        ProgramaVersionEdicion,
    ).filter(
        DetalleProgramaAlumno.estado == "retirado",
        ProgramaVersionEdicion.estado.notin_(["en_curso", "reprogramado"]),
    ).all()

    candidatos_dpa = finalizados_o_incorporados + retirados_no_reincorporables
    if not candidatos_dpa:
        return []

    # Un candidato por alumno: el mismo DPA que _determinar_tipo elegiría
    # (rama sin edición destino) como origen de la migración.
    por_alumno: dict[int, DetalleProgramaAlumno] = {}
    for dpa in candidatos_dpa:
        actual = por_alumno.get(dpa.id_alumno)
        if not actual or dpa.id_detalle_programa_alumno > actual.id_detalle_programa_alumno:
            por_alumno[dpa.id_alumno] = dpa

    alumno_ids = list(por_alumno.keys())

    # Mismo criterio de bloqueo que /solicitud/solicitar: si tiene OTRA
    # inscripción activa (además de la que es origen de esta migración, y
    # descontando las que ya migraron de ahí), no puede iniciar migración.
    activas_rows = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_alumno.in_(alumno_ids),
        DetalleProgramaAlumno.estado.in_(["postulante", "observado", "inscrito"]),
    ).all()
    ya_migradas = _dpa_ids_ya_migrados(
        [a.id_detalle_programa_alumno for a in activas_rows], db
    )
    con_activa = set()
    for a in activas_rows:
        origen_candidato = por_alumno.get(a.id_alumno)
        es_el_propio_origen = origen_candidato and origen_candidato.id_detalle_programa_alumno == a.id_detalle_programa_alumno
        if a.id_detalle_programa_alumno in ya_migradas or es_el_propio_origen:
            continue
        con_activa.add(a.id_alumno)

    solicitudes_en_curso = db.query(Solicitud).join(TipoSolicitud).options(
        joinedload(Solicitud.documentos)
    ).filter(
        Solicitud.id_alumno.in_(alumno_ids),
        TipoSolicitud.codigo == "migracion",
        Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
    ).all()
    en_curso_map = {s.id_alumno: s for s in solicitudes_en_curso}

    pve_ids = {dpa.id_programa_version_edicion for dpa in por_alumno.values()}
    pves = db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa)
    ).filter(ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids)).all() if pve_ids else []
    pve_map = {p.id_programa_version_edicion: p for p in pves}

    alumnos = db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    alumno_map = {a.id_alumno: a for a in alumnos}

    from models.nota import Nota
    from models.modulo import Modulo
    from schemas.enums import clasificar_nota

    dpa_ids_notas = [dpa.id_detalle_programa_alumno for dpa in por_alumno.values()]
    notas_todas = db.query(Nota).filter(
        Nota.id_detalle_programa_alumno.in_(dpa_ids_notas)
    ).all() if dpa_ids_notas else []
    dpm_ids = {n.id_detalle_programa_modulo for n in notas_todas}
    dpms = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo.in_(dpm_ids)
    ).all() if dpm_ids else []
    dpm_map = {d.id_detalle_programa_modulo: d for d in dpms}
    modulo_ids = {d.id_modulo for d in dpms}
    modulos_map = {
        m.id_modulo: m
        for m in db.query(Modulo).filter(Modulo.id_modulo.in_(modulo_ids)).all()
    } if modulo_ids else {}

    notas_por_dpa: dict[int, list[dict]] = {}
    for n in notas_todas:
        dpm = dpm_map.get(n.id_detalle_programa_modulo)
        if not dpm:
            continue
        mod = modulos_map.get(dpm.id_modulo)
        nota_val = float(n.nota)
        notas_por_dpa.setdefault(n.id_detalle_programa_alumno, []).append({
            "modulo_nombre": mod.nombre_modulo if mod else f"Módulo #{dpm.id_modulo}",
            "modulo_orden": dpm.orden,
            "nota": nota_val,
            "calificacion": clasificar_nota(nota_val).value,
        })
    for lista in notas_por_dpa.values():
        lista.sort(key=lambda x: x["modulo_orden"])

    resultado = []
    for alumno_id, dpa in por_alumno.items():
        if alumno_id in con_activa:
            continue
        solicitud_en_curso = en_curso_map.get(alumno_id)
        alumno = alumno_map.get(alumno_id)
        pve = pve_map.get(dpa.id_programa_version_edicion)
        pv = pve.programa_version if pve else None
        resultado.append(CandidatoMigracion(
            id_alumno=alumno_id,
            alumno_nombre=alumno.nombre if alumno else None,
            alumno_apellido=alumno.apellido if alumno else None,
            alumno_ci=alumno.ci if alumno else None,
            alumno_numero_registro=alumno.numero_registro if alumno else None,
            id_detalle_programa_alumno=dpa.id_detalle_programa_alumno,
            id_programa_version_edicion=dpa.id_programa_version_edicion,
            dpa_estado=dpa.estado,
            id_solicitud_en_curso=solicitud_en_curso.id_solicitud if solicitud_en_curso else None,
            estado_solicitud_en_curso=solicitud_en_curso.estado if solicitud_en_curso else None,
            docs_completados=sum(1 for d in solicitud_en_curso.documentos if d.url_documento) if solicitud_en_curso else 0,
            docs_total=len(solicitud_en_curso.documentos) if solicitud_en_curso else 0,
            programa_nombre=pv.programa.nombre_programa if pv else None,
            foto=pv.foto or (pv.programa.foto if pv else None),
            edicion_numero=pve.edicion if pve else None,
            edicion_anio=pve.anio if pve else None,
            edicion_semestre=pve.semestre if pve else None,
            edicion_estado=pve.estado if pve else "",
            notas=notas_por_dpa.get(dpa.id_detalle_programa_alumno, []),
        ))

    resultado.sort(key=lambda r: (r.alumno_apellido or "", r.alumno_nombre or ""))
    return resultado


@router.get("/candidatos-reincorporacion", response_model=list[CandidatoReincorporacion])
def candidatos_reincorporacion(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.editar")),
):
    dpas = db.query(DetalleProgramaAlumno).join(
        ProgramaVersionEdicion,
    ).filter(
        DetalleProgramaAlumno.estado == "retirado",
        # Coincide con la validación real de creación (solo en_curso/reprogramado
        # admiten reincorporación; una edición "programado" corresponde a migración).
        ProgramaVersionEdicion.estado.in_(["en_curso", "reprogramado"]),
    ).all()
    if not dpas:
        return []

    dpa_ids = [d.id_detalle_programa_alumno for d in dpas]
    solicitudes_en_curso = db.query(Solicitud).join(TipoSolicitud).options(
        joinedload(Solicitud.documentos)
    ).filter(
        Solicitud.id_detalle_origen.in_(dpa_ids),
        TipoSolicitud.codigo == "reincorporacion",
        Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
    ).all()
    en_curso_map = {s.id_detalle_origen: s for s in solicitudes_en_curso}

    alumno_ids = {d.id_alumno for d in dpas}
    alumnos = db.query(Alumno).filter(Alumno.id_alumno.in_(alumno_ids)).all()
    alumno_map = {a.id_alumno: a for a in alumnos}

    pve_ids = {d.id_programa_version_edicion for d in dpas}
    pves = db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa)
    ).filter(ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids)).all() if pve_ids else []
    pve_map = {p.id_programa_version_edicion: p for p in pves}

    resultado = []
    for dpa in dpas:
        solicitud_en_curso = en_curso_map.get(dpa.id_detalle_programa_alumno)
        alumno = alumno_map.get(dpa.id_alumno)
        pve = pve_map.get(dpa.id_programa_version_edicion)
        pv = pve.programa_version if pve else None
        resultado.append(CandidatoReincorporacion(
            id_alumno=dpa.id_alumno,
            alumno_nombre=alumno.nombre if alumno else None,
            alumno_apellido=alumno.apellido if alumno else None,
            alumno_ci=alumno.ci if alumno else None,
            alumno_numero_registro=alumno.numero_registro if alumno else None,
            id_detalle_programa_alumno=dpa.id_detalle_programa_alumno,
            id_programa_version_edicion=dpa.id_programa_version_edicion,
            id_solicitud_en_curso=solicitud_en_curso.id_solicitud if solicitud_en_curso else None,
            estado_solicitud_en_curso=solicitud_en_curso.estado if solicitud_en_curso else None,
            docs_completados=sum(1 for d in solicitud_en_curso.documentos if d.url_documento) if solicitud_en_curso else 0,
            docs_total=len(solicitud_en_curso.documentos) if solicitud_en_curso else 0,
            programa_nombre=pv.programa.nombre_programa if pv else None,
            foto=pv.foto or (pv.programa.foto if pv else None),
            edicion_numero=pve.edicion if pve else None,
            edicion_anio=pve.anio if pve else None,
            edicion_semestre=pve.semestre if pve else None,
            edicion_estado=pve.estado if pve else "",
        ))

    resultado.sort(key=lambda r: (r.alumno_apellido or "", r.alumno_nombre or ""))
    return resultado


@router.get("/puede-migrar")
def puede_migrar(
    id_detalle_programa_alumno: int = Query(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")

    dpa = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == id_detalle_programa_alumno,
        DetalleProgramaAlumno.id_alumno == current_user.id_profile,
    ).first()
    if not dpa:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")

    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == dpa.id_programa_version_edicion
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    if pve.estado not in ("finalizado", "reprogramado"):
        return {"puede": False, "motivo": "La edición aún está en curso"}

    if dpa.estado in ("postulante", "observado"):
        return {"puede": False, "motivo": "Tu inscripción aún no está activa"}

    if dpa.estado == "retirado" and pve.estado == "reprogramado":
        return {"puede": False, "motivo": "Estás retirado. Solicitá reincorporación en su lugar."}

    pv = pve.programa_version
    activas = db.query(DetalleProgramaAlumno).join(
        ProgramaVersionEdicion,
    ).filter(
        DetalleProgramaAlumno.id_alumno == current_user.id_profile,
        ProgramaVersionEdicion.id_programa_version == pv.id_programa_version,
        DetalleProgramaAlumno.estado.in_({"postulante", "observado", "inscrito"}),
        DetalleProgramaAlumno.id_detalle_programa_alumno != dpa.id_detalle_programa_alumno,
    ).all()
    ya_migradas = _dpa_ids_ya_migrados(
        [a.id_detalle_programa_alumno for a in activas], db
    )
    if any(a.id_detalle_programa_alumno not in ya_migradas for a in activas):
        return {"puede": False, "motivo": "Ya tenés una inscripción activa en otra edición de este programa"}

    solicitud_activa = db.query(Solicitud).join(TipoSolicitud).filter(
        Solicitud.id_alumno == current_user.id_profile,
        TipoSolicitud.codigo == "migracion",
        Solicitud.estado.in_(ESTADOS_SOLICITUD_ACTIVA),
    ).first()
    if solicitud_activa:
        return {"puede": False, "motivo": "Ya tenés una solicitud de migración en curso"}

    return {"puede": True, "motivo": None}


@router.get("/", response_model=list[SolicitudConDetalle])
def listar(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    estado: str | None = None,
    tipo: str | None = None,
    creado_por_mi: bool = False,
    id_edicion: int | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    query = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    )

    if estado:
        query = query.filter(Solicitud.estado == estado)
    if tipo:
        query = query.join(TipoSolicitud).filter(TipoSolicitud.codigo == tipo)
    if creado_por_mi:
        query = query.filter(Solicitud.creado_por_id_usuario == current_user.id_usuario)
    if id_edicion:
        query = query.join(
            SolicitudIncorporacion, SolicitudIncorporacion.id_solicitud == Solicitud.id_solicitud
        ).filter(SolicitudIncorporacion.id_programa_version_edicion == id_edicion)

    offset = (page - 1) * per_page
    solicitudes = query.order_by(Solicitud.id_solicitud.desc()).offset(offset).limit(per_page).all()
    return _load_con_detalle(solicitudes, db)


@router.get("/pendientes-count")
def contar_pendientes(
    tipo: str | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    query = db.query(Solicitud).filter(Solicitud.estado == "pendiente")
    if tipo:
        query = query.join(TipoSolicitud).filter(TipoSolicitud.codigo == tipo)
    return {"count": query.count()}


@router.get("/mis-solicitudes", response_model=list[SolicitudConDetalle])
def mis_solicitudes(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")

    solicitudes = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
        joinedload(Solicitud.tipo),
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_alumno == current_user.id_profile,
    ).order_by(Solicitud.id_solicitud.desc()).all()

    return _load_con_detalle(solicitudes, db)


@router.get("/{id_solicitud}", response_model=SolicitudConDetalle)
def obtener(
    id_solicitud: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    tiene_permiso = any(p.codigo == 'alumnos.ver' for p in current_user.permisos)
    if not tiene_permiso:
        if current_user.rol != 'alumno' or solicitud.id_alumno != current_user.id_profile:
            raise HTTPException(status_code=403, detail="No autorizado")

    return _load_con_detalle([solicitud], db)[0]


@router.patch("/{id_solicitud}/aprobar", response_model=SolicitudConDetalle)
def aprobar(
    id_solicitud: int,
    data: AprobarSolicitudRequest = Body(default=AprobarSolicitudRequest()),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("solicitudes.aprobar")),
):
    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
        joinedload(Solicitud.tipo),
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    if solicitud.estado != "pendiente":
        raise HTTPException(
            status_code=400,
            detail=f"La solicitud ya fue {solicitud.estado}"
        )

    tipo_codigo = solicitud.tipo.codigo

    if tipo_codigo == "incorporacion":
        inc = solicitud.incorporacion
        if not inc:
            raise HTTPException(status_code=400, detail="Faltan datos de incorporación en la solicitud")

        pve = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version_edicion == inc.id_programa_version_edicion
        ).first()
        if not pve:
            raise HTTPException(status_code=404, detail="Edición no encontrada")

        pv = pve.programa_version
        from routers.inscripciones.detalle_alumno import _validar_cupo, validar_modalidad_programa

        validar_modalidad_programa(inc.id_modalidad_academica, pve.id_programa_version_edicion, db)
        id_carrera = data.id_carrera if data.id_carrera is not None else inc.id_carrera
        validar_carrera_modalidad(inc.id_modalidad_academica, id_carrera, db)
        _validar_cupo(pve.id_programa_version_edicion, db)

        descuento_aplicado = 0.0
        if inc.id_tipo_descuento:
            from routers.inscripciones.detalle_alumno import _validar_descuento
            td = _validar_descuento(inc.id_tipo_descuento, inc.id_modalidad_academica, solicitud.id_alumno, db)
            descuento_aplicado = td.porcentaje

        id_mod, mod_orden = resolver_modulo_inicio(
            inc.id_programa_version_edicion, data.id_modulo_inicio, db
        )

        existente = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == solicitud.id_alumno,
            DetalleProgramaAlumno.id_programa_version_edicion == inc.id_programa_version_edicion,
        ).first()
        if existente:
            raise HTTPException(
                status_code=400,
                detail="El alumno ya tiene una inscripción en esta edición. Rechazá esta solicitud."
            )

        from routers.inscripciones.detalle_alumno import _verificar_historial_deuda
        historial_deuda = _verificar_historial_deuda(solicitud.id_alumno, data.justificacion_deuda, db)

        nuevo = DetalleProgramaAlumno(
            id_programa_version_edicion=inc.id_programa_version_edicion,
            id_alumno=solicitud.id_alumno,
            id_modalidad_academica=inc.id_modalidad_academica,
            id_carrera=id_carrera,
            id_tipo_descuento=inc.id_tipo_descuento,
            descuento_aplicado=descuento_aplicado,
            id_modulo_inicio=id_mod,
            modulo_inicio=mod_orden,
            estado="postulante",
            es_incorporacion=True,
            fecha_inscripcion=date.today(),
        )
        db.add(nuevo)
        db.flush()

        solicitud.id_detalle_origen = nuevo.id_detalle_programa_alumno

        historial = HistorialInscripcion(
            id_detalle_origen=nuevo.id_detalle_programa_alumno,
            id_detalle_destino=nuevo.id_detalle_programa_alumno,
            id_solicitud=solicitud.id_solicitud,
            tipo_movimiento="incorporacion",
            motivo=None,
        )
        db.add(historial)

        if historial_deuda:
            db.add(HistorialInscripcion(
                id_detalle_origen=nuevo.id_detalle_programa_alumno,
                id_detalle_destino=nuevo.id_detalle_programa_alumno,
                id_solicitud=solicitud.id_solicitud,
                tipo_movimiento="alerta_deuda_omitida",
                motivo=data.justificacion_deuda.strip(),
                cambios={"inscripciones_con_deuda": historial_deuda["inscripciones_con_deuda"]},
                id_usuario=current_user.id_usuario,
            ))

        from routers.inscripciones.detalle_alumno import generar_control_documentacion, generar_control_descuento
        generar_control_documentacion(nuevo.id_detalle_programa_alumno, inc.id_modalidad_academica, db)
        if inc.id_tipo_descuento:
            generar_control_descuento(nuevo.id_detalle_programa_alumno, inc.id_modalidad_academica,
                                       inc.id_tipo_descuento, db)

    elif tipo_codigo == "migracion":
        if not data.id_programa_version_edicion:
            raise HTTPException(
                status_code=400,
                detail="Para aprobar una migración se requiere id_programa_version_edicion"
            )

        pve_destino = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version_edicion == data.id_programa_version_edicion
        ).first()
        if not pve_destino:
            raise HTTPException(status_code=404, detail="Edición destino no encontrada")

        pv = pve_destino.programa_version
        from routers.inscripciones.detalle_alumno import _validar_cupo

        dpa_origen = None
        if solicitud.id_detalle_origen:
            dpa_origen = db.query(DetalleProgramaAlumno).filter(
                DetalleProgramaAlumno.id_detalle_programa_alumno == solicitud.id_detalle_origen
            ).first()
        else:
            pve_ids_origen = [
                p.id_programa_version_edicion
                for p in db.query(ProgramaVersionEdicion).filter(
                    ProgramaVersionEdicion.id_programa_version == pv.id_programa_version
                ).all()
            ]
            if pve_ids_origen:
                dpa_origen = db.query(DetalleProgramaAlumno).filter(
                    DetalleProgramaAlumno.id_alumno == solicitud.id_alumno,
                    DetalleProgramaAlumno.id_programa_version_edicion.in_(pve_ids_origen),
                    DetalleProgramaAlumno.estado.notin_(["retirado"]),
                ).order_by(DetalleProgramaAlumno.id_detalle_programa_alumno.desc()).first()

        if not dpa_origen:
            raise HTTPException(status_code=400, detail="No se encontró la inscripción origen")

        pve_origen = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version_edicion == dpa_origen.id_programa_version_edicion
        ).first()
        if pve_origen:
            destino_antes = (
                pve_destino.anio < pve_origen.anio or
                (pve_destino.anio == pve_origen.anio and pve_destino.semestre < pve_origen.semestre) or
                (pve_destino.anio == pve_origen.anio and pve_destino.semestre == pve_origen.semestre and pve_destino.edicion < pve_origen.edicion)
            )
            if destino_antes:
                raise HTTPException(
                    status_code=400,
                    detail="La edición destino es anterior a la edición de origen. No se puede volver a una edición anterior."
                )

        modalidad_heredada = dpa_origen.id_modalidad_academica
        carrera_heredada = dpa_origen.id_carrera
        validar_carrera_modalidad(modalidad_heredada, carrera_heredada, db)
        _validar_cupo(data.id_programa_version_edicion, db)

        descuento_aplicado = 0.0
        if data.id_tipo_descuento:
            from routers.inscripciones.detalle_alumno import _validar_descuento
            td = _validar_descuento(data.id_tipo_descuento, modalidad_heredada, None, db)
            descuento_aplicado = td.porcentaje

        id_mod, mod_orden = resolver_modulo_inicio(
            data.id_programa_version_edicion, data.id_modulo_inicio, db
        )

        existente = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_alumno == solicitud.id_alumno,
            DetalleProgramaAlumno.id_programa_version_edicion == data.id_programa_version_edicion,
        ).first()
        if existente:
            raise HTTPException(
                status_code=400,
                detail="El alumno ya tiene una inscripción en la edición destino. Elegí otra edición."
            )

        from routers.inscripciones.detalle_alumno import _verificar_historial_deuda
        historial_deuda = _verificar_historial_deuda(solicitud.id_alumno, data.justificacion_deuda, db)

        nuevo = DetalleProgramaAlumno(
            id_programa_version_edicion=data.id_programa_version_edicion,
            id_alumno=solicitud.id_alumno,
            id_modalidad_academica=modalidad_heredada,
            id_carrera=carrera_heredada,
            id_tipo_descuento=data.id_tipo_descuento,
            descuento_aplicado=descuento_aplicado,
            id_modulo_inicio=id_mod,
            modulo_inicio=mod_orden,
            estado="inscrito",
            es_incorporacion=True,
            fecha_inscripcion=date.today(),
        )
        db.add(nuevo)
        db.flush()

        # Copiar notas de módulos coincidentes (mismo id_modulo, catálogo compartido
        # por programa_version) de la edición origen a la edición destino. No toca
        # el DPA origen: queda intacto como registro histórico.
        from models.nota import Nota
        notas_origen = db.query(Nota).filter(
            Nota.id_detalle_programa_alumno == dpa_origen.id_detalle_programa_alumno
        ).all()
        nota_by_dpm_origen = {}
        for n in notas_origen:
            prev = nota_by_dpm_origen.get(n.id_detalle_programa_modulo)
            if not prev or n.id_nota > prev.id_nota:
                nota_by_dpm_origen[n.id_detalle_programa_modulo] = n

        if nota_by_dpm_origen:
            dpms_origen_notas = db.query(DetalleProgramaModulo).filter(
                DetalleProgramaModulo.id_detalle_programa_modulo.in_(nota_by_dpm_origen.keys())
            ).all()
            dpms_destino = db.query(DetalleProgramaModulo).filter(
                DetalleProgramaModulo.id_programa_version_edicion == data.id_programa_version_edicion
            ).all()
            dpm_destino_by_modulo = {d.id_modulo: d for d in dpms_destino}

            for dpm_o in dpms_origen_notas:
                dpm_d = dpm_destino_by_modulo.get(dpm_o.id_modulo)
                if not dpm_d:
                    continue
                nota_o = nota_by_dpm_origen[dpm_o.id_detalle_programa_modulo]
                db.add(Nota(
                    id_detalle_programa_alumno=nuevo.id_detalle_programa_alumno,
                    id_detalle_programa_modulo=dpm_d.id_detalle_programa_modulo,
                    nota=nota_o.nota,
                    fecha=nota_o.fecha,
                ))

        migracion = SolicitudMigracion(
            id_solicitud=solicitud.id_solicitud,
            id_edicion_destino=data.id_programa_version_edicion,
            motivo=data.motivo or "",
        )
        db.add(migracion)

        historial = HistorialInscripcion(
            id_detalle_origen=dpa_origen.id_detalle_programa_alumno,
            id_detalle_destino=nuevo.id_detalle_programa_alumno,
            id_solicitud=solicitud.id_solicitud,
            tipo_movimiento=inferir_tipo_movimiento(dpa_origen, nuevo, db),
            motivo=data.motivo or "",
        )
        db.add(historial)

        if historial_deuda:
            db.add(HistorialInscripcion(
                id_detalle_origen=dpa_origen.id_detalle_programa_alumno,
                id_detalle_destino=nuevo.id_detalle_programa_alumno,
                id_solicitud=solicitud.id_solicitud,
                tipo_movimiento="alerta_deuda_omitida",
                motivo=data.justificacion_deuda.strip(),
                cambios={"inscripciones_con_deuda": historial_deuda["inscripciones_con_deuda"]},
                id_usuario=current_user.id_usuario,
            ))

        solicitud.id_detalle_origen = nuevo.id_detalle_programa_alumno

        from routers.inscripciones.detalle_alumno import generar_control_documentacion, generar_control_descuento
        generar_control_documentacion(nuevo.id_detalle_programa_alumno, modalidad_heredada, db)
        if data.id_tipo_descuento:
            generar_control_descuento(nuevo.id_detalle_programa_alumno, modalidad_heredada, data.id_tipo_descuento, db)

    elif tipo_codigo == "reincorporacion":
        dpa = None
        if solicitud.id_detalle_origen:
            dpa = db.query(DetalleProgramaAlumno).filter(
                DetalleProgramaAlumno.id_detalle_programa_alumno == solicitud.id_detalle_origen
            ).first()

        if not dpa:
            raise HTTPException(status_code=404, detail="Inscripción no encontrada")

        if dpa.estado != "retirado":
            raise HTTPException(
                status_code=400,
                detail=f"La inscripción está en estado '{dpa.estado}', se esperaba 'retirado'"
            )

        pve = dpa.programa_version_edicion
        if not pve or pve.estado not in ("en_curso", "reprogramado"):
            raise HTTPException(
                status_code=400,
                detail="La edición ya no está activa. No se puede aprobar reincorporación."
            )

        if data.id_modulo_inicio:
            id_mod, mod_orden = resolver_modulo_inicio(
                dpa.id_programa_version_edicion, data.id_modulo_inicio, db
            )
            dpa.id_modulo_inicio = id_mod
            dpa.modulo_inicio = mod_orden

        dpa.estado = "inscrito"

        historial = HistorialInscripcion(
            id_detalle_origen=dpa.id_detalle_programa_alumno,
            id_detalle_destino=dpa.id_detalle_programa_alumno,
            id_solicitud=solicitud.id_solicitud,
            tipo_movimiento=inferir_tipo_movimiento(dpa, dpa, db),
            motivo=solicitud.motivo,
        )
        db.add(historial)

    # Al aprobar la solicitud se aceptan los documentos que efectivamente se subieron.
    # Los documentos de solicitud son cartas (requisitos 6/8/7 según id_tipo_solicitud:
    # incorporación/migración/reincorporación). No se marcan los que quedaron sin
    # subir, y NO se traducen a control_documentacion por alumno: las cartas son
    # control del flujo de solicitud, no parte de la documentación de la modalidad.
    for doc in solicitud.documentos:
        if doc.url_documento:
            doc.estado = "aceptado"

    solicitud.estado = "aprobado"
    solicitud.revisado_por_id_usuario = current_user.id_usuario
    solicitud.fecha_revision = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        if "uq_alumno_edicion" in str(e.orig):
            raise HTTPException(
                status_code=400,
                detail="El alumno ya tiene una inscripción en la edición destino. Rechazá esta solicitud o elegí otra edición.",
            )
        raise
    db.refresh(solicitud)

    items = _load_con_detalle([solicitud], db)
    return items[0]


@router.patch("/{id_solicitud}/rechazar", response_model=SolicitudConDetalle)
def rechazar(
    id_solicitud: int,
    motivo_rechazo: str = Body(""),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("solicitudes.aprobar")),
):
    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    if solicitud.estado != "pendiente":
        raise HTTPException(
            status_code=400,
            detail=f"La solicitud ya fue {solicitud.estado}"
        )

    for doc in solicitud.documentos:
        if doc.estado in ("pendiente", "entregado"):
            doc.estado = "rechazado"

    solicitud.estado = "rechazado"
    solicitud.motivo_rechazo = motivo_rechazo or None
    solicitud.revisado_por_id_usuario = current_user.id_usuario
    solicitud.fecha_revision = datetime.utcnow()
    db.commit()
    db.refresh(solicitud)

    items = _load_con_detalle([solicitud], db)
    return items[0]


def _obtener_solicitud_con_docs(id_solicitud: int, db: Session) -> Solicitud:
    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    return solicitud


def _subir_documento_interna(
    solicitud: Solicitud, id_doc: int, url_documento: str, id_usuario_subio: int | None, db: Session
) -> Solicitud:
    if solicitud.estado not in ESTADOS_SOLICITUD_ACTIVA:
        raise HTTPException(status_code=400, detail="Solo se pueden subir documentos a solicitudes en curso")

    doc = next((d for d in solicitud.documentos if d.id_solicitud_documento == id_doc), None)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado en esta solicitud")

    if not url_documento:
        raise HTTPException(status_code=400, detail="Se requiere url_documento")

    url = guardar_documento_base64(url_documento, "solicitudes")
    doc.url_documento = url
    doc.estado = "entregado"
    doc.fecha_entrega = date.today()
    doc.subido_por_id_usuario = id_usuario_subio
    db.commit()
    _verificar_solicitud_completa(solicitud.id_solicitud, db)
    db.refresh(solicitud)
    return solicitud


@router.patch("/{id_solicitud}/documentos/{id_doc}/subir", response_model=SolicitudResponse)
def subir_documento(
    id_solicitud: int,
    id_doc: int,
    body: dict = Body(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    es_admin = any(p.codigo == "alumnos.editar" for p in current_user.permisos)
    es_alumno = current_user.profile_type == "alumno" and current_user.id_profile

    if not es_admin and not es_alumno:
        raise HTTPException(status_code=400, detail="No tienes permiso para subir documentos")

    solicitud = _obtener_solicitud_con_docs(id_solicitud, db)

    if not es_admin and solicitud.id_alumno != current_user.id_profile:
        raise HTTPException(status_code=403, detail="Esta solicitud no te pertenece")

    solicitud = _subir_documento_interna(
        solicitud, id_doc, body.get("url_documento", ""), current_user.id_usuario, db
    )

    tipo_codigo = db.query(TipoSolicitud.codigo).filter(
        TipoSolicitud.id_tipo_solicitud == solicitud.id_tipo_solicitud
    ).scalar()

    return _solicitud_a_response(solicitud, tipo_codigo or "", db)


@router.patch("/{id_solicitud}/documentos/{id_doc}/quitar", response_model=SolicitudResponse)
def quitar_documento(
    id_solicitud: int,
    id_doc: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    es_admin = any(p.codigo == "alumnos.editar" for p in current_user.permisos)
    es_alumno = current_user.profile_type == "alumno" and current_user.id_profile

    if not es_admin and not es_alumno:
        raise HTTPException(status_code=400, detail="No tienes permiso para quitar documentos")

    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.documentos),
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    if solicitud.estado not in ESTADOS_SOLICITUD_ACTIVA:
        raise HTTPException(status_code=400, detail="Solo se pueden modificar documentos de solicitudes en curso")

    if not es_admin and solicitud.id_alumno != current_user.id_profile:
        raise HTTPException(status_code=403, detail="Esta solicitud no te pertenece")

    doc = next((d for d in solicitud.documentos if d.id_solicitud_documento == id_doc), None)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado en esta solicitud")

    doc.url_documento = ""
    doc.estado = "pendiente"
    doc.fecha_entrega = None
    doc.subido_por_id_usuario = None
    db.commit()
    _verificar_solicitud_completa(solicitud.id_solicitud, db)
    db.refresh(solicitud)

    tipo_codigo = db.query(TipoSolicitud.codigo).filter(
        TipoSolicitud.id_tipo_solicitud == solicitud.id_tipo_solicitud
    ).scalar()

    return SolicitudResponse(
        id_solicitud=solicitud.id_solicitud,
        id_tipo_solicitud=solicitud.id_tipo_solicitud,
        tipo_codigo=tipo_codigo or "",
        id_alumno=solicitud.id_alumno,
        id_detalle_origen=solicitud.id_detalle_origen,
        estado=solicitud.estado,
        motivo=solicitud.motivo,
        motivo_rechazo=solicitud.motivo_rechazo,
        created_at=solicitud.created_at,
        updated_at=solicitud.updated_at,
        docs_completados=sum(1 for d in solicitud.documentos if d.url_documento),
        docs_total=len(solicitud.documentos),
        documentos=_build_docs_response(solicitud.documentos, db),
        incorporacion=SolicitudIncorporacionResponse.model_validate(solicitud.incorporacion) if solicitud.incorporacion else None,
        migracion=SolicitudMigracionResponse.model_validate(solicitud.migracion) if solicitud.migracion else None,
    )


@router.get("/{id_solicitud}/preview-migracion")
def preview_migracion(
    id_solicitud: int,
    id_programa_version_edicion: int = Query(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    from models.nota import Nota
    from models.pago import Pago
    from models.transaccion_pago import TransaccionPago
    from models.detalle_programa_modulo import DetalleProgramaModulo
    from models.modulo import Modulo
    from schemas.enums import clasificar_nota

    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    if solicitud.estado != "pendiente":
        raise HTTPException(status_code=400, detail="Solo se puede previsualizar solicitudes pendientes")

    dpa_origen = None
    if solicitud.id_detalle_origen:
        dpa_origen = db.query(DetalleProgramaAlumno).filter(
            DetalleProgramaAlumno.id_detalle_programa_alumno == solicitud.id_detalle_origen
        ).first()
    if not dpa_origen:
        raise HTTPException(status_code=400, detail="No se encontró la inscripción origen del alumno")

    alumno = db.query(Alumno).filter(Alumno.id_alumno == dpa_origen.id_alumno).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="Alumno no encontrado")

    pve_origen = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == dpa_origen.id_programa_version_edicion
    ).first()
    pv_origen = pve_origen.programa_version if pve_origen else None

    notas_origen = db.query(Nota).filter(
        Nota.id_detalle_programa_alumno == dpa_origen.id_detalle_programa_alumno
    ).all()

    dpm_ids_origen = {n.id_detalle_programa_modulo for n in notas_origen}
    dpms_origen = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo.in_(dpm_ids_origen)
    ).all() if dpm_ids_origen else []

    modulos_origen_ids = {dpm.id_modulo for dpm in dpms_origen}
    modulos_origen = db.query(Modulo).filter(
        Modulo.id_modulo.in_(modulos_origen_ids)
    ).all() if modulos_origen_ids else []
    modulo_origen_map = {m.id_modulo: m for m in modulos_origen}

    nota_by_dpm = {}
    for n in notas_origen:
        existing = nota_by_dpm.get(n.id_detalle_programa_modulo)
        if not existing or n.id_nota > existing.id_nota:
            nota_by_dpm[n.id_detalle_programa_modulo] = n

    notas_preview = []
    for dpm in dpms_origen:
        mod = modulo_origen_map.get(dpm.id_modulo)
        nota_obj = nota_by_dpm.get(dpm.id_detalle_programa_modulo)
        if nota_obj and mod:
            nota_val = float(nota_obj.nota)
            notas_preview.append({
                "modulo_nombre": mod.nombre_modulo,
                "modulo_orden": dpm.orden,
                "nota": nota_val,
                "calificacion": clasificar_nota(nota_val).value if nota_val is not None else None,
            })
    notas_preview.sort(key=lambda x: x["modulo_orden"])

    pagos_origen = db.query(Pago, TransaccionPago).join(
        TransaccionPago, TransaccionPago.id_transaccion == Pago.id_transaccion
    ).filter(
        TransaccionPago.id_detalle_programa_alumno == dpa_origen.id_detalle_programa_alumno
    ).all()

    pagos_preview = [
        {"concepto": p.concepto, "monto": float(p.monto), "estado": t.estado, "fecha_pago": str(t.fecha_pago)}
        for p, t in pagos_origen
    ]

    pve_destino = db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa)
    ).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id_programa_version_edicion
    ).first()
    if not pve_destino:
        raise HTTPException(status_code=404, detail="Edición destino no encontrada")

    pv_destino = pve_destino.programa_version if pve_destino else None
    if pv_origen and pv_destino and pv_origen.id_programa_version != pv_destino.id_programa_version:
        raise HTTPException(status_code=400, detail="La edición destino debe pertenecer al mismo programa")

    dpms_destino = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == id_programa_version_edicion
    ).order_by(DetalleProgramaModulo.orden).all()

    modulos_destino_ids = {dpm.id_modulo for dpm in dpms_destino}
    modulos_destino = db.query(Modulo).filter(
        Modulo.id_modulo.in_(modulos_destino_ids)
    ).all() if modulos_destino_ids else []
    modulo_destino_map = {m.id_modulo: m for m in modulos_destino}

    nombres_origen = {modulo_origen_map.get(dpm.id_modulo).nombre_modulo.lower()
                      for dpm in dpms_origen if modulo_origen_map.get(dpm.id_modulo)}

    modulos_destino_preview = []
    for dpm in dpms_destino:
        mod = modulo_destino_map.get(dpm.id_modulo)
        nombre = mod.nombre_modulo if mod else f"Módulo #{dpm.id_modulo}"
        modulos_destino_preview.append({
            "modulo_nombre": nombre,
            "modulo_orden": dpm.orden,
            "match": nombre.lower() in nombres_origen,
        })

    cupo_disponible = None
    try:
        inscritos_cupo = db.query(sql_func.count(
            DetalleProgramaAlumno.id_detalle_programa_alumno
        )).filter(
            DetalleProgramaAlumno.id_programa_version_edicion == id_programa_version_edicion,
            DetalleProgramaAlumno.estado.notin_(["retirado", "observado"]),
        ).scalar()
        if pve_destino.cupo_maximo is not None:
            cupo_disponible = pve_destino.cupo_maximo - inscritos_cupo
        else:
            cupo_disponible = inscritos_cupo
    except Exception:
        pass

    notas_match_count = sum(1 for mp in modulos_destino_preview if mp["match"])

    return {
        "alumno": {
            "id_alumno": alumno.id_alumno,
            "nombre": alumno.nombre,
            "apellido": alumno.apellido,
            "ci": alumno.ci,
            "numero_registro": alumno.numero_registro,
        },
        "origen": {
            "id_detalle_programa_alumno": dpa_origen.id_detalle_programa_alumno,
            "edicion_numero": pve_origen.edicion if pve_origen else None,
            "edicion_anio": pve_origen.anio if pve_origen else None,
            "edicion_semestre": pve_origen.semestre if pve_origen else None,
            "notas": notas_preview,
            "pagos": pagos_preview,
            "total_notas": len(notas_preview),
            "total_pagos": len(pagos_preview),
            "monto_total_pagos": sum(float(p.monto) for p, t in pagos_origen if t.estado == "confirmado"),
        },
        "destino": {
            "id_programa_version_edicion": pve_destino.id_programa_version_edicion,
            "edicion_numero": pve_destino.edicion,
            "edicion_anio": pve_destino.anio,
            "edicion_semestre": pve_destino.semestre,
            "modulos": modulos_destino_preview,
            "precio": pve_destino.precio,
            "cupo_disponible": cupo_disponible,
        },
        "resumen": {
            "notas_a_migrar": notas_match_count,
            "pagos_a_migrar": len(pagos_preview),
            "monto_a_migrar": sum(float(p.monto) for p, t in pagos_origen if t.estado == "confirmado"),
        },
    }


def _motivo_destino(afinidad: int, aprovechables: int, total: int, coincidencias: list[ModuloCoincidencia]) -> str:
    if total == 0:
        return "El alumno no tiene módulos pendientes en la edición origen."
    base = f"Cubre {aprovechables} de {total} módulo(s) pendiente(s) ({afinidad}% de afinidad)."
    no_disp = [c.nombre_modulo for c in coincidencias if not c.disponible]
    if no_disp:
        base += " No aprovechables: " + "; ".join(no_disp) + "."
    return base


def _motivo_recomendado(destinos: list[DestinoRecomendado]) -> str:
    mejor = destinos[0]
    empatados = [
        d for d in destinos
        if d.aprovechables == mejor.aprovechables and d.afinidad_pct == mejor.afinidad_pct
    ]
    motivo = mejor.motivo_recomendacion
    if len(empatados) > 1:
        if mejor.cupo_disponible is not None and any(
            e.cupo_disponible is not None and e.cupo_disponible < mejor.cupo_disponible for e in empatados
        ):
            motivo += " Mejor cupo disponible entre las de igual afinidad."
        elif mejor.fecha_inicio is not None:
            motivo += " Mayor proximidad de inicio entre las de igual afinidad."
        else:
            motivo += " Mejor disponibilidad general."
    return motivo


@router.get("/{id_solicitud}/destinos-recomendados", response_model=DestinosRecomendadosResponse)
def destinos_recomendados(
    id_solicitud: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    from models.nota import Nota
    from models.modulo import Modulo
    from schemas.enums import clasificar_nota

    solicitud = db.query(Solicitud).options(
        joinedload(Solicitud.incorporacion),
        joinedload(Solicitud.migracion),
    ).filter(
        Solicitud.id_solicitud == id_solicitud
    ).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    if solicitud.estado != "pendiente":
        raise HTTPException(status_code=400, detail="Solo se pueden evaluar solicitudes pendientes")

    tipo = db.query(TipoSolicitud).filter(
        TipoSolicitud.id_tipo_solicitud == solicitud.id_tipo_solicitud
    ).first()
    if not tipo or tipo.codigo != "migracion":
        raise HTTPException(status_code=400, detail="Solo aplica a solicitudes de migración")

    if not solicitud.id_detalle_origen:
        raise HTTPException(status_code=400, detail="No se encontró la inscripción origen del alumno")

    dpa_origen = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_detalle_programa_alumno == solicitud.id_detalle_origen
    ).first()
    if not dpa_origen:
        raise HTTPException(status_code=400, detail="No se encontró la inscripción origen del alumno")

    alumno = db.query(Alumno).filter(Alumno.id_alumno == dpa_origen.id_alumno).first()

    pve_origen = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == dpa_origen.id_programa_version_edicion
    ).first()
    if not pve_origen or not pve_origen.id_programa_version:
        raise HTTPException(status_code=400, detail="No se encontró la edición origen del alumno")

    dpms_origen = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_programa_version_edicion == pve_origen.id_programa_version_edicion
    ).order_by(DetalleProgramaModulo.orden).all()
    if not dpms_origen:
        raise HTTPException(status_code=400, detail="La edición origen no tiene módulos cargados")

    modulo_ids = {d.id_modulo for d in dpms_origen}
    modulos_map = {
        m.id_modulo: m
        for m in db.query(Modulo).filter(Modulo.id_modulo.in_(modulo_ids)).all()
    }

    notas_origen = db.query(Nota).filter(
        Nota.id_detalle_programa_alumno == dpa_origen.id_detalle_programa_alumno
    ).all()
    nota_by_dpm = {}
    for n in notas_origen:
        prev = nota_by_dpm.get(n.id_detalle_programa_modulo)
        if not prev or n.id_nota > prev.id_nota:
            nota_by_dpm[n.id_detalle_programa_modulo] = n

    APROBADAS = {"suficiente", "bueno", "distinguido", "sobresaliente"}
    aprobadas = set()
    for dpm_id, n in nota_by_dpm.items():
        try:
            if clasificar_nota(float(n.nota)).value in APROBADAS:
                aprobadas.add(dpm_id)
        except (TypeError, ValueError):
            continue

    modulo_inicio_snapshot = dpa_origen.modulo_inicio or 1

    pendientes = []
    for dpm in dpms_origen:
        if dpm.orden < modulo_inicio_snapshot:
            continue
        if dpm.id_detalle_programa_modulo in aprobadas:
            continue
        mod = modulos_map.get(dpm.id_modulo)
        pendientes.append(ModuloPendiente(
            id_modulo=dpm.id_modulo,
            nombre_modulo=mod.nombre_modulo if mod else f"Módulo #{dpm.id_modulo}",
            orden_origen=dpm.orden,
        ))

    dpas_alumno = db.query(DetalleProgramaAlumno.id_programa_version_edicion).filter(
        DetalleProgramaAlumno.id_alumno == dpa_origen.id_alumno,
    ).all()
    ediciones_alumno = {row[0] for row in dpas_alumno}

    candidatos = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version == pve_origen.id_programa_version,
        ProgramaVersionEdicion.es_historico == False,
        ProgramaVersionEdicion.estado.in_(["programado", "en_curso", "reprogramado"]),
        ProgramaVersionEdicion.id_programa_version_edicion != pve_origen.id_programa_version_edicion,
        ProgramaVersionEdicion.id_programa_version_edicion.notin_(ediciones_alumno),
    ).order_by(ProgramaVersionEdicion.fecha_inicio.asc().nullslast()).all()

    candidato_ids = [pve.id_programa_version_edicion for pve in candidatos]
    dpms_dest_por_edicion: dict[int, list] = {}
    if candidato_ids:
        for d in db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_programa_version_edicion.in_(candidato_ids)
        ).all():
            dpms_dest_por_edicion.setdefault(d.id_programa_version_edicion, []).append(d)

    cupo_ocupado_por_edicion: dict[int, int] = {}
    if candidato_ids:
        for id_edicion, cupo in db.query(
            DetalleProgramaAlumno.id_programa_version_edicion,
            sql_func.count(DetalleProgramaAlumno.id_detalle_programa_alumno),
        ).filter(
            DetalleProgramaAlumno.id_programa_version_edicion.in_(candidato_ids),
            DetalleProgramaAlumno.estado.notin_(["retirado", "observado"]),
        ).group_by(DetalleProgramaAlumno.id_programa_version_edicion).all():
            cupo_ocupado_por_edicion[id_edicion] = cupo

    destinos = []
    for pve in candidatos:
        dpm_dest_map = {d.id_modulo: d for d in dpms_dest_por_edicion.get(pve.id_programa_version_edicion, [])}

        coincidencias = []
        aprovechables = 0
        for p in pendientes:
            d_dest = dpm_dest_map.get(p.id_modulo)
            disponible = d_dest is not None and d_dest.estado != "finalizado"
            if disponible:
                aprovechables += 1
            coincidencias.append(ModuloCoincidencia(
                id_modulo=p.id_modulo,
                nombre_modulo=p.nombre_modulo,
                orden_origen=p.orden_origen,
                disponible=disponible,
                estado_destino=d_dest.estado if d_dest else None,
                posicion_destino=d_dest.orden if d_dest else None,
            ))

        total = len(pendientes)
        afinidad = round(100 * aprovechables / total) if total else 100

        cupo_ocupado = cupo_ocupado_por_edicion.get(pve.id_programa_version_edicion, 0)
        cupo_disponible = (pve.cupo_maximo - cupo_ocupado) if pve.cupo_maximo is not None else None

        destinos.append(DestinoRecomendado(
            id_programa_version_edicion=pve.id_programa_version_edicion,
            edicion=pve.edicion,
            semestre=pve.semestre,
            anio=pve.anio,
            estado=pve.estado,
            modalidad=pve.modalidad,
            precio=float(pve.precio) if pve.precio is not None else None,
            cupo_maximo=pve.cupo_maximo,
            cupo_disponible=cupo_disponible,
            fecha_inicio=pve.fecha_inicio,
            afinidad_pct=afinidad,
            aprovechables=aprovechables,
            pendientes=total,
            coincidencias=coincidencias,
            recomendado=False,
            motivo_recomendacion=_motivo_destino(afinidad, aprovechables, total, coincidencias),
        ))

    destinos.sort(key=lambda d: (
        -d.aprovechables,
        -d.afinidad_pct,
        -(d.cupo_disponible if d.cupo_disponible is not None else -1),
        d.fecha_inicio is None,
        d.fecha_inicio or date.max,
        d.precio if d.precio is not None else float("inf"),
        d.id_programa_version_edicion,
    ))

    if destinos:
        destinos[0].recomendado = True
        destinos[0].motivo_recomendacion = _motivo_recomendado(destinos)

    return DestinosRecomendadosResponse(
        id_solicitud=solicitud.id_solicitud,
        id_alumno=dpa_origen.id_alumno,
        alumno_nombre=alumno.nombre if alumno else None,
        alumno_apellido=alumno.apellido if alumno else None,
        modulo_inicio_origen=modulo_inicio_snapshot,
        pendientes=pendientes,
        destinos=destinos,
    )
