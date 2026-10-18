from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload
from models.persona import Persona
from models.usuario_rol import UsuarioRol
from schemas.persona import PersonaConflictoInfo

CAMPOS_PERSONA = (
    "ci", "pasaporte", "correo", "nombre", "apellido",
    "celular", "direccion", "fecha_nacimiento", "genero", "expedido",
)


def _roles_de_persona(db: Session, persona: Persona) -> list[str]:
    if not persona.id_usuario:
        return []
    return [
        ur.rol.nombre
        for ur in db.query(UsuarioRol).options(joinedload(UsuarioRol.rol))
        .filter(UsuarioRol.id_usuario == persona.id_usuario).all()
        if ur.rol
    ]


def _roles_de_personas_batch(db: Session, personas: list[Persona]) -> dict[int, list[str]]:
    """Versión por lote de _roles_de_persona(): una sola query para toda la
    lista en vez de una por persona — usar siempre que se serialice una
    LISTA (ej. resultados de /buscar), nunca para una sola persona."""
    usuarios_ids = {p.id_usuario for p in personas if p.id_usuario}
    roles: dict[int, list[str]] = {}
    if not usuarios_ids:
        return roles
    for ur in db.query(UsuarioRol).options(joinedload(UsuarioRol.rol)).filter(
        UsuarioRol.id_usuario.in_(usuarios_ids)
    ).all():
        if ur.rol:
            roles.setdefault(ur.id_usuario, []).append(ur.rol.nombre)
    return roles


def _buscar_persona_existente(db: Session, ci: str | None, pasaporte: str | None, correo: str) -> Persona | None:
    if ci:
        p = db.query(Persona).filter(Persona.ci == ci).first()
        if p:
            return p
    if pasaporte:
        p = db.query(Persona).filter(Persona.pasaporte == pasaporte).first()
        if p:
            return p
    return db.query(Persona).filter(Persona.correo == correo).first()


def resolver_o_crear_persona(db: Session, data, confirmar_vinculo: bool) -> Persona:
    """Busca una Persona existente por CI/pasaporte/correo. Si la encuentra y el
    caller no vino con `confirmar_vinculo=True` (ej. porque no pasó por el
    buscador manual), corta con 409 para que el frontend muestre el diálogo de
    "esta persona ya existe" antes de vincular. Si no encuentra, crea una nueva.
    """
    datos = data.model_dump()
    existente = _buscar_persona_existente(db, datos.get("ci"), datos.get("pasaporte"), datos["correo"])

    if existente:
        if not confirmar_vinculo:
            raise HTTPException(status_code=409, detail={
                "mensaje": f"Ya existe una persona registrada con ese {'CI' if datos.get('ci') else 'correo'}.",
                "persona_existente": PersonaConflictoInfo(
                    id_persona=existente.id_persona,
                    ci=existente.ci,
                    correo=existente.correo,
                    nombre=existente.nombre,
                    apellido=existente.apellido,
                    celular=existente.celular,
                    expedido=existente.expedido,
                    genero=existente.genero,
                    es_alumno=existente.alumno is not None,
                    es_docente=existente.docente is not None,
                    es_administrativo=existente.administrativo is not None,
                    roles=_roles_de_persona(db, existente),
                ).model_dump(),
            })
        return existente

    campos = {k: datos[k] for k in CAMPOS_PERSONA if k in datos}
    nueva = Persona(**campos)
    db.add(nueva)
    db.flush()
    return nueva
