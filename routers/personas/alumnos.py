from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from database import get_db
from dependencies import get_current_user, require_permiso
from models.alumno import Alumno
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from models.detalle_programa_alumno import DetalleProgramaAlumno
from models.programa_version_edicion import ProgramaVersionEdicion
from schemas.alumno import AlumnoCreate, AlumnoUpdate, AlumnoResponse
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/alumnos",
    tags=["Alumnos"],
    dependencies=[Depends(get_current_user)]
)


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

    # Caso C: si la persona ya tiene una cuenta (p. ej. docente con usuario), el perfil
    # Alumno se vincula a esa misma cuenta y se agrega el rol alumno automáticamente.
    usuario_existente = db.query(Usuario).filter(Usuario.email == nuevo.correo).first()
    if usuario_existente:
        nuevo.id_usuario = usuario_existente.id_usuario
        rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
        if rol_alumno:
            ya_tiene_rol = db.query(UsuarioRol).filter(
                UsuarioRol.id_usuario == usuario_existente.id_usuario,
                UsuarioRol.id_rol == rol_alumno.id_rol,
            ).first()
            if not ya_tiene_rol:
                db.add(UsuarioRol(
                    id_usuario=usuario_existente.id_usuario,
                    id_rol=rol_alumno.id_rol,
                    rol_activo=True,
                ))

    db.commit()
    db.refresh(nuevo)
    return nuevo


from sqlalchemy import or_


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
