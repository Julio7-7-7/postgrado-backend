from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.alumno import Alumno
from models.persona import Persona
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.programa_version_edicion import ProgramaVersionEdicion
from schemas.alumno import AlumnoCreate, AlumnoUpdate, AlumnoResponse, AlumnoBuscarResponse
from schemas.auth import UserResponse
from routers.personas._persona_utils import resolver_o_crear_persona, _roles_de_personas_batch
from routers.pagos.matriz import clasificar_historial_deuda

router = APIRouter(
    prefix="/alumnos",
    tags=["Alumnos"],
    dependencies=[Depends(get_current_user)]
)


@router.get("/buscar", response_model=list[AlumnoBuscarResponse])
def buscar_personas(
    q: str = Query(..., min_length=1, max_length=80),
    limit: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.crear")),
):
    """Busca por nombre/apellido/CI/correo entre TODAS las personas — para que
    el académico pueda reutilizar los datos de una persona que ya existe con
    otro perfil (docente/administrativo) en vez de volver a tipearlos al dar
    de alta un alumno nuevo."""
    patron = f"%{q.strip()}%"
    personas = db.query(Persona).outerjoin(
        Alumno, Persona.id_persona == Alumno.id_persona
    ).options(
        joinedload(Persona.alumno), joinedload(Persona.docente), joinedload(Persona.administrativo),
    ).filter(or_(
        Persona.nombre.ilike(patron),
        Persona.apellido.ilike(patron),
        Persona.ci.ilike(patron),
        Persona.correo.ilike(patron),
        Persona.celular.ilike(patron),
        Alumno.numero_registro.ilike(patron),
    )).order_by(Persona.apellido, Persona.nombre).limit(limit).all()

    roles_map = _roles_de_personas_batch(db, personas)
    return [
        AlumnoBuscarResponse(
            id_usuario=p.id_usuario,
            email=p.correo,
            ci=p.ci,
            pasaporte=p.pasaporte,
            expedido=p.expedido,
            nombre=p.nombre,
            apellido=p.apellido,
            fecha_nacimiento=p.fecha_nacimiento,
            genero=p.genero,
            celular=p.celular,
            direccion=p.direccion,
            roles=roles_map.get(p.id_usuario, []),
            es_alumno=p.alumno is not None,
            id_alumno=p.alumno.id_alumno if p.alumno else None,
        )
        for p in personas
    ]


@router.post("/", response_model=AlumnoResponse, status_code=201)
def crear(data: AlumnoCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.crear"))):
    persona = resolver_o_crear_persona(db, data, data.confirmar_vinculo)

    if persona.alumno:
        raise HTTPException(status_code=400, detail="Esa persona ya tiene un perfil de alumno")

    # Aunque la persona ya tenga cuenta por otro perfil (docente/administrativo), NO se
    # le agrega el rol alumno automáticamente: queda "sin cuenta" desde este perfil hasta
    # que el informático lo reapruebe en `POST /usuarios/asignar-credenciales` (eso
    # reutiliza la cuenta existente y reinicia la contraseña — ver ese endpoint).
    nuevo = Alumno(id_persona=persona.id_persona, numero_registro=data.numero_registro)
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return nuevo


@router.get("/", response_model=list[AlumnoResponse])
def listar(
    q: str | None = Query(None, description="Filtro por nombre, apellido, CI o correo"),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    query = db.query(Alumno).join(Persona, Alumno.id_persona == Persona.id_persona)
    if q and q.strip():
        patron = f"%{q.strip()}%"
        query = query.filter(or_(
            Persona.nombre.ilike(patron),
            Persona.apellido.ilike(patron),
            Persona.ci.ilike(patron),
            Persona.correo.ilike(patron),
            Persona.celular.ilike(patron),
            Alumno.numero_registro.ilike(patron),
        ))
    return query.order_by(Persona.apellido, Persona.nombre).all()


@router.get("/por-periodo", response_model=list[AlumnoResponse])
def listar_por_periodo(
    anio: int = Query(..., description="Año del período"),
    semestre: int | None = Query(None, description="Semestre (1 o 2)"),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver"))
):
    ids_detalles = db.query(DetalleProgramaAlumno.id_alumno).join(
        ProgramaVersionEdicion,
        DetalleProgramaAlumno.id_programa_version_edicion == ProgramaVersionEdicion.id_programa_version_edicion
    ).filter(
        ProgramaVersionEdicion.anio == anio
    )
    if semestre is not None:
        ids_detalles = ids_detalles.filter(ProgramaVersionEdicion.semestre == semestre)

    ids_alumnos = [r[0] for r in ids_detalles.all()]
    if not ids_alumnos:
        return []

    return db.query(Alumno).join(Persona, Alumno.id_persona == Persona.id_persona).filter(
        Alumno.id_alumno.in_(ids_alumnos)
    ).order_by(Persona.apellido, Persona.nombre).all()


@router.get("/mi-perfil", response_model=AlumnoResponse)
def mi_perfil(db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")
    alumno = db.query(Alumno).filter(Alumno.id_alumno == current_user.id_profile).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="Perfil de alumno no encontrado")
    return alumno


@router.get("/{id}", response_model=AlumnoResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.ver"))):
    alumno = db.query(Alumno).filter(Alumno.id_alumno == id).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="No encontrado")
    return alumno


@router.get("/{id}/historial-deuda")
def historial_deuda(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    """Alerta de historial de deuda al re-inscribirse (SCRUM-18): clasifica
    las inscripciones retiradas de este alumno en CUALQUIER programa/edición.
    Solo consulta, no bloquea nada por sí sola — el bloqueo real vive en
    _verificar_historial_deuda (routers/inscripciones/detalle_alumno.py),
    llamada por los endpoints que crean una inscripción nueva.
    Acceso dual: un admin con 'alumnos.ver' puede consultar cualquier alumno
    (lo usan inscribir-alumno/empezar-incorporacion); el propio alumno puede
    consultar SU PROPIO historial sin ese permiso (lo usa el portal self-service,
    rol 'alumno', que nunca tiene 'alumnos.ver')."""
    es_propio = current_user.profile_type == "alumno" and current_user.id_profile == id
    tiene_permiso = any(p.codigo == "alumnos.ver" for p in current_user.permisos)
    if not es_propio and not tiene_permiso:
        raise HTTPException(status_code=403, detail="Permiso denegado: se requiere 'alumnos.ver'")
    if not db.query(Alumno).filter(Alumno.id_alumno == id).first():
        raise HTTPException(status_code=404, detail="Alumno no encontrado")
    return clasificar_historial_deuda(db, id)


@router.patch("/mi-perfil", response_model=AlumnoResponse)
def editar_mi_perfil(data: AlumnoUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    """Autoedición: el propio alumno corrige sus datos personales (paso
    'Verificá tu información' de /alumnos/inscribir/:id) — mismas reglas y
    validaciones de unicidad que editar() admin, solo que resuelto por
    current_user en vez de un id arbitrario."""
    if current_user.profile_type != "alumno" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un alumno")
    alumno = db.query(Alumno).filter(Alumno.id_alumno == current_user.id_profile).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="Perfil de alumno no encontrado")

    cambios = data.model_dump(exclude_unset=True)
    cambios.pop("numero_registro", None)
    persona = alumno.persona

    if "ci" in cambios and cambios["ci"]:
        if db.query(Persona).filter(Persona.ci == cambios["ci"], Persona.id_persona != persona.id_persona).first():
            raise HTTPException(status_code=400, detail="Ya existe una persona con ese CI")
    if "pasaporte" in cambios and cambios["pasaporte"]:
        if db.query(Persona).filter(Persona.pasaporte == cambios["pasaporte"], Persona.id_persona != persona.id_persona).first():
            raise HTTPException(status_code=400, detail="Ya existe una persona con ese pasaporte")
    if "correo" in cambios and cambios["correo"]:
        if db.query(Persona).filter(Persona.correo == cambios["correo"], Persona.id_persona != persona.id_persona).first():
            raise HTTPException(status_code=400, detail="Ya existe una persona con ese correo")

    for key, value in cambios.items():
        setattr(persona, key, value)

    db.commit()
    db.refresh(alumno)
    return alumno


@router.patch("/{id}", response_model=AlumnoResponse)
def editar(id: int, data: AlumnoUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.editar"))):
    alumno = db.query(Alumno).filter(Alumno.id_alumno == id).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="No encontrado")

    cambios = data.model_dump(exclude_unset=True)
    tiene_numero_registro = "numero_registro" in cambios
    numero_registro = cambios.pop("numero_registro", None)
    persona = alumno.persona

    if "ci" in cambios and cambios["ci"]:
        if db.query(Persona).filter(Persona.ci == cambios["ci"], Persona.id_persona != persona.id_persona).first():
            raise HTTPException(status_code=400, detail="Ya existe una persona con ese CI")
    if "pasaporte" in cambios and cambios["pasaporte"]:
        if db.query(Persona).filter(Persona.pasaporte == cambios["pasaporte"], Persona.id_persona != persona.id_persona).first():
            raise HTTPException(status_code=400, detail="Ya existe una persona con ese pasaporte")
    if "correo" in cambios and cambios["correo"]:
        if db.query(Persona).filter(Persona.correo == cambios["correo"], Persona.id_persona != persona.id_persona).first():
            raise HTTPException(status_code=400, detail="Ya existe una persona con ese correo")

    if tiene_numero_registro:
        alumno.numero_registro = numero_registro
    for key, value in cambios.items():
        setattr(persona, key, value)

    db.commit()
    db.refresh(alumno)
    return alumno
