from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import get_db
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from models.alumno import Alumno
from models.docente import Docente
from models.administrativo import Administrativo
from models.persona import Persona
from schemas.auth import (
    LoginRequest, SelectRolRequest, TokenResponse, UserResponse,
    MeResponse, LoginStep1Response, RegistroRequest,
    CambiarPasswordRequest,
)
from dependencies import (
    create_access_token, get_current_user, _obtener_permisos,
    _obtener_profile_info, _obtener_roles_usuario
)
from rate_limiter import check_rate_limit, record_failed_attempt, clear_attempts, check_rate_limit_registro
from turnstile import verificar_turnstile
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/login", response_model=LoginStep1Response)
def login(data: LoginRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request)

    usuario = db.query(Usuario).filter(
        Usuario.email == data.email.strip().lower(),
    ).first()

    if not usuario or not pwd_context.verify(data.password, usuario.password_hash):
        record_failed_attempt(request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales inválidas",
        )

    if not usuario.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario inactivo",
        )

    roles = _obtener_roles_usuario(db, usuario.id_usuario)
    if not roles:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario sin roles asignados",
        )

    clear_attempts(request)

    return LoginStep1Response(
        id_usuario=usuario.id_usuario,
        email=usuario.email,
        roles=roles,
    )


@router.post("/registro", response_model=TokenResponse, status_code=201)
def registro(data: RegistroRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit_registro(request)
    if data.honeypot:
        raise HTTPException(status_code=400, detail="Registro inválido")

    remote_ip = request.client.host if request.client else None
    if not verificar_turnstile(data.turnstile_token, remote_ip):
        raise HTTPException(status_code=400, detail="Verificación de seguridad fallida — intentá de nuevo")

    email_normalized = data.email.strip().lower()

    existing = db.query(Usuario).filter(Usuario.email == email_normalized).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ya existe una cuenta con ese correo electrónico")

    ci_norm = data.ci.strip() if data.ci else None
    pasaporte_norm = data.pasaporte.strip().upper() if data.pasaporte else None

    persona_duplicada = None
    if ci_norm:
        persona_duplicada = db.query(Persona).filter(Persona.ci == ci_norm).first()
    if not persona_duplicada and pasaporte_norm:
        persona_duplicada = db.query(Persona).filter(Persona.pasaporte == pasaporte_norm).first()
    if persona_duplicada:
        raise HTTPException(
            status_code=400,
            detail="Ya existe una persona registrada con ese CI o pasaporte — contactá al administrador",
        )

    rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
    if not rol_alumno:
        raise HTTPException(status_code=500, detail="Rol 'alumno' no encontrado en el sistema")

    try:
        usuario = Usuario(
            email=email_normalized,
            password_hash=pwd_context.hash(data.password),
            activo=True,
        )
        db.add(usuario)
        db.flush()

        db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=rol_alumno.id_rol))

        persona = Persona(
            ci=ci_norm,
            pasaporte=pasaporte_norm,
            nombre=data.nombre.strip().title() if data.nombre else "Pendiente",
            apellido=data.apellido.strip().title() if data.apellido else "Pendiente",
            expedido=data.expedido.value if data.expedido else None,
            fecha_nacimiento=data.fecha_nacimiento,
            genero=data.genero.value if data.genero else None,
            celular=data.celular.strip() if data.celular else None,
            correo=email_normalized,
            direccion=data.direccion.strip() if data.direccion else None,
            id_usuario=usuario.id_usuario,
        )
        db.add(persona)
        db.flush()

        db.add(Alumno(
            id_persona=persona.id_persona,
            numero_registro=data.numero_registro.strip() if data.numero_registro else None,
        ))

        db.commit()
        db.refresh(usuario)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al crear la cuenta")

    permisos = _obtener_permisos(db, rol_alumno.id_rol)
    id_profile, profile_type = _obtener_profile_info(db, usuario, "alumno")
    roles_disponibles = _obtener_roles_usuario(db, usuario.id_usuario)

    user_resp = UserResponse(
        id_usuario=usuario.id_usuario,
        email=usuario.email,
        activo=usuario.activo,
        rol=rol_alumno.nombre,
        id_rol=rol_alumno.id_rol,
        id_profile=id_profile,
        profile_type=profile_type,
        must_change_password=usuario.must_change_password,
        permisos=permisos,
        roles=roles_disponibles,
        password_changed_at=usuario.password_changed_at,
    )

    token = create_access_token({"id_usuario": usuario.id_usuario, "id_rol": rol_alumno.id_rol})
    return TokenResponse(access_token=token, user=user_resp)


@router.post("/seleccionar-rol", response_model=TokenResponse)
def seleccionar_rol(data: SelectRolRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request)
    usuario_rol = db.query(UsuarioRol).filter(
        UsuarioRol.id_usuario == data.id_usuario,
        UsuarioRol.id_rol == data.id_rol,
    ).first()

    if not usuario_rol:
        record_failed_attempt(request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Rol no válido para este usuario",
        )

    if not usuario_rol.rol_activo or usuario_rol.rol.estado != "activo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Este rol se encuentra desactivado",
        )

    usuario = db.query(Usuario).filter(
        Usuario.id_usuario == data.id_usuario,
        Usuario.activo == True,
    ).first()

    if not usuario:
        record_failed_attempt(request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado o inactivo",
        )

    permisos = _obtener_permisos(db, data.id_rol)
    id_profile, profile_type = _obtener_profile_info(db, usuario, usuario_rol.rol.nombre)
    roles_disponibles = _obtener_roles_usuario(db, usuario.id_usuario)
    rol = db.query(Rol).filter(Rol.id_rol == data.id_rol).first()

    user_resp = UserResponse(
        id_usuario=usuario.id_usuario,
        email=usuario.email,
        activo=usuario.activo,
        rol=rol.nombre,
        id_rol=rol.id_rol,
        id_profile=id_profile,
        profile_type=profile_type,
        must_change_password=usuario.must_change_password,
        permisos=permisos,
        roles=roles_disponibles,
        password_changed_at=usuario.password_changed_at,
    )

    token = create_access_token({"id_usuario": usuario.id_usuario, "id_rol": data.id_rol})
    return TokenResponse(access_token=token, user=user_resp)


@router.patch("/cambiar-password")
def cambiar_password(
    data: CambiarPasswordRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    usuario = db.query(Usuario).filter(Usuario.id_usuario == current_user.id_usuario).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    cambio_obligatorio = usuario.must_change_password
    if not cambio_obligatorio and not pwd_context.verify(data.password_actual, usuario.password_hash):
        raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta")

    if data.password_actual == data.password_nuevo:
        raise HTTPException(status_code=400, detail="La nueva contraseña debe ser diferente a la actual")

    usuario.password_hash = pwd_context.hash(data.password_nuevo)
    usuario.must_change_password = False
    usuario.password_changed_at = func.now()
    db.commit()
    return {"detail": "Contraseña actualizada correctamente"}


@router.get("/roles")
def listar_roles(db: Session = Depends(get_db)):
    roles = db.query(Rol).order_by(Rol.id_rol).all()
    return [{"id_rol": r.id_rol, "nombre": r.nombre, "descripcion": r.descripcion} for r in roles]


@router.get("/me", response_model=MeResponse)
def me(current_user: UserResponse = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = None
    if current_user.id_profile and current_user.profile_type:
        if current_user.profile_type == "alumno":
            alumno = db.query(Alumno).filter(Alumno.id_alumno == current_user.id_profile).first()
            if alumno:
                profile = {
                    "id": alumno.id_alumno,
                    "ci": alumno.ci,
                    "nombre": f"{alumno.nombre} {alumno.apellido}",
                    "correo": alumno.correo,
                    "tipo": "alumno",
                }
        elif current_user.profile_type == "docente":
            docente = db.query(Docente).filter(Docente.id_docente == current_user.id_profile).first()
            if docente:
                profile = {
                    "id": docente.id_docente,
                    "ci": docente.ci,
                    "nombre": f"{docente.nombre} {docente.apellido}",
                    "correo": docente.correo,
                    "tipo": "docente",
                }
        elif current_user.profile_type == "administrativo":
            admin = db.query(Administrativo).filter(
                Administrativo.id_administrativo == current_user.id_profile
            ).first()
            if admin:
                profile = {
                    "id": admin.id_administrativo,
                    "ci": admin.ci,
                    "nombre": f"{admin.nombre} {admin.apellido}",
                    "correo": admin.correo,
                    "cargo": admin.cargo,
                    "tipo": "administrativo",
                }

    usuario = db.query(Usuario).filter(Usuario.id_usuario == current_user.id_usuario).first()

    return MeResponse(
        id_usuario=current_user.id_usuario,
        email=current_user.email,
        activo=current_user.activo,
        rol=current_user.rol,
        permisos=current_user.permisos,
        roles=current_user.roles,
        profile=profile,
        password_changed_at=usuario.password_changed_at if usuario else None,
    )
