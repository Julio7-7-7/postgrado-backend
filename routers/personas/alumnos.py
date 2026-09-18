from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.alumno import Alumno
from models.docente import Docente
from models.administrativo import Administrativo
from models.usuario_rol import UsuarioRol
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.programa_version_edicion import ProgramaVersionEdicion
from schemas.alumno import AlumnoCreate, AlumnoUpdate, AlumnoResponse, AlumnoBuscarResponse
from schemas.auth import UserResponse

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
    """Busca por nombre/apellido/CI/correo en alumnos, docentes y administrativos —
    para que el académico pueda reutilizar los datos de una persona que ya existe con
    otro perfil (docente/administrativo) en vez de volver a tipearlos al dar de alta
    un alumno nuevo."""
    patron = f"%{q.strip()}%"

    filas_alumnos = db.query(Alumno).filter(or_(
        Alumno.nombre.ilike(patron),
        Alumno.apellido.ilike(patron),
        Alumno.ci.ilike(patron),
        Alumno.correo.ilike(patron),
    )).order_by(Alumno.apellido, Alumno.nombre).limit(limit).all()

    filas_docentes = db.query(Docente).filter(or_(
        Docente.nombre.ilike(patron),
        Docente.apellido.ilike(patron),
        Docente.ci.ilike(patron),
        Docente.correo.ilike(patron),
    )).order_by(Docente.apellido, Docente.nombre).limit(limit).all()

    filas_administrativos = db.query(Administrativo).filter(or_(
        Administrativo.nombre.ilike(patron),
        Administrativo.apellido.ilike(patron),
        Administrativo.ci.ilike(patron),
        Administrativo.correo.ilike(patron),
    )).order_by(Administrativo.apellido, Administrativo.nombre).limit(limit).all()

    todos = [*filas_alumnos, *filas_docentes, *filas_administrativos]
    usuarios_ids = {r.id_usuario for r in todos if r.id_usuario}
    roles_por_usuario: dict[int, list[str]] = {}
    if usuarios_ids:
        for ur in db.query(UsuarioRol).options(joinedload(UsuarioRol.rol)).filter(
            UsuarioRol.id_usuario.in_(usuarios_ids)
        ).all():
            if ur.rol:
                roles_por_usuario.setdefault(ur.id_usuario, []).append(ur.rol.nombre)

    claves_vistas = set()
    respuestas = []
    for titular, es_alumno in [*[(a, True) for a in filas_alumnos], *[(d, False) for d in filas_docentes], *[(t, False) for t in filas_administrativos]]:
        clave = (titular.ci or "").lower() or (titular.correo or "").lower()
        if not clave or clave in claves_vistas:
            continue
        claves_vistas.add(clave)
        if es_alumno:
            id_alumno = titular.id_alumno
        else:
            id_alumno = next((a.id_alumno for a in filas_alumnos if a.ci == titular.ci), None)
        respuestas.append(
            AlumnoBuscarResponse(
                id_usuario=titular.id_usuario,
                email=titular.correo or "",
                ci=titular.ci,
                pasaporte=getattr(titular, "pasaporte", None),
                expedido=getattr(titular, "expedido", None),
                nombre=titular.nombre,
                apellido=titular.apellido,
                fecha_nacimiento=getattr(titular, "fecha_nacimiento", None),
                genero=getattr(titular, "genero", None),
                celular=titular.celular,
                direccion=getattr(titular, "direccion", None),
                roles=roles_por_usuario.get(titular.id_usuario, []),
                es_alumno=es_alumno,
                id_alumno=id_alumno,
            )
        )
    return respuestas[:limit]


@router.post("/", response_model=AlumnoResponse, status_code=201)
def crear(data: AlumnoCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.crear"))):
    if data.ci:
        if db.query(Alumno).filter(Alumno.ci == data.ci).first():
            raise HTTPException(status_code=400, detail="Ya existe un alumno con ese CI")
    if data.pasaporte:
        if db.query(Alumno).filter(Alumno.pasaporte == data.pasaporte).first():
            raise HTTPException(status_code=400, detail="Ya existe un alumno con ese pasaporte")
    if db.query(Alumno).filter(Alumno.correo == data.correo).first():
        raise HTTPException(status_code=400, detail="Ya existe un alumno con ese correo")
    nuevo = Alumno(**data.model_dump())
    db.add(nuevo)
    db.flush()

    # Aunque la persona ya tenga cuenta por otro perfil (docente/administrativo), NO se
    # vincula ni se le agrega el rol automáticamente: queda "sin cuenta" desde este
    # perfil hasta que el informático lo reapruebe en `POST /usuarios/asignar-credenciales`
    # (eso reutiliza la cuenta existente y reinicia la contraseña — ver ese endpoint).

    db.commit()
    db.refresh(nuevo)
    return nuevo


@router.get("/", response_model=list[AlumnoResponse])
def listar(
    q: str | None = Query(None, description="Filtro por nombre, apellido, CI o correo"),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("alumnos.ver")),
):
    query = db.query(Alumno)
    if q and q.strip():
        patron = f"%{q.strip()}%"
        query = query.filter(or_(
            Alumno.nombre.ilike(patron),
            Alumno.apellido.ilike(patron),
            Alumno.ci.ilike(patron),
            Alumno.correo.ilike(patron),
        ))
    return query.order_by(Alumno.apellido, Alumno.nombre).all()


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

    return db.query(Alumno).filter(Alumno.id_alumno.in_(ids_alumnos)).order_by(Alumno.apellido, Alumno.nombre).all()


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


@router.patch("/{id}", response_model=AlumnoResponse)
def editar(id: int, data: AlumnoUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("alumnos.editar"))):
    alumno = db.query(Alumno).filter(Alumno.id_alumno == id).first()
    if not alumno:
        raise HTTPException(status_code=404, detail="No encontrado")
    if data.ci:
        if db.query(Alumno).filter(Alumno.ci == data.ci, Alumno.id_alumno != id).first():
            raise HTTPException(status_code=400, detail="Ya existe un alumno con ese CI")
    if data.pasaporte:
        if db.query(Alumno).filter(Alumno.pasaporte == data.pasaporte, Alumno.id_alumno != id).first():
            raise HTTPException(status_code=400, detail="Ya existe un alumno con ese pasaporte")
    if data.correo:
        if db.query(Alumno).filter(Alumno.correo == data.correo, Alumno.id_alumno != id).first():
            raise HTTPException(status_code=400, detail="Ya existe un alumno con ese correo")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(alumno, key, value)
    db.commit()
    db.refresh(alumno)
    return alumno
