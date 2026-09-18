from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload
from database import get_db
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from models.alumno import Alumno
from models.docente import Docente
from models.administrativo import Administrativo
from schemas.admin import UserAdminResponse, AsignarCredenciales, UserAdminUpdate, UserUpdateRoles, ProfileInfo, PaginatedUsersResponse
from dependencies import get_current_user, require_permiso
from schemas.auth import UserResponse
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
router = APIRouter(prefix="/usuarios", tags=["Usuarios"], dependencies=[Depends(get_current_user)])


def _perfiles_info(usuario: Usuario) -> list[ProfileInfo]:
    perfiles = []
    if usuario.alumno:
        perfiles.append(ProfileInfo(
            type="alumno",
            id=usuario.alumno.id_alumno,
            nombre=f"{usuario.alumno.nombre} {usuario.alumno.apellido}",
        ))
    if usuario.docente:
        perfiles.append(ProfileInfo(
            type="docente",
            id=usuario.docente.id_docente,
            nombre=f"{usuario.docente.nombre} {usuario.docente.apellido}",
        ))
    if usuario.administrativo:
        perfiles.append(ProfileInfo(
            type="administrativo",
            id=usuario.administrativo.id_administrativo,
            nombre=f"{usuario.administrativo.nombre} {usuario.administrativo.apellido}",
        ))
    return perfiles


def _roles_info(usuario: Usuario) -> tuple[list[str], list[int]]:
    nombres = [ur.rol.nombre for ur in usuario.usuario_roles if ur.rol]
    ids = [ur.rol.id_rol for ur in usuario.usuario_roles if ur.rol]
    return nombres, ids


def _usuario_a_response(usuario: Usuario) -> UserAdminResponse:
    roles_nombres, roles_ids = _roles_info(usuario)
    perfiles = _perfiles_info(usuario)
    datos = _obtener_datos_perfil(usuario)
    extra = {}
    if usuario.alumno:
        extra["numero_registro"] = usuario.alumno.numero_registro
        extra["fecha_nacimiento"] = usuario.alumno.fecha_nacimiento
        extra["pasaporte"] = usuario.alumno.pasaporte
        extra["direccion"] = usuario.alumno.direccion
        extra["expedido"] = usuario.alumno.expedido
    if usuario.docente:
        extra["expedido"] = usuario.docente.expedido
        extra["grado"] = usuario.docente.grado
        extra["titulo"] = usuario.docente.titulo
    if usuario.administrativo:
        extra["cargo"] = usuario.administrativo.cargo
        extra["expedido"] = usuario.administrativo.expedido
    return UserAdminResponse(
        id_usuario=usuario.id_usuario,
        email=usuario.email,
        activo=usuario.activo,
        roles=roles_nombres,
        id_roles=roles_ids,
        perfiles=perfiles,
        created_at=usuario.created_at,
        ci=datos.get("ci"),
        nombre=datos.get("nombre") or None,
        apellido=datos.get("apellido") or None,
        celular=datos.get("celular"),
        genero=datos.get("genero"),
        **extra,
    )


def _obtener_datos_perfil(usuario: Usuario) -> dict:
    if usuario.alumno:
        return {
            "ci": usuario.alumno.ci,
            "nombre": usuario.alumno.nombre,
            "apellido": usuario.alumno.apellido,
            "correo": usuario.alumno.correo,
            "genero": usuario.alumno.genero,
            "celular": usuario.alumno.celular,
        }
    if usuario.docente:
        return {
            "ci": usuario.docente.ci,
            "nombre": usuario.docente.nombre,
            "apellido": usuario.docente.apellido,
            "correo": usuario.docente.correo,
            "genero": usuario.docente.genero,
            "celular": usuario.docente.celular,
        }
    if usuario.administrativo:
        return {
            "ci": usuario.administrativo.ci,
            "nombre": usuario.administrativo.nombre,
            "apellido": usuario.administrativo.apellido,
            "correo": usuario.administrativo.correo,
            "genero": None,
            "celular": usuario.administrativo.celular,
        }
    return {"ci": None, "nombre": "", "apellido": "", "correo": usuario.email, "genero": None, "celular": None}


def _vincular_perfiles(db: Session, usuario: Usuario, roles_nuevos_ids: set, roles_map: dict):
    # Al rotar roles solo se VINCULA perfiles ya existentes (registrados desde su módulo),
    # por correo o CI; no se crean personas desde la gestión de usuarios.
    datos = _obtener_datos_perfil(usuario)
    ci = datos.get("ci")
    correo = datos.get("correo") or usuario.email
    for id_rol in roles_nuevos_ids:
        rol = roles_map.get(id_rol)
        if not rol:
            continue
        if rol.nombre == "docente" and not usuario.docente:
            existente = db.query(Docente).filter(func.lower(Docente.correo) == correo.lower()).order_by(Docente.id_docente).first()
            if not existente and ci:
                existente = db.query(Docente).filter(Docente.ci == ci).first()
            if existente and not existente.id_usuario:
                existente.id_usuario = usuario.id_usuario
        elif rol.nombre == "alumno" and not usuario.alumno:
            existente = db.query(Alumno).filter(func.lower(Alumno.correo) == correo.lower()).order_by(Alumno.id_alumno).first()
            if not existente and ci:
                existente = db.query(Alumno).filter(Alumno.ci == ci).first()
            if existente and not existente.id_usuario:
                existente.id_usuario = usuario.id_usuario
        elif rol.nombre not in ("alumno", "docente") and not usuario.administrativo:
            existente = db.query(Administrativo).filter(func.lower(Administrativo.correo) == correo.lower()).order_by(Administrativo.id_administrativo).first()
            if not existente and ci:
                existente = db.query(Administrativo).filter(Administrativo.ci == ci).first()
            if existente and not existente.id_usuario:
                existente.id_usuario = usuario.id_usuario


def _es_unico_admin_informatico(db: Session, id_usuario: int) -> bool:
    rol_informatico = db.query(Rol).filter(Rol.nombre == "adm_informatico").first()
    if not rol_informatico:
        return False
    count = (
        db.query(UsuarioRol)
        .filter(UsuarioRol.id_rol == rol_informatico.id_rol, UsuarioRol.rol_activo == True)
        .count()
    )
    if count > 1:
        return False
    if count == 1:
        ur = db.query(UsuarioRol).filter(
            UsuarioRol.id_rol == rol_informatico.id_rol,
            UsuarioRol.rol_activo == True,
        ).first()
        return ur.id_usuario == id_usuario
    return False


@router.get("", response_model=PaginatedUsersResponse)
def listar_usuarios(
    q: str | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    query = db.query(Usuario).options(
        joinedload(Usuario.usuario_roles),
        joinedload(Usuario.alumno),
        joinedload(Usuario.docente),
        joinedload(Usuario.administrativo),
    ).outerjoin(Usuario.alumno).outerjoin(Usuario.docente).outerjoin(Usuario.administrativo)

    if q:
        patron = f"%{q.strip()}%"
        query = query.filter(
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

    total = query.count()
    pages = max(1, (total + per_page - 1) // per_page)
    if page > pages:
        page = pages

    offset = (page - 1) * per_page
    usuarios = query.order_by(
        func.coalesce(Alumno.apellido, Docente.apellido, Administrativo.apellido, ''),
        func.coalesce(Alumno.nombre, Docente.nombre, Administrativo.nombre, ''),
    ).offset(offset).limit(per_page).all()

    ur_ids = [ur.id_rol for u in usuarios for ur in u.usuario_roles if ur.id_rol]
    roles_map = {}
    if ur_ids:
        roles_map = {r.id_rol: r for r in db.query(Rol).filter(Rol.id_rol.in_(set(ur_ids))).all()}
    for u in usuarios:
        for ur in u.usuario_roles:
            ur.rol = roles_map.get(ur.id_rol)

    return PaginatedUsersResponse(
        items=[_usuario_a_response(u) for u in usuarios],
        total=total,
        page=page,
        per_page=per_page,
        pages=pages,
    )


@router.get("/{id_usuario}", response_model=UserAdminResponse)
def obtener_usuario(
    id_usuario: int,
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    usuario = db.query(Usuario).options(
        joinedload(Usuario.usuario_roles),
        joinedload(Usuario.alumno),
        joinedload(Usuario.docente),
        joinedload(Usuario.administrativo),
    ).filter(Usuario.id_usuario == id_usuario).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    ur_ids = [ur.id_rol for ur in usuario.usuario_roles if ur.id_rol]
    if ur_ids:
        roles_map = {r.id_rol: r for r in db.query(Rol).filter(Rol.id_rol.in_(set(ur_ids))).all()}
        for ur in usuario.usuario_roles:
            ur.rol = roles_map.get(ur.id_rol)

    return _usuario_a_response(usuario)


@router.post("/asignar-credenciales", response_model=UserAdminResponse, status_code=201)
def asignar_credenciales(
    data: AsignarCredenciales,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    modelos = {
        "alumno": (Alumno, "id_alumno"),
        "docente": (Docente, "id_docente"),
        "administrativo": (Administrativo, "id_administrativo"),
    }
    Model, id_field = modelos[data.tipo]
    persona = db.query(Model).filter(getattr(Model, id_field) == data.id_persona).first()
    if not persona:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    if persona.id_usuario:
        raise HTTPException(status_code=400, detail="Esa persona ya tiene una cuenta de usuario")

    email_norm = (data.email or persona.correo or "").strip().lower()
    if not email_norm or "@" not in email_norm:
        raise HTTPException(status_code=400, detail="La persona no tiene correo; indicá uno para la cuenta")

    password_seed = persona.ci or getattr(persona, "pasaporte", None)
    if not password_seed:
        raise HTTPException(status_code=400, detail="La persona no tiene CI ni pasaporte para fijar la contraseña inicial")

    roles_ids = list(dict.fromkeys(data.roles))
    base_nombre = {"alumno": "alumno", "docente": "docente", "administrativo": None}[data.tipo]
    if base_nombre:
        rol_base = db.query(Rol).filter(Rol.nombre == base_nombre).first()
        if rol_base:
            roles_ids = list(dict.fromkeys([*roles_ids, rol_base.id_rol]))
    if data.tipo == "administrativo" and not data.roles:
        raise HTTPException(status_code=400, detail="Seleccioná al menos un rol administrativo")

    # Persona ya tenía otro perfil con cuenta propia (p. ej. era docente y ahora se
    # registra como alumno): el informático "reaprueba" reutilizando esa misma cuenta
    # en vez de crear una nueva con el mismo correo — reinicia la contraseña a la CI/
    # pasaporte actual y agrega los roles nuevos, sin tocar los que ya tenía.
    usuario_existente = db.query(Usuario).filter(Usuario.email == email_norm).first()

    try:
        roles_map = {}
        if roles_ids:
            roles_existentes = db.query(Rol).filter(Rol.id_rol.in_(roles_ids)).all()
            roles_map = {r.id_rol: r for r in roles_existentes}
            for id_rol in roles_ids:
                if id_rol not in roles_map:
                    db.rollback()
                    raise HTTPException(status_code=400, detail=f"Rol {id_rol} no encontrado")

        if usuario_existente:
            usuario = usuario_existente
            usuario.password_hash = pwd_context.hash(password_seed)
            usuario.must_change_password = True
            usuario.activo = True

            roles_actuales = {
                ur.id_rol for ur in db.query(UsuarioRol).filter(UsuarioRol.id_usuario == usuario.id_usuario).all()
            }
            for id_rol in roles_ids:
                if id_rol not in roles_actuales:
                    db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=id_rol, rol_activo=True))
        else:
            usuario = Usuario(
                email=email_norm,
                password_hash=pwd_context.hash(password_seed),
                activo=True,
                must_change_password=True,
            )
            db.add(usuario)
            db.flush()

            for id_rol in roles_ids:
                db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=id_rol, rol_activo=True))

        persona.id_usuario = usuario.id_usuario

        db.commit()
        db.refresh(usuario)
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al asignar las credenciales")

    resp = _usuario_a_response(usuario)
    resp.password_inicial = password_seed
    resp.cuenta_reutilizada = usuario_existente is not None
    return resp


@router.patch("/{id_usuario}", response_model=UserAdminResponse)
def editar_usuario(
    id_usuario: int,
    data: UserAdminUpdate,
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    usuario = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if data.email:
        email_normalized = data.email.strip().lower()
        existing = db.query(Usuario).filter(
            Usuario.email == email_normalized,
            Usuario.id_usuario != id_usuario,
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="Ya existe otro usuario con ese email")
        usuario.email = email_normalized

    if data.password:
        usuario.password_hash = pwd_context.hash(data.password)

    if data.ci:
        ci = data.ci.strip()
        for Model, label in [(Alumno, "alumno"), (Docente, "docente"), (Administrativo, "administrativo")]:
            dup = db.query(Model).filter(Model.ci == ci, Model.id_usuario != id_usuario).first()
            if dup:
                raise HTTPException(status_code=400, detail=f"La CI ya está registrada en perfiles de tipo {label}")

    try:
        enviados = set(data.model_fields_set)

        if usuario.alumno:
            if data.ci is not None and "ci" in enviados:
                usuario.alumno.ci = data.ci.strip()
            if data.nombre is not None and "nombre" in enviados:
                usuario.alumno.nombre = data.nombre.strip()
            if data.apellido is not None and "apellido" in enviados:
                usuario.alumno.apellido = data.apellido.strip()
            if data.celular is not None and "celular" in enviados:
                usuario.alumno.celular = data.celular
            if "numero_registro" in enviados:
                usuario.alumno.numero_registro = data.numero_registro
            if "expedido" in enviados:
                usuario.alumno.expedido = data.expedido
            if "fecha_nacimiento" in enviados:
                usuario.alumno.fecha_nacimiento = data.fecha_nacimiento
            if "genero" in enviados:
                usuario.alumno.genero = data.genero
            if "pasaporte" in enviados:
                usuario.alumno.pasaporte = data.pasaporte
            if "direccion" in enviados:
                usuario.alumno.direccion = data.direccion

        if usuario.docente:
            if data.ci is not None and "ci" in enviados:
                usuario.docente.ci = data.ci.strip()
            if data.nombre is not None and "nombre" in enviados:
                usuario.docente.nombre = data.nombre.strip()
            if data.apellido is not None and "apellido" in enviados:
                usuario.docente.apellido = data.apellido.strip()
            if data.celular is not None and "celular" in enviados:
                usuario.docente.celular = data.celular
            if "genero" in enviados:
                usuario.docente.genero = data.genero
            if "expedido" in enviados:
                usuario.docente.expedido = data.expedido
            if "grado" in enviados:
                usuario.docente.grado = data.grado
            if "titulo" in enviados:
                usuario.docente.titulo = data.titulo

        if usuario.administrativo:
            if data.ci is not None and "ci" in enviados:
                usuario.administrativo.ci = data.ci.strip()
            if data.nombre is not None and "nombre" in enviados:
                usuario.administrativo.nombre = data.nombre.strip()
            if data.apellido is not None and "apellido" in enviados:
                usuario.administrativo.apellido = data.apellido.strip()
            if data.celular is not None and "celular" in enviados:
                usuario.administrativo.celular = data.celular
            if "cargo" in enviados:
                usuario.administrativo.cargo = data.cargo
            if "expedido" in enviados:
                usuario.administrativo.expedido = data.expedido

        db.commit()
        db.refresh(usuario)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al actualizar el usuario")

    return _usuario_a_response(usuario)


@router.put("/{id_usuario}/roles")
def actualizar_roles_usuario(
    id_usuario: int,
    data: UserUpdateRoles,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    usuario = db.query(Usuario).options(
        joinedload(Usuario.alumno),
        joinedload(Usuario.docente),
        joinedload(Usuario.administrativo),
        joinedload(Usuario.usuario_roles),
    ).filter(Usuario.id_usuario == id_usuario).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if id_usuario == current_user.id_usuario:
        raise HTTPException(status_code=400, detail="No podés cambiar tus propios roles desde aquí")

    roles_existentes = db.query(Rol).filter(Rol.id_rol.in_(data.roles)).all()
    roles_map = {r.id_rol: r for r in roles_existentes}

    try:
        roles_actuales_ids = {ur.id_rol for ur in usuario.usuario_roles}
        roles_nuevos_ids = set(data.roles) - roles_actuales_ids
        _vincular_perfiles(db, usuario, roles_nuevos_ids, roles_map)

        db.query(UsuarioRol).filter(UsuarioRol.id_usuario == id_usuario).delete()

        for id_rol in data.roles:
            rol = roles_map.get(id_rol)
            if not rol:
                db.rollback()
                raise HTTPException(status_code=400, detail=f"Rol {id_rol} no encontrado")
            db.add(UsuarioRol(id_usuario=id_usuario, id_rol=id_rol))

        db.commit()
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al actualizar roles")

    return {"detail": "Roles actualizados"}


@router.put("/{id_usuario}/activo")
def toggle_activo_usuario(
    id_usuario: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    usuario = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if id_usuario == current_user.id_usuario:
        raise HTTPException(status_code=400, detail="No podés desactivarte a ti mismo")

    if usuario.activo and _es_unico_admin_informatico(db, id_usuario):
        raise HTTPException(status_code=400, detail="No podés desactivar al único administrador informático activo")

    usuario.activo = not usuario.activo
    db.commit()
    return {"activo": usuario.activo, "detail": "Estado actualizado"}
