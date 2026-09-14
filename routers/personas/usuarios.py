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
from schemas.admin import UserAdminResponse, UserAdminCreate, UserAdminUpdate, UserUpdateRoles, ProfileInfo, PaginatedUsersResponse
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
        extra["extension"] = usuario.alumno.extension
    if usuario.docente:
        extra["extension"] = usuario.docente.extension
        extra["grado"] = usuario.docente.grado
        extra["titulo"] = usuario.docente.titulo
    if usuario.administrativo:
        extra["cargo"] = usuario.administrativo.cargo
        extra["extension"] = usuario.administrativo.extension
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


def _auto_crear_perfiles(db: Session, usuario: Usuario, roles_nuevos_ids: set, roles_map: dict):
    datos = _obtener_datos_perfil(usuario)
    ci = datos.get("ci")
    if not ci:
        return
    correo = datos.get("correo") or usuario.email
    for id_rol in roles_nuevos_ids:
        rol = roles_map.get(id_rol)
        if not rol:
            continue
        if rol.nombre == "docente" and not usuario.docente:
            existente = db.query(Docente).filter(Docente.ci == ci).first()
            if existente:
                if not existente.id_usuario:
                    existente.id_usuario = usuario.id_usuario
            else:
                db.add(Docente(
                    ci=ci, nombre=datos["nombre"], apellido=datos["apellido"],
                    correo=correo, genero=datos.get("genero"), celular=datos.get("celular"),
                    id_usuario=usuario.id_usuario,
                ))
        elif rol.nombre == "alumno" and not usuario.alumno:
            existente = db.query(Alumno).filter(Alumno.ci == ci).first()
            if existente:
                if not existente.id_usuario:
                    existente.id_usuario = usuario.id_usuario
            else:
                db.add(Alumno(
                    ci=ci, nombre=datos["nombre"], apellido=datos["apellido"],
                    correo=correo, genero=datos.get("genero"), celular=datos.get("celular"),
                    id_usuario=usuario.id_usuario,
                ))
        elif rol.nombre not in ("alumno", "docente") and not usuario.administrativo:
            existente = db.query(Administrativo).filter(Administrativo.ci == ci).first()
            if existente:
                if not existente.id_usuario:
                    existente.id_usuario = usuario.id_usuario
            else:
                db.add(Administrativo(
                    ci=ci, nombre=datos["nombre"], apellido=datos["apellido"],
                    correo=correo, celular=datos.get("celular"),
                    id_usuario=usuario.id_usuario,
                ))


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


@router.post("", response_model=UserAdminResponse, status_code=201)
def crear_usuario(
    data: UserAdminCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    email_norm = data.email.strip().lower()

    existing = db.query(Usuario).filter(Usuario.email == email_norm).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ya existe un usuario con ese email")

    # Si ya existe un docente activo con ese correo, el usuario se vincula a él en
    # lugar de crear un perfil duplicado (sino el docente no vería sus módulos).
    docente_a_vincular = db.query(Docente).filter(
        func.lower(Docente.correo) == email_norm,
        Docente.estado == "activo",
    ).order_by(Docente.id_docente).first()

    if data.ci:
        ci_norm = data.ci.strip()
        for Model, label in [(Alumno, "alumno"), (Docente, "docente"), (Administrativo, "administrativo")]:
            dup = db.query(Model).filter(Model.ci == ci_norm).first()
            if dup:
                if Model is Docente and docente_a_vincular and dup.id_docente == docente_a_vincular.id_docente:
                    continue
                raise HTTPException(status_code=400, detail=f"La CI ya está registrada en perfiles de tipo {label}")

    try:
        password_inicial = ci_norm
        usuario = Usuario(
            email=email_norm,
            password_hash=pwd_context.hash(ci_norm),
            activo=True,
            must_change_password=True,
        )
        db.add(usuario)
        db.flush()

        roles_map = {}
        tiene_alumno = False
        if data.roles:
            roles_existentes = db.query(Rol).filter(Rol.id_rol.in_(data.roles)).all()
            roles_map = {r.id_rol: r for r in roles_existentes}
            for id_rol in data.roles:
                rol = roles_map.get(id_rol)
                if not rol:
                    db.rollback()
                    raise HTTPException(status_code=400, detail=f"Rol {id_rol} no encontrado")
                db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=id_rol))
                if rol.nombre == "alumno":
                    tiene_alumno = True

        # Rol base alumno siempre se agrega a todo usuario nuevo
        if not tiene_alumno:
            rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
            if rol_alumno:
                db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=rol_alumno.id_rol))

        db.flush()

        # Vincular al docente existente que ya tiene ese correo (si aplica)
        if docente_a_vincular:
            if docente_a_vincular.id_usuario and docente_a_vincular.id_usuario != usuario.id_usuario:
                db.rollback()
                raise HTTPException(status_code=400, detail="Ya existe un docente vinculado a otro usuario con ese correo")
            docente_a_vincular.id_usuario = usuario.id_usuario

        if data.ci:
            if True:
                db.add(Alumno(
                    ci=ci_norm,
                    pasaporte=data.pasaporte,
                    nombre=data.nombre.strip(),
                    apellido=data.apellido.strip(),
                    celular=data.celular,
                    correo=email_norm,
                    numero_registro=data.numero_registro,
                    extension=data.extension,
                    fecha_nacimiento=data.fecha_nacimiento,
                    genero=data.genero,
                    direccion=data.direccion,
                    id_usuario=usuario.id_usuario,
                ))

            creo_docente = False
            creo_administrativo = False
            for id_rol in data.roles:
                rol = roles_map.get(id_rol)
                if not rol:
                    continue
                if rol.nombre == "docente":
                    if docente_a_vincular or creo_docente:
                        continue
                    db.add(Docente(
                        ci=ci_norm,
                        nombre=data.nombre.strip(),
                        apellido=data.apellido.strip(),
                        celular=data.celular,
                        correo=email_norm,
                        genero=data.genero,
                        extension=data.extension,
                        grado=data.grado,
                        titulo=data.titulo,
                        id_usuario=usuario.id_usuario,
                    ))
                    creo_docente = True
                elif rol.nombre not in ("alumno", "docente") and not creo_administrativo:
                    db.add(Administrativo(
                        ci=ci_norm,
                        extension=data.extension,
                        nombre=data.nombre.strip(),
                        apellido=data.apellido.strip(),
                        celular=data.celular,
                        correo=email_norm,
                        cargo=data.cargo or rol.nombre,
                        id_usuario=usuario.id_usuario,
                    ))
                    creo_administrativo = True

        db.commit()
        db.refresh(usuario)
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al crear el usuario")

    resp = _usuario_a_response(usuario)
    resp.password_inicial = password_inicial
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
            if "extension" in enviados:
                usuario.alumno.extension = data.extension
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
            if "extension" in enviados:
                usuario.docente.extension = data.extension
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
            if "extension" in enviados:
                usuario.administrativo.extension = data.extension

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

    tiene_alumno = any(
        roles_map.get(id_rol, None) and roles_map[id_rol].nombre == "alumno"
        for id_rol in data.roles
    )
    if not tiene_alumno:
        raise HTTPException(status_code=400, detail="Todo usuario debe mantener el rol de estudiante como base")

    try:
        roles_actuales_ids = {ur.id_rol for ur in usuario.usuario_roles}
        roles_nuevos_ids = set(data.roles) - roles_actuales_ids
        _auto_crear_perfiles(db, usuario, roles_nuevos_ids, roles_map)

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
