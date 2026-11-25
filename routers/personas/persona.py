from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
from database import get_db
from models.usuario import Usuario
from models.persona import Persona
from models.alumno import Alumno
from models.docente import Docente
from models.administrativo import Administrativo
from models.usuario_rol import UsuarioRol
from schemas.persona import PersonaCombinadaResponse, PaginatedPersonasResponse
from dependencies import get_current_user, require_permiso
from schemas.auth import UserResponse

router = APIRouter(
    prefix="/personas",
    tags=["Personas"],
    dependencies=[Depends(get_current_user)],
)

MODELOS = {
    "alumno": (Alumno, "id_alumno"),
    "docente": (Docente, "id_docente"),
    "administrativo": (Administrativo, "id_administrativo"),
}


def _roles_de_usuarios(db: Session, usuarios_ids: set[int]) -> dict[int, list[str]]:
    roles: dict[int, list[str]] = {}
    if not usuarios_ids:
        return roles
    for ur in db.query(UsuarioRol).options(joinedload(UsuarioRol.rol)).filter(
        UsuarioRol.id_usuario.in_(usuarios_ids)
    ).all():
        if ur.rol:
            roles.setdefault(ur.id_usuario, []).append(ur.rol.nombre)
    return roles


def _recoger_filas(
    db: Session,
    tipo: str | None,
    con_cuenta: str | None,
    activo: str | None,
    patron: str | None,
) -> list[dict]:
    tipos = list(MODELOS) if tipo is None else [tipo]
    filas: list[dict] = []

    for t in tipos:
        model, id_col = MODELOS[t]
        query = db.query(model, Persona).join(Persona, model.id_persona == Persona.id_persona)
        if con_cuenta == "si":
            query = query.filter(Persona.id_usuario.isnot(None))
        elif con_cuenta == "no":
            query = query.filter(Persona.id_usuario.is_(None))
        if activo in ("si", "no"):
            query = query.join(
                Usuario, Persona.id_usuario == Usuario.id_usuario
            ).filter(Usuario.activo.is_(activo == "si"))
        if patron:
            condiciones = [
                Persona.correo.ilike(patron),
                Persona.nombre.ilike(patron),
                Persona.apellido.ilike(patron),
                Persona.ci.ilike(patron),
                Persona.celular.ilike(patron),
            ]
            # numero_registro solo existe en Alumno — en esta iteracion "model" es
            # Alumno/Docente/Administrativo segun el tipo que se este recorriendo.
            if hasattr(model, "numero_registro"):
                condiciones.append(model.numero_registro.ilike(patron))
            query = query.filter(or_(*condiciones))
        for r, p in query.all():
            filas.append({
                "tipo": t,
                "id_persona": getattr(r, id_col),
                "ci": p.ci,
                "pasaporte": p.pasaporte,
                "correo": p.correo,
                "nombre": p.nombre,
                "apellido": p.apellido,
                "celular": p.celular,
                "cargo": getattr(r, "cargo", None),
                "grado": getattr(r, "grado", None),
                "titulo": getattr(r, "titulo", None),
                "estado": getattr(r, "estado", None),
                "id_usuario": p.id_usuario,
                "email_login": None,
                "activo": None,
            })

    usuarios_ids = {f["id_usuario"] for f in filas if f.get("id_usuario")}
    if usuarios_ids:
        usuarios_map = {u.id_usuario: u for u in db.query(Usuario).filter(
            Usuario.id_usuario.in_(usuarios_ids)
        ).all()}
        for f in filas:
            u = usuarios_map.get(f["id_usuario"])
            if u:
                f["email_login"] = u.email
                f["activo"] = u.activo
    return filas


@router.get("/", response_model=PaginatedPersonasResponse)
def listar_personas(
    tipo: str | None = Query(None, pattern="^(alumno|docente|administrativo)$"),
    con_cuenta: str | None = Query(None, pattern="^(si|no)$"),
    activo: str | None = Query(None, pattern="^(si|no)$"),
    q: str | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("usuarios.gestionar")),
):
    patron = f"%{q.strip()}%" if q else None
    filas = _recoger_filas(db, tipo, con_cuenta, activo, patron)

    filas.sort(key=lambda f: ((f["apellido"] or "").lower(), (f["nombre"] or "").lower()))
    total = len(filas)
    pages = max(1, (total + per_page - 1) // per_page)
    if page > pages:
        page = pages

    corte = filas[(page - 1) * per_page: page * per_page]
    roles = _roles_de_usuarios(db, {f["id_usuario"] for f in corte if f.get("id_usuario")})
    items = [PersonaCombinadaResponse(**f, roles=roles.get(f["id_usuario"], [])) for f in corte]

    return PaginatedPersonasResponse(
        items=items,
        total=total,
        page=page,
        per_page=per_page,
        pages=pages,
    )
