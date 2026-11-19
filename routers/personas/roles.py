from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models.rol import Rol
from models.permiso import Permiso
from models.roles_permiso import RolesPermiso
from schemas.admin import RolCreate, RolUpdate, RolResponse, RolCambiarEstado, PermisoResponse, BatchAsignacionesRequest
from dependencies import get_current_user, require_permiso
from schemas.auth import UserResponse
from permiso_dependencias import permisos_faltantes

router = APIRouter(prefix="/roles", tags=["Roles"], dependencies=[Depends(get_current_user)])


def _calcular_advertencias(permisos: list[Permiso]) -> list[str]:
    """Nunca bloquea ni agrega nada — solo informa qué dependencia declarada
    (permiso_dependencias.py) le falta al set final, para que el formulario
    de Rol se lo muestre al admin y decida a mano si la agrega."""
    huecos = permisos_faltantes([p.codigo for p in permisos])
    return [
        f"'{codigo}' puede no funcionar sin: {', '.join(faltan)}"
        for codigo, faltan in huecos.items()
    ]


@router.get("/", response_model=list[RolResponse])
def listar_roles(
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    roles = db.query(Rol).order_by(Rol.id_rol).all()
    if not roles:
        return []

    role_ids = [r.id_rol for r in roles]
    permisos_all = (
        db.query(Permiso, RolesPermiso.id_rol)
        .join(RolesPermiso, RolesPermiso.id_permiso == Permiso.id_permiso)
        .filter(RolesPermiso.id_rol.in_(role_ids))
        .all()
    )
    permisos_por_rol: dict[int, list] = {}
    for permiso, id_rol in permisos_all:
        permisos_por_rol.setdefault(id_rol, []).append(permiso)

    return [
        RolResponse(
            id_rol=r.id_rol,
            nombre=r.nombre,
            descripcion=r.descripcion,
            estado=r.estado,
            created_at=r.created_at,
            updated_at=r.updated_at,
            permisos=[PermisoResponse.model_validate(p) for p in permisos_por_rol.get(r.id_rol, [])],
        )
        for r in roles
    ]


@router.get("/{id_rol}", response_model=RolResponse)
def obtener_rol(
    id_rol: int,
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    rol = db.query(Rol).filter(Rol.id_rol == id_rol).first()
    if not rol:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    permisos = (
        db.query(Permiso)
        .join(RolesPermiso, RolesPermiso.id_permiso == Permiso.id_permiso)
        .filter(RolesPermiso.id_rol == rol.id_rol)
        .all()
    )
    return RolResponse(
        id_rol=rol.id_rol,
        nombre=rol.nombre,
        descripcion=rol.descripcion,
        estado=rol.estado,
        created_at=rol.created_at,
        updated_at=rol.updated_at,
        permisos=[PermisoResponse.model_validate(p) for p in permisos],
    )


@router.post("/", response_model=RolResponse, status_code=201)
def crear_rol(
    data: RolCreate,
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    exists = db.query(Rol).filter(Rol.nombre == data.nombre).first()
    if exists:
        raise HTTPException(status_code=400, detail="Ya existe un rol con ese nombre")
    rol = Rol(nombre=data.nombre, descripcion=data.descripcion)
    db.add(rol)
    db.commit()
    db.refresh(rol)
    if data.permisos:
        permisos_existentes = db.query(Permiso).filter(Permiso.id_permiso.in_(data.permisos)).all()
        permisos_validos = {p.id_permiso for p in permisos_existentes}
        for id_permiso in data.permisos:
            if id_permiso in permisos_validos:
                db.add(RolesPermiso(id_rol=rol.id_rol, id_permiso=id_permiso))
        db.commit()
    permisos = (
        db.query(Permiso)
        .join(RolesPermiso, RolesPermiso.id_permiso == Permiso.id_permiso)
        .filter(RolesPermiso.id_rol == rol.id_rol)
        .all()
    )
    return RolResponse(
        id_rol=rol.id_rol,
        nombre=rol.nombre,
        descripcion=rol.descripcion,
        estado=rol.estado,
        created_at=rol.created_at,
        updated_at=rol.updated_at,
        permisos=[PermisoResponse.model_validate(p) for p in permisos],
        advertencias=_calcular_advertencias(permisos),
    )


@router.put("/{id_rol}", response_model=RolResponse)
def actualizar_rol(
    id_rol: int,
    data: RolUpdate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    rol = db.query(Rol).filter(Rol.id_rol == id_rol).first()
    if not rol:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    if data.nombre is not None:
        conflict = db.query(Rol).filter(
            Rol.nombre == data.nombre, Rol.id_rol != id_rol
        ).first()
        if conflict:
            raise HTTPException(status_code=400, detail="Ya existe otro rol con ese nombre")
        rol.nombre = data.nombre
    if data.descripcion is not None:
        rol.descripcion = data.descripcion
    if data.permisos is not None:
        if current_user.id_rol == id_rol:
            permiso_gestionar = db.query(Permiso).filter(Permiso.codigo == "roles.gestionar").first()
            if permiso_gestionar and permiso_gestionar.id_permiso not in data.permisos:
                raise HTTPException(
                    status_code=400,
                    detail="No podés quitarte a vos mismo el permiso 'roles.gestionar'",
                )

        db.query(RolesPermiso).filter(RolesPermiso.id_rol == id_rol).delete()
        permisos_existentes = db.query(Permiso).filter(Permiso.id_permiso.in_(data.permisos)).all()
        permisos_validos = {p.id_permiso for p in permisos_existentes}
        for id_permiso in data.permisos:
            if id_permiso in permisos_validos:
                db.add(RolesPermiso(id_rol=id_rol, id_permiso=id_permiso))
    db.commit()
    db.refresh(rol)
    permisos = (
        db.query(Permiso)
        .join(RolesPermiso, RolesPermiso.id_permiso == Permiso.id_permiso)
        .filter(RolesPermiso.id_rol == rol.id_rol)
        .all()
    )
    return RolResponse(
        id_rol=rol.id_rol,
        nombre=rol.nombre,
        descripcion=rol.descripcion,
        estado=rol.estado,
        created_at=rol.created_at,
        updated_at=rol.updated_at,
        permisos=[PermisoResponse.model_validate(p) for p in permisos],
        advertencias=_calcular_advertencias(permisos),
    )


@router.patch("/{id_rol}/cambiar-estado", response_model=RolResponse)
def cambiar_estado_rol(
    id_rol: int,
    data: RolCambiarEstado,
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    rol = db.query(Rol).filter(Rol.id_rol == id_rol).first()
    if not rol:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    rol.estado = data.estado
    db.commit()
    db.refresh(rol)
    permisos = (
        db.query(Permiso)
        .join(RolesPermiso, RolesPermiso.id_permiso == Permiso.id_permiso)
        .filter(RolesPermiso.id_rol == rol.id_rol)
        .all()
    )
    return RolResponse(
        id_rol=rol.id_rol,
        nombre=rol.nombre,
        descripcion=rol.descripcion,
        estado=rol.estado,
        created_at=rol.created_at,
        updated_at=rol.updated_at,
        permisos=[PermisoResponse.model_validate(p) for p in permisos],
    )


@router.post("/asignaciones/batch", status_code=200)
def asignar_permisos_batch(
    data: BatchAsignacionesRequest,
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    rol_ids = {c.id_rol for c in data.cambios}
    permiso_ids = {c.id_permiso for c in data.cambios}
    roles_existentes = {r.id_rol for r in db.query(Rol.id_rol).filter(Rol.id_rol.in_(rol_ids)).all()}
    permisos_existentes = {p.id_permiso for p in db.query(Permiso.id_permiso).filter(Permiso.id_permiso.in_(permiso_ids)).all()}
    asignaciones_existentes = {
        (rp.id_rol, rp.id_permiso): rp
        for rp in db.query(RolesPermiso).filter(RolesPermiso.id_rol.in_(rol_ids)).all()
    }

    procesados = 0
    errores = []
    for cambio in data.cambios:
        if cambio.id_rol not in roles_existentes:
            errores.append(f"Rol {cambio.id_rol} no existe")
            continue
        if cambio.id_permiso not in permisos_existentes:
            errores.append(f"Permiso {cambio.id_permiso} no existe")
            continue

        existente = asignaciones_existentes.get((cambio.id_rol, cambio.id_permiso))

        if cambio.asignado and not existente:
            db.add(RolesPermiso(id_rol=cambio.id_rol, id_permiso=cambio.id_permiso))
            procesados += 1
        elif not cambio.asignado and existente:
            db.delete(existente)
            procesados += 1

    db.commit()
    if errores:
        return {"detail": f"{procesados} cambios procesados", "errores": errores}
    return {"detail": f"{procesados} cambios procesados"}
