from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from datetime import date, datetime
import math
from database import get_db
from dependencies import get_current_user, require_permiso
from models.programa_version_edicion import ProgramaVersionEdicion
from models.programa_version import ProgramaVersion
from models.programa import Programa
from models.tipo_programa import TipoPrograma
from models.modulo import Modulo
from models.disposicion_horas import DisposicionHoras
from models.escala_calificacion import EscalaCalificacion
from models.plazo_calificacion import PlazoCalificacion
from models.plazo_entrega_fisica import PlazoEntregaFisica
from models.plazo_pago_modulo import PlazoPagoModulo
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.alumno import Alumno
from models.control_documentacion import ControlDocumentacion
from models.requisito import Requisito
from models.modalidad_academica import ModalidadAcademica
from models.carrera import Carrera
from models.persona import Persona
from routers._utils import nombre_usuario, nombres_usuarios_batch, fecha_limite_entrega_fisica, dias_totales_entrega_fisica
from schemas.programa_version_edicion import (
    ProgramaVersionEdicionCreate,
    ProgramaVersionEdicionUpdate,
    ProgramaVersionEdicionResponse,
    PaginatedProgramaVersionEdicionResponse,
)
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/programa-version-edicion",
    tags=["Programa Version Edicion"],
)

def calcular_semestre_anio(db: Session, id_programa_version: int) -> tuple[int, int]:
    ultima = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version == id_programa_version
    ).order_by(ProgramaVersionEdicion.edicion.desc()).first()

    if ultima:
        if ultima.semestre == 1:
            return (2, ultima.anio)
        else:
            return (1, ultima.anio + 1)

    ahora = datetime.now()
    semestre = 1 if ahora.month <= 6 else 2
    return (semestre, ahora.year)

def validar_cupo(id_programa_version: int, cupo_maximo: int | None, db: Session):
    if cupo_maximo is None:
        return
    pv = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa_version == id_programa_version
    ).first()
    if not pv:
        raise HTTPException(status_code=404, detail="Versión de programa no encontrada")
    programa = db.query(Programa).filter(Programa.id_programa == pv.id_programa).first()
    tipo = db.query(TipoPrograma).filter(TipoPrograma.id_tipo_programa == programa.id_tipo_programa).first()
    if tipo.cupo_minimo and cupo_maximo:
        if cupo_maximo < tipo.cupo_minimo:
            raise HTTPException(
                status_code=400,
                detail=f"El cupo máximo ({cupo_maximo}) no puede ser menor al cupo mínimo del tipo de programa ({tipo.cupo_minimo})"
            )

def obtener_tipo_programa(db: Session, id_programa_version: int) -> TipoPrograma:
    pv = db.query(ProgramaVersion).filter(
        ProgramaVersion.id_programa_version == id_programa_version
    ).first()
    if not pv:
        raise HTTPException(status_code=404, detail="Versión no encontrada")
    programa = db.query(Programa).filter(Programa.id_programa == pv.id_programa).first()
    if not programa:
        raise HTTPException(status_code=404, detail="Programa no encontrado")
    tipo = db.query(TipoPrograma).filter(TipoPrograma.id_tipo_programa == programa.id_tipo_programa).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="Tipo de programa no encontrado")
    return tipo

def validar_fechas(fecha_inicio: date | None, fecha_fin: date | None, tipo: TipoPrograma, *, es_historico: bool = False):
    hoy = date.today()

    if es_historico:
        pass
    elif fecha_inicio and fecha_inicio < hoy:
        raise HTTPException(
            status_code=400,
            detail="La fecha de inicio no puede ser anterior al día de hoy"
        )

    if fecha_inicio and fecha_fin:
        if fecha_fin <= fecha_inicio:
            raise HTTPException(
                status_code=400,
                detail="La fecha de fin debe ser posterior a la fecha de inicio"
            )

        if not es_historico and tipo.duracion_minima_dias:
            diff_dias = (fecha_fin - fecha_inicio).days

            if diff_dias < tipo.duracion_minima_dias:
                raise HTTPException(
                    status_code=400,
                    detail=f"La duración mínima para este tipo de programa ({tipo.nombre}) es de {tipo.duracion_minima_dias} día(s)"
                )

def validar_fecha_inicio_unica(db: Session, id_programa_version: int, fecha_inicio: date | None, excluir_id: int | None = None, *, es_historico: bool = False):
    if not fecha_inicio:
        return
    if es_historico:
        return
    query = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version == id_programa_version,
        ProgramaVersionEdicion.fecha_inicio == fecha_inicio
    )
    if excluir_id:
        query = query.filter(ProgramaVersionEdicion.id_programa_version_edicion != excluir_id)
    if query.first():
        raise HTTPException(
            status_code=400,
            detail=f"Ya existe una edición con fecha de inicio {fecha_inicio.strftime('%d/%m/%Y')} para esta versión"
        )

def validar_gestion_fecha(semestre: int | None, anio: int | None, fecha_inicio: date | None, *, es_historico: bool = False):
    if not semestre or not anio or not fecha_inicio or es_historico:
        return
    if semestre == 1 and fecha_inicio.month > 6:
        raise HTTPException(
            status_code=400,
            detail=f"El semestre 1 no coincide con la fecha {fecha_inicio.strftime('%d/%m/%Y')} que está en el segundo semestre"
        )
    if semestre == 2 and fecha_inicio.month <= 6:
        raise HTTPException(
            status_code=400,
            detail=f"El semestre 2 no coincide con la fecha {fecha_inicio.strftime('%d/%m/%Y')} que está en el primer semestre"
        )

def query_base(db):
    return db.query(ProgramaVersionEdicion).options(
        joinedload(ProgramaVersionEdicion.programa_version)
        .joinedload(ProgramaVersion.programa)
        .joinedload(Programa.tipo_programa),
        joinedload(ProgramaVersionEdicion.escala_calificacion).joinedload(EscalaCalificacion.tramos),
        joinedload(ProgramaVersionEdicion.disposicion_horas),
        joinedload(ProgramaVersionEdicion.plazo_calificacion),
    )

@router.post("/", response_model=ProgramaVersionEdicionResponse, status_code=201)
def crear(data: ProgramaVersionEdicionCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("ediciones.crear"))):
    validar_cupo(data.id_programa_version, data.cupo_maximo, db)
    tipo = obtener_tipo_programa(db, data.id_programa_version)
    validar_fechas(data.fecha_inicio, data.fecha_fin, tipo, es_historico=data.es_historico)
    validar_fecha_inicio_unica(db, data.id_programa_version, data.fecha_inicio, es_historico=data.es_historico)

    semestre = data.semestre if data.semestre else None
    anio = data.anio if data.anio else None
    if not semestre or not anio:
        semestre, anio = calcular_semestre_anio(db, data.id_programa_version)
    validar_gestion_fecha(semestre, anio, data.fecha_inicio, es_historico=data.es_historico)

    data_dict = data.model_dump(exclude={"semestre", "anio", "edicion", "estado"})
    if data.edicion:
        num_edicion = data.edicion
        existe = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version == data.id_programa_version,
            ProgramaVersionEdicion.edicion == data.edicion
        ).first()
        if existe:
            raise HTTPException(status_code=400, detail=f"Ya existe la edición #{data.edicion} para esta versión")
    else:
        num_edicion = db.query(ProgramaVersionEdicion).filter(
            ProgramaVersionEdicion.id_programa_version == data.id_programa_version
        ).count() + 1
    nueva = ProgramaVersionEdicion(
        **data_dict,
        edicion=num_edicion,
        semestre=semestre,
        anio=anio,
        estado="finalizado" if data.es_historico else "programado"
    )
    db.add(nueva)
    db.flush()

    modulos = db.query(Modulo).filter(
        Modulo.id_programa_version == data.id_programa_version,
        Modulo.estado == "activo"
    ).order_by(Modulo.sigla).all()

    if not modulos:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="No se puede crear la edición porque la versión no tiene módulos activos. Cree al menos un módulo activo primero."
        )

    # Mínimo de créditos exigido por el reglamento del tipo de programa (si
    # está configurado) — se valida acá, al lanzar la edición, porque es el
    # momento en que la versión "se congela" (sus módulos quedan bloqueados).
    # No aplica a ediciones históricas: son backfill de datos reales ya
    # dictados, no se les puede exigir retroactivamente una norma nueva.
    #
    # Se ancla la disposición de horas y la escala de calificación vigentes
    # en el momento de crear la edición (no se recalculan después): si la
    # norma cambia mientras esta edición sigue corriendo, sus créditos y la
    # clasificación de sus notas se siguen rigiendo por lo que tenía al
    # nacer — el mismo problema de retroactividad que ya corregimos para
    # los requisitos de beca, pero evitado de raíz con un ancla explícita
    # en vez de comparar fechas.
    if not data.es_historico:
        disposicion = db.query(DisposicionHoras).filter(
            DisposicionHoras.id_tipo_programa == tipo.id_tipo_programa,
            DisposicionHoras.estado == "activo",
        ).first()
        if disposicion:
            nueva.id_disposicion_horas = disposicion.id_disposicion_horas

        escala = db.query(EscalaCalificacion).filter(
            EscalaCalificacion.id_tipo_programa == tipo.id_tipo_programa,
            EscalaCalificacion.estado == "activo",
        ).first()
        if escala:
            nueva.id_escala_calificacion = escala.id_escala_calificacion

        plazo = db.query(PlazoCalificacion).filter(
            PlazoCalificacion.id_tipo_programa == tipo.id_tipo_programa,
            PlazoCalificacion.estado == "activo",
        ).first()
        if plazo:
            nueva.id_plazo_calificacion = plazo.id_plazo_calificacion

        plazo_entrega = db.query(PlazoEntregaFisica).filter(
            PlazoEntregaFisica.id_tipo_programa == tipo.id_tipo_programa,
            PlazoEntregaFisica.estado == "activo",
        ).first()
        if plazo_entrega:
            nueva.id_plazo_entrega_fisica = plazo_entrega.id_plazo_entrega_fisica

        plazo_pago = db.query(PlazoPagoModulo).filter(
            PlazoPagoModulo.id_tipo_programa == tipo.id_tipo_programa,
            PlazoPagoModulo.estado == "activo",
        ).first()
        if plazo_pago:
            nueva.id_plazo_pago_modulo = plazo_pago.id_plazo_pago_modulo

        if disposicion and disposicion.creditos_minimos:
            total_creditos = sum(m.creditos for m in modulos)
            if total_creditos < disposicion.creditos_minimos:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Los módulos activos de esta versión suman {total_creditos} créditos, "
                        f"pero el tipo de programa '{tipo.nombre}' exige un mínimo de "
                        f"{disposicion.creditos_minimos} créditos para lanzar una edición. "
                        f"Agregá o ajustá módulos antes de continuar."
                    ),
                )

    # Cada módulo hereda la modalidad de la edición al crearse (atajo para no
    # tener que setearla módulo por módulo) — queda guardada como valor propio
    # del módulo, así que un cambio posterior de modalidad en la edición NO
    # se propaga retroactivamente, y el módulo puede seguir editándose
    # individualmente (ver detalle_programa_modulo.py) para los casos reales
    # donde un módulo puntual se dicta distinto al resto de la edición.
    for orden, modulo in enumerate(modulos, start=1):
        detalle = DetalleProgramaModulo(
            id_programa_version_edicion=nueva.id_programa_version_edicion,
            id_modulo=modulo.id_modulo,
            orden=orden,
            modalidad=nueva.modalidad,
            estado="finalizado" if data.es_historico else "programado"
        )
        db.add(detalle)

    db.commit()
    db.refresh(nueva)
    return nueva

# Sin require_permiso("ediciones.ver") a propósito en la lectura — mismo
# criterio que programas.py/programa_version.py: catálogo no sensible,
# leído como referencia desde pantallas de otros roles (y /activas, abajo,
# ya era público del todo). ediciones.ver sigue gateando crear/editar y el
# ítem del navbar. Ver AGENTS.md.
@router.get("/", response_model=list[ProgramaVersionEdicionResponse])
def listar(programa_version_id: int | None = None, activas: bool | None = None, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    query = query_base(db)
    if programa_version_id:
        query = query.filter(ProgramaVersionEdicion.id_programa_version == programa_version_id)
    if activas:
        query = query.filter(ProgramaVersionEdicion.estado.in_(["programado", "en_curso", "reprogramado"]))
    query = query.order_by(ProgramaVersionEdicion.fecha_inicio.asc().nullslast())
    return query.all()

@router.get("/paginadas/", response_model=PaginatedProgramaVersionEdicionResponse)
def listar_paginadas(
    programa_version_id: int | None = Query(None, ge=1),
    activas: bool | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    query = query_base(db)
    if programa_version_id:
        query = query.filter(ProgramaVersionEdicion.id_programa_version == programa_version_id)
    if activas:
        query = query.filter(ProgramaVersionEdicion.estado.in_(["programado", "en_curso", "reprogramado"]))
    total = query.count()
    pages = math.ceil(total / per_page) if total else 0
    offset = (page - 1) * per_page
    items = query.order_by(ProgramaVersionEdicion.fecha_inicio.desc().nullslast()).offset(offset).limit(per_page).all()
    return PaginatedProgramaVersionEdicionResponse(
        items=items, total=total, page=page, per_page=per_page, pages=pages
    )

@router.get("/activas", response_model=list[ProgramaVersionEdicionResponse])
def listar_activas(db: Session = Depends(get_db)):
    return query_base(db).filter(
        ProgramaVersionEdicion.estado.in_(["programado", "en_curso", "reprogramado"])
    ).order_by(ProgramaVersionEdicion.fecha_inicio.asc().nullslast()).all()


@router.get("/buscar-postulantes")
def buscar_postulantes(
    q: str = Query("", max_length=100),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("documentos.revisar")),
):
    """Búsqueda global por apellido/nombre/CI sobre inscripciones activas, para
    encontrar rápido la inscripción de un alumno que cursa varias cosas en la
    unidad — cada hit trae el contexto de programa/edición + su fila completa
    de control de documentación, lista para abrir el diálogo de revisión."""
    if not q or len(q.strip()) < 2:
        return []

    like = f"%{q.strip()}%"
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
        return []

    alumnos_map, modalidades_map, carreras_map, controles_por_detalle, requisitos_map, nombres_usuario = _mapas_postulantes(db, detalles)

    pve_ids = {d.id_programa_version_edicion for d in detalles}
    ediciones = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion.in_(pve_ids)
    ).all()
    edicion_por_id = {e.id_programa_version_edicion: e for e in ediciones}

    resultado = []
    for detalle in detalles:
        fila = _serializar_postulante(db, detalle, alumnos_map, modalidades_map, carreras_map, controles_por_detalle, requisitos_map, nombres_usuario)
        e = edicion_por_id.get(detalle.id_programa_version_edicion)
        pv = e.programa_version if e else None
        programa = pv.programa if pv else None
        resultado.append({
            **fila,
            "id_programa_version_edicion": detalle.id_programa_version_edicion,
            "programa": programa.nombre_programa if programa else "Programa",
            "tipo_programa": programa.tipo_programa.nombre if programa and programa.tipo_programa else "",
            "edicion_numero": e.edicion if e else None,
            "edicion_anio": e.anio if e else None,
            "edicion_semestre": e.semestre if e else None,
            "edicion_estado": e.estado if e else None,
        })

    return resultado


@router.get("/{id}", response_model=ProgramaVersionEdicionResponse)
def obtener(id: int, db: Session = Depends(get_db)):
    # Sin get_current_user a propósito — la postulación pública necesita leer
    # el detalle de la edición antes de que exista cuenta. Mismo criterio que
    # /activas (ya pública) en este mismo router.
    pve = query_base(db).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="No encontrado")
    return pve

@router.patch("/{id}", response_model=ProgramaVersionEdicionResponse)
def editar(id: int, data: ProgramaVersionEdicionUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("ediciones.editar"))):
    pve = query_base(db).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="No encontrado")

    if data.cupo_maximo is not None:
        validar_cupo(pve.id_programa_version, data.cupo_maximo, db)

    update_data = data.model_dump(exclude_unset=True)
    tiene_fechas = "fecha_inicio" in update_data or "fecha_fin" in update_data
    historico = update_data.get("es_historico", pve.es_historico)

    if tiene_fechas:
        tipo = obtener_tipo_programa(db, pve.id_programa_version)
        fecha_inicio = update_data.get("fecha_inicio", pve.fecha_inicio)
        fecha_fin = update_data.get("fecha_fin", pve.fecha_fin)
        validar_fechas(fecha_inicio, fecha_fin, tipo, es_historico=historico)
        if "fecha_inicio" in update_data:
            validar_fecha_inicio_unica(db, pve.id_programa_version, fecha_inicio, excluir_id=id, es_historico=historico)

    if "semestre" in update_data or "anio" in update_data or "fecha_inicio" in update_data:
        semestre = update_data.get("semestre", pve.semestre)
        anio = update_data.get("anio", pve.anio)
        fecha_inicio = update_data.get("fecha_inicio", pve.fecha_inicio)
        validar_gestion_fecha(semestre, anio, fecha_inicio, es_historico=historico)

    # Sellado: una vez marcada como histórica, no se puede desmarcar.
    if "es_historico" in update_data and pve.es_historico and not update_data["es_historico"]:
        raise HTTPException(
            status_code=400,
            detail="Una edición marcada como histórica no se puede desmarcar",
        )

    for key, value in update_data.items():
        setattr(pve, key, value)

    # Regla: es_historico → siempre finalizada y sus módulos finalizados (no se vuelve a ofertar).
    if pve.es_historico:
        pve.estado = "finalizado"
        for dpm in pve.detalles_modulo:
            if dpm.estado != "finalizado":
                dpm.estado = "finalizado"

    db.commit()
    pve = query_base(db).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id
    ).first()
    return pve


def _serializar_postulante(
    db: Session,
    detalle: DetalleProgramaAlumno,
    alumnos_map: dict,
    modalidades_map: dict,
    carreras_map: dict,
    controles_por_detalle: dict,
    requisitos_map: dict,
    nombres_usuario: dict | None = None,
) -> dict:
    alumno = alumnos_map.get(detalle.id_alumno)
    modalidad = modalidades_map.get(detalle.id_modalidad_academica)
    fecha_limite = fecha_limite_entrega_fisica(detalle)
    controles = controles_por_detalle.get(detalle.id_detalle_programa_alumno, [])

    total_docs = len(controles)
    docs_ok = sum(1 for c in controles if c.estado in ("aceptado",))

    control_data = []
    for c in controles:
        requisito = requisitos_map.get(c.id_requisito)
        revisado_por = (
            nombres_usuario.get(c.revisado_por_id_usuario)
            if nombres_usuario is not None
            else nombre_usuario(db, c.revisado_por_id_usuario)
        )
        control_data.append({
            "id_control_documentacion": c.id_control_documentacion,
            "id_requisito": c.id_requisito,
            "origen": c.origen,
            "estado": c.estado,
            "url_documento": c.url_documento,
            "fecha_entrega": str(c.fecha_entrega) if c.fecha_entrega else None,
            "fecha_revision": str(c.fecha_revision) if c.fecha_revision else None,
            "revisado_por_id_usuario": c.revisado_por_id_usuario,
            "revisado_por": revisado_por,
            "observaciones": c.observaciones,
            "requisito_nombre": requisito.nombre if requisito else f"Requisito #{c.id_requisito}",
        })

    return {
        "id_detalle_programa_alumno": detalle.id_detalle_programa_alumno,
        "id_modalidad_academica": detalle.id_modalidad_academica,
        "nombre_modalidad": modalidad.nombre_modalidad if modalidad else "N/A",
        "id_carrera": detalle.id_carrera,
        "carrera": (carreras_map.get(detalle.id_carrera).nombre
                    if detalle.id_carrera and detalle.id_carrera in carreras_map else None),
        "estado": detalle.estado,
        "fecha_inscripcion": str(detalle.fecha_inscripcion) if detalle.fecha_inscripcion else None,
        "id_tipo_descuento": detalle.id_tipo_descuento,
        "descuento_aplicado": float(detalle.descuento_aplicado) if detalle.descuento_aplicado else 0,
        "inscripcion_confirmada": detalle.inscripcion_confirmada,
        "beca_confirmada": detalle.beca_confirmada,
        "carpeta_fisica_recibida": detalle.carpeta_fisica_recibida,
        "fecha_limite_carpeta_fisica": str(fecha_limite) if fecha_limite else None,
        "dias_restantes_carpeta_fisica": (fecha_limite - date.today()).days if fecha_limite else None,
        "dias_totales_plazo_carpeta_fisica": dias_totales_entrega_fisica(detalle),
        "numero_formulario_descuento": detalle.numero_formulario_descuento,
        "modulo_inicio": detalle.modulo_inicio,
        "alumno": {
            "id_alumno": alumno.id_alumno if alumno else None,
            "nombre": alumno.nombre if alumno else "N/A",
            "apellido": alumno.apellido if alumno else "N/A",
            "ci": alumno.ci if alumno else None,
            "correo": alumno.correo if alumno else None,
            "numero_registro": alumno.numero_registro if alumno else None,
        } if alumno else None,
        "control_documentacion": control_data,
        "docs_completados": docs_ok,
        "docs_total": total_docs,
    }


def _mapas_postulantes(db: Session, detalles: list[DetalleProgramaAlumno]) -> tuple[dict, dict, dict, dict, dict, dict]:
    alumno_ids = {d.id_alumno for d in detalles}
    modalidad_ids = {d.id_modalidad_academica for d in detalles}
    carrera_ids = {d.id_carrera for d in detalles if d.id_carrera}
    detalle_ids = [d.id_detalle_programa_alumno for d in detalles]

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

    carreras_map = {
        c.id_carrera: c
        for c in db.query(Carrera).filter(Carrera.id_carrera.in_(carrera_ids)).all()
    } if carrera_ids else {}

    controles_all = db.query(ControlDocumentacion).filter(
        ControlDocumentacion.id_detalle_programa_alumno.in_(detalle_ids)
    ).all()

    controles_por_detalle: dict[int, list[ControlDocumentacion]] = {}
    requisito_ids = set()
    for c in controles_all:
        controles_por_detalle.setdefault(c.id_detalle_programa_alumno, []).append(c)
        requisito_ids.add(c.id_requisito)

    requisitos_map = {
        r.id_requisito: r
        for r in db.query(Requisito).filter(Requisito.id_requisito.in_(requisito_ids)).all()
    } if requisito_ids else {}

    revisor_ids = {c.revisado_por_id_usuario for c in controles_all if c.revisado_por_id_usuario}
    nombres_usuario = nombres_usuarios_batch(db, revisor_ids)

    return alumnos_map, modalidades_map, carreras_map, controles_por_detalle, requisitos_map, nombres_usuario


@router.get("/{id}/postulantes")
def postulantes_por_edicion(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("documentos.revisar"))):
    pve = db.query(ProgramaVersionEdicion).filter(
        ProgramaVersionEdicion.id_programa_version_edicion == id
    ).first()
    if not pve:
        raise HTTPException(status_code=404, detail="Edición no encontrada")

    detalles = db.query(DetalleProgramaAlumno).filter(
        DetalleProgramaAlumno.id_programa_version_edicion == id
    ).all()

    if not detalles:
        return []

    alumnos_map, modalidades_map, carreras_map, controles_por_detalle, requisitos_map, nombres_usuario = _mapas_postulantes(db, detalles)

    return [
        _serializar_postulante(db, detalle, alumnos_map, modalidades_map, carreras_map, controles_por_detalle, requisitos_map, nombres_usuario)
        for detalle in detalles
    ]
