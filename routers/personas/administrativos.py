from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.administrativo import Administrativo
from models.alumno import Alumno
from models.docente import Docente
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from schemas.administrativo import (
    AdministrativoCreate,
    AdministrativoUpdate,
    AdministrativoResponse,
    AdministrativoBuscarResponse,
)
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/administrativos",
    tags=["Administrativos"],
    dependencies=[Depends(get_current_user)]
)

@router.get("/buscar", response_model=list[AdministrativoBuscarResponse])
def buscar_personas(
    q: str = Query(..., min_length=1, max_length=80),
    limit: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.crear")),
):
    patron = f"%{q.strip()}%"

    filas_administrativos = db.query(Administrativo).filter(or_(
        Administrativo.nombre.ilike(patron),
        Administrativo.apellido.ilike(patron),
        Administrativo.ci.ilike(patron),
        Administrativo.correo.ilike(patron),
    )).order_by(Administrativo.apellido, Administrativo.nombre).limit(limit).all()

    filas_docentes = db.query(Docente).filter(or_(
        Docente.nombre.ilike(patron),
        Docente.apellido.ilike(patron),
        Docente.ci.ilike(patron),
        Docente.correo.ilike(patron),
    )).order_by(Docente.apellido, Docente.nombre).limit(limit).all()

    filas_alumnos = db.query(Alumno).filter(or_(
        Alumno.nombre.ilike(patron),
        Alumno.apellido.ilike(patron),
        Alumno.ci.ilike(patron),
        Alumno.correo.ilike(patron),
    )).order_by(Alumno.apellido, Alumno.nombre).limit(limit).all()

    todos = [*filas_administrativos, *filas_docentes, *filas_alumnos]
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
    for titular, es_administrativo in [*[(t, True) for t in filas_administrativos], *[(d, False) for d in filas_docentes], *[(a, False) for a in filas_alumnos]]:
        clave = (titular.ci or "").lower() or (titular.correo or "").lower()
        if not clave or clave in claves_vistas:
            continue
        claves_vistas.add(clave)
        if es_administrativo:
            id_administrativo = titular.id_administrativo
        else:
            id_administrativo = next((t.id_administrativo for t in filas_administrativos if t.ci == titular.ci), None)
        respuestas.append(
            AdministrativoBuscarResponse(
                id_usuario=titular.id_usuario,
                email=titular.correo or "",
                ci=titular.ci,
                expedido=getattr(titular, "expedido", None),
                nombre=titular.nombre,
                apellido=titular.apellido,
                celular=titular.celular,
                roles=roles_por_usuario.get(titular.id_usuario, []),
                es_administrativo=es_administrativo,
                id_administrativo=id_administrativo,
            )
        )
    return respuestas[:limit]

def _serializar(admin: Administrativo) -> AdministrativoResponse:
    return AdministrativoResponse.model_validate(admin)

@router.post("/", response_model=AdministrativoResponse, status_code=201)
def crear(
    data: AdministrativoCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.crear")),
):
    email_norm = data.correo.strip().lower()

    existente = db.query(Administrativo).filter(
        (Administrativo.ci == data.ci) | (Administrativo.correo == email_norm)
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un administrativo con ese CI o correo")

    nuevo = Administrativo(
        ci=data.ci,
        expedido=data.expedido,
        nombre=data.nombre,
        apellido=data.apellido,
        cargo=data.cargo,
        correo=email_norm,
        celular=data.celular,
        estado=data.estado,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return _serializar(nuevo)

@router.get("/", response_model=list[AdministrativoResponse])
def listar(
    estado: str | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.ver")),
):
    query = db.query(Administrativo)
    if estado:
        query = query.filter(Administrativo.estado == estado)
    administrativos = query.order_by(Administrativo.apellido, Administrativo.nombre).all()
    return [_serializar(a) for a in administrativos]

@router.get("/{id}", response_model=AdministrativoResponse)
def obtener(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.ver")),
):
    admin = db.query(Administrativo).filter(Administrativo.id_administrativo == id).first()
    if not admin:
        raise HTTPException(status_code=404, detail="No encontrado")
    return _serializar(admin)

@router.patch("/{id}", response_model=AdministrativoResponse)
def editar(
    id: int,
    data: AdministrativoUpdate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.editar")),
):
    admin = db.query(Administrativo).filter(Administrativo.id_administrativo == id).first()
    if not admin:
        raise HTTPException(status_code=404, detail="No encontrado")

    cambios = data.model_dump(exclude_unset=True)

    if "ci" in cambios or "correo" in cambios:
        filtros = []
        if "ci" in cambios:
            filtros.append(Administrativo.ci == cambios["ci"])
        if "correo" in cambios:
            filtros.append(Administrativo.correo == cambios["correo"])
        existente = db.query(Administrativo).filter(
            or_(*filtros), Administrativo.id_administrativo != id
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe otro administrativo con ese CI o correo")

    # Si cambia el correo, debe mantenerse sincronizado con el Usuario de login
    # asociado al administrativo (su email es el que se usa para acceder al sistema).
    if "correo" in cambios:
        nuevo_correo = cambios["correo"]
        otro_usuario = db.query(Usuario).filter(
            Usuario.email == nuevo_correo,
            Usuario.id_usuario != admin.id_usuario,
        ).first()
        if otro_usuario:
            raise HTTPException(
                status_code=400,
                detail="Ese correo ya está asociado a otro usuario del sistema",
            )
        if admin.id_usuario:
            usuario_admin = db.query(Usuario).filter(Usuario.id_usuario == admin.id_usuario).first()
            if usuario_admin:
                usuario_admin.email = nuevo_correo

    for key, value in cambios.items():
        setattr(admin, key, value)

    db.commit()
    db.refresh(admin)
    return _serializar(admin)

@router.patch("/{id}/cambiar-estado", response_model=AdministrativoResponse)
def cambiar_estado(
    id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.editar")),
):
    admin = db.query(Administrativo).filter(Administrativo.id_administrativo == id).first()
    if not admin:
        raise HTTPException(status_code=404, detail="No encontrado")
    admin.estado = "inactivo" if admin.estado == "activo" else "activo"
    db.commit()
    db.refresh(admin)
    return _serializar(admin)