from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, func
from database import get_db
from dependencies import get_current_user, require_permiso
from models.administrativo import Administrativo
from models.alumno import Alumno
from models.docente import Docente
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from schemas.administrativo import (
    AdministrativoCreate,
    AdministrativoUpdate,
    AdministrativoResponse,
    AdministrativoBuscarResponse,
)
from schemas.auth import UserResponse
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

router = APIRouter(
    prefix="/administrativos",
    tags=["Administrativos"],
    dependencies=[Depends(get_current_user)]
)

def _roles_desde_ids(db: Session, roles_ids: list[int]) -> dict[int, Rol]:
    roles_map: dict[int, Rol] = {}
    if roles_ids:
        roles_map = {r.id_rol: r for r in db.query(Rol).filter(Rol.id_rol.in_(roles_ids)).all()}
        for id_rol in roles_ids:
            if id_rol not in roles_map:
                raise HTTPException(status_code=400, detail=f"Rol {id_rol} no encontrado")
    return roles_map

def _asignar_roles(db: Session, id_usuario: int, roles_ids: list[int]) -> None:
    # Un usuario puede tener varios roles; solo se agregan los indicados (sin quitar los existentes).
    for id_rol in dict.fromkeys(roles_ids):
        existe = db.query(UsuarioRol).filter(
            UsuarioRol.id_usuario == id_usuario,
            UsuarioRol.id_rol == id_rol,
        ).first()
        if not existe:
            db.add(UsuarioRol(id_usuario=id_usuario, id_rol=id_rol, rol_activo=True))

# Roles con acceso de superadministrador: nunca deben quedar sin un titular activo.
ROLES_SUPERADMIN = {"adm_informatico", "Adm Informatico"}

def _reemplazar_roles(db: Session, id_usuario: int, roles_ids: list[int]) -> None:
    # Reemplaza EL CONJUNTO COMPLETO de roles del usuario (rotación libre: si se agrega
    # un cargo nuevo al sistema, ese rol ya queda disponible sin tocar este código).
    roles_map = _roles_desde_ids(db, roles_ids)
    nuevos_nombres = {r.nombre for r in roles_map.values()}
    nuevos_ids = set(roles_map.keys())

    # El rol base alumno (cuenta de estudiante) se mantiene SIEMPRE: invariante del alta.
    rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
    if rol_alumno:
        nuevos_ids.add(rol_alumno.id_rol)

    actuales = {
        ur.id_rol: ur
        for ur in db.query(UsuarioRol).filter(UsuarioRol.id_usuario == id_usuario).all()
    }
    nombres_actuales = {
        r.id_rol: r.nombre
        for r in db.query(Rol).filter(Rol.id_rol.in_(actuales.keys())).all()
    }

    # Guardia: que al reemplazar no se quede el sistema sin ningún superadministrador activo.
    quita_super = [
        id_rol for id_rol, nombre in nombres_actuales.items()
        if id_rol not in nuevos_ids and nombre in ROLES_SUPERADMIN
    ]
    if quita_super:
        activos = (
            db.query(func.count(func.distinct(UsuarioRol.id_usuario)))
            .select_from(UsuarioRol)
            .join(Rol, UsuarioRol.id_rol == Rol.id_rol)
            .filter(Rol.nombre.in_(ROLES_SUPERADMIN), UsuarioRol.rol_activo == True)
            .scalar()
        )
        if activos <= 1:
            raise HTTPException(
                status_code=400,
                detail="Debe quedar al menos un admin informático activo en el sistema",
            )

    for id_rol in actuales:
        if id_rol not in nuevos_ids:
            db.query(UsuarioRol).filter(
                UsuarioRol.id_usuario == id_usuario,
                UsuarioRol.id_rol == id_rol,
            ).delete(synchronize_session=False)

    _asignar_roles(db, id_usuario, list(nuevos_ids))

@router.get("/buscar", response_model=list[AdministrativoBuscarResponse])
def buscar_personas(
    q: str = Query(..., min_length=1, max_length=80),
    limit: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.crear")),
):
    patron = f"%{q.strip()}%"
    usuarios = (
        db.query(Usuario)
        .options(
            joinedload(Usuario.usuario_roles),
            joinedload(Usuario.alumno),
            joinedload(Usuario.docente),
            joinedload(Usuario.administrativo),
        )
        .outerjoin(Usuario.alumno)
        .outerjoin(Usuario.docente)
        .outerjoin(Usuario.administrativo)
        .filter(
            or_(
                Usuario.email.ilike(patron),
                Usuario.alumno.has(nombre=patron),
                Usuario.alumno.has(apellido=patron),
                Usuario.alumno.has(ci=patron),
                Usuario.docente.has(nombre=patron),
                Usuario.docente.has(apellido=patron),
                Usuario.docente.has(ci=patron),
                Usuario.administrativo.has(nombre=patron),
                Usuario.administrativo.has(apellido=patron),
                Usuario.administrativo.has(ci=patron),
            )
        )
        .order_by(
            func.coalesce(Alumno.apellido, Docente.apellido, Administrativo.apellido, ''),
            func.coalesce(Alumno.nombre, Docente.nombre, Administrativo.nombre, ''),
        )
        .limit(limit)
        .all()
    )

    respuestas = []
    for u in usuarios:
        perfil = u.administrativo or u.docente or u.alumno
        respuestas.append(
            AdministrativoBuscarResponse(
                id_usuario=u.id_usuario,
                email=u.email,
                ci=perfil.ci if perfil else None,
                extension=getattr(perfil, "extension", None) if perfil else None,
                nombre=perfil.nombre if perfil else None,
                apellido=perfil.apellido if perfil else None,
                celular=getattr(perfil, "celular", None) if perfil else None,
                roles=[r.nombre for r in u.roles],
                es_administrativo=u.administrativo is not None,
                id_administrativo=u.administrativo.id_administrativo if u.administrativo else None,
            )
        )
    return respuestas

def _serializar(admin: Administrativo) -> AdministrativoResponse:
    resp = AdministrativoResponse.model_validate(admin)
    resp.roles = [r.nombre for r in admin.usuario.roles] if admin.usuario else []
    return resp

@router.post("/", response_model=AdministrativoResponse, status_code=201)
def crear(
    data: AdministrativoCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.crear")),
):
    if not data.roles:
        raise HTTPException(status_code=400, detail="Seleccioná al menos un rol administrativo")

    email_norm = data.correo.strip().lower()

    existente = db.query(Administrativo).filter(
        (Administrativo.ci == data.ci) | (Administrativo.correo == email_norm)
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un administrativo con ese CI o correo")

    roles_map = _roles_desde_ids(db, data.roles)

    password_inicial = None
    usuario_creado = False

    usuario_por_email = db.query(Usuario).filter(Usuario.email == email_norm).first()
    if data.id_usuario:
        usuario = db.query(Usuario).filter(Usuario.id_usuario == data.id_usuario).first()
        if not usuario:
            raise HTTPException(status_code=400, detail="El usuario a vincular no existe")
        if usuario_por_email and usuario_por_email.id_usuario != usuario.id_usuario:
            raise HTTPException(status_code=400, detail="Ese correo ya está asociado a otro usuario del sistema")
    elif usuario_por_email:
        usuario = usuario_por_email
    else:
        # Solo al crear un usuario nuevo la CI no puede repetirse en otro perfil;
        # al vincular una persona ya existente (caso 2) es justamente ese perfil el que se vincula.
        for Model, label in [(Alumno, "alumno"), (Docente, "docente"), (Administrativo, "administrativo")]:
            dup = db.query(Model).filter(Model.ci == data.ci).first()
            if dup:
                raise HTTPException(status_code=400, detail=f"La CI ya está registrada en perfiles de tipo {label}")

        password_inicial = data.ci
        usuario = Usuario(
            email=email_norm,
            password_hash=pwd_context.hash(password_inicial),
            activo=True,
            must_change_password=True,
        )
        db.add(usuario)
        db.flush()
        usuario_creado = True

        # Rol base alumno SIEMPRE se agrega a todo usuario nuevo (igual que crear usuario).
        # El form ya puede incluir el base en data.roles; se unifican en un set para no
        # violar la PK (usuario_roles.id_usuario, id_rol) con el mismo rol repetido.
        rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
        roles_finales = list(dict.fromkeys([*data.roles, rol_alumno.id_rol])) if rol_alumno else list(data.roles)
        _asignar_roles(db, usuario.id_usuario, roles_finales)

        # Perfil de alumno se crea junto con el administrativo (igual que crear usuario)
        db.add(Alumno(
            ci=data.ci,
            extension=data.extension,
            nombre=data.nombre,
            apellido=data.apellido,
            celular=data.celular,
            correo=email_norm,
            id_usuario=usuario.id_usuario,
        ))

    if not usuario_creado:
        _asignar_roles(db, usuario.id_usuario, data.roles)

    if data.cargo:
        cargo = data.cargo
    else:
        # Cargo por defecto = nombre del primer rol administrativo marcado (se salta el
        # rol base alumno, que también viaja en data.roles desde el form).
        rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
        base_id = rol_alumno.id_rol if rol_alumno else None
        primero = next((r for r in data.roles if r != base_id), data.roles[0] if data.roles else None)
        cargo = roles_map[primero].nombre if primero else None
    nuevo = Administrativo(
        ci=data.ci,
        extension=data.extension,
        nombre=data.nombre,
        apellido=data.apellido,
        cargo=cargo,
        correo=email_norm,
        celular=data.celular,
        id_usuario=usuario.id_usuario,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    resp = _serializar(nuevo)
    resp.usuario_creado = usuario_creado
    resp.email_login = email_norm
    resp.password_inicial = password_inicial
    return resp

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
    roles_ids = cambios.pop("roles", None)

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

    if roles_ids is not None:
        if not admin.id_usuario:
            raise HTTPException(status_code=400, detail="El administrativo no tiene usuario asociado")
        _reemplazar_roles(db, admin.id_usuario, roles_ids)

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