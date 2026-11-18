from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.administrativo import Administrativo
from models.persona import Persona
from models.usuario import Usuario
from schemas.administrativo import (
    AdministrativoCreate,
    AdministrativoUpdate,
    AdministrativoResponse,
    AdministrativoBuscarResponse,
)
from schemas.auth import UserResponse
from routers.personas._persona_utils import resolver_o_crear_persona, _roles_de_personas_batch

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
    personas = db.query(Persona).options(
        joinedload(Persona.alumno), joinedload(Persona.docente), joinedload(Persona.administrativo),
    ).filter(or_(
        Persona.nombre.ilike(patron),
        Persona.apellido.ilike(patron),
        Persona.ci.ilike(patron),
        Persona.correo.ilike(patron),
        Persona.celular.ilike(patron),
    )).order_by(Persona.apellido, Persona.nombre).limit(limit).all()

    roles_map = _roles_de_personas_batch(db, personas)
    return [
        AdministrativoBuscarResponse(
            id_usuario=p.id_usuario,
            email=p.correo,
            ci=p.ci,
            expedido=p.expedido,
            nombre=p.nombre,
            apellido=p.apellido,
            celular=p.celular,
            roles=roles_map.get(p.id_usuario, []),
            es_administrativo=p.administrativo is not None,
            id_administrativo=p.administrativo.id_administrativo if p.administrativo else None,
        )
        for p in personas
    ]

def _serializar(admin: Administrativo) -> AdministrativoResponse:
    return AdministrativoResponse.model_validate(admin)

@router.post("/", response_model=AdministrativoResponse, status_code=201)
def crear(
    data: AdministrativoCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("administrativos.crear")),
):
    persona = resolver_o_crear_persona(db, data, data.confirmar_vinculo)

    if persona.administrativo:
        raise HTTPException(status_code=400, detail="Esa persona ya tiene un perfil de administrativo")

    datos = data.model_dump()
    nuevo = Administrativo(
        id_persona=persona.id_persona,
        cargo=datos.get("cargo"),
        estado=datos.get("estado", "activo"),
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
    query = db.query(Administrativo).join(Persona, Administrativo.id_persona == Persona.id_persona)
    if estado:
        query = query.filter(Administrativo.estado == estado)
    administrativos = query.order_by(Persona.apellido, Persona.nombre).all()
    return [_serializar(a) for a in administrativos]

@router.get("/mi-perfil", response_model=AdministrativoResponse)
def mi_perfil(db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "administrativo" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un administrativo")
    admin = db.query(Administrativo).filter(Administrativo.id_administrativo == current_user.id_profile).first()
    if not admin:
        raise HTTPException(status_code=404, detail="Perfil de administrativo no encontrado")
    return _serializar(admin)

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
    persona = admin.persona

    campos_persona = {"ci", "expedido", "nombre", "apellido", "correo", "celular"}
    cambios_persona = {k: v for k, v in cambios.items() if k in campos_persona}
    cambios_admin = {k: v for k, v in cambios.items() if k not in campos_persona}

    if "ci" in cambios_persona or "correo" in cambios_persona:
        filtros = []
        if "ci" in cambios_persona:
            filtros.append(Persona.ci == cambios_persona["ci"])
        if "correo" in cambios_persona:
            filtros.append(Persona.correo == cambios_persona["correo"])
        existente = db.query(Persona).filter(or_(*filtros), Persona.id_persona != persona.id_persona).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe otra persona con ese CI o correo")

    # Si cambia el correo, debe mantenerse sincronizado con el Usuario de login
    # asociado a la persona (su email es el que se usa para acceder al sistema).
    if "correo" in cambios_persona:
        nuevo_correo = cambios_persona["correo"]
        otro_usuario = db.query(Usuario).filter(
            Usuario.email == nuevo_correo,
            Usuario.id_usuario != persona.id_usuario,
        ).first()
        if otro_usuario:
            raise HTTPException(
                status_code=400,
                detail="Ese correo ya está asociado a otro usuario del sistema",
            )
        if persona.id_usuario:
            usuario_admin = db.query(Usuario).filter(Usuario.id_usuario == persona.id_usuario).first()
            if usuario_admin:
                usuario_admin.email = nuevo_correo

    for key, value in cambios_persona.items():
        setattr(persona, key, value)
    for key, value in cambios_admin.items():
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
