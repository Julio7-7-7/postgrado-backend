from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.docente import Docente
from models.persona import Persona
from models.usuario import Usuario
from models.contratacion_docente import ContratacionDocente
from schemas.docente import DocenteCreate, DocenteUpdate, DocenteResponse, DocenteBuscarResponse
from schemas.auth import UserResponse
from routers.personas._persona_utils import resolver_o_crear_persona, _roles_de_personas_batch

router = APIRouter(
    prefix="/docentes",
    tags=["Docentes"],
    dependencies=[Depends(get_current_user)]
)

@router.get("/buscar", response_model=list[DocenteBuscarResponse])
def buscar_personas(
    q: str = Query(..., min_length=1, max_length=80),
    limit: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("docentes.crear")),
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
        DocenteBuscarResponse(
            id_usuario=p.id_usuario,
            email=p.correo,
            ci=p.ci,
            expedido=p.expedido,
            nombre=p.nombre,
            apellido=p.apellido,
            genero=p.genero,
            celular=p.celular,
            roles=roles_map.get(p.id_usuario, []),
            es_docente=p.docente is not None,
            id_docente=p.docente.id_docente if p.docente else None,
        )
        for p in personas
    ]

@router.post("/", response_model=DocenteResponse, status_code=201)
def crear(data: DocenteCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.crear"))):
    persona = resolver_o_crear_persona(db, data, data.confirmar_vinculo)

    if persona.docente:
        raise HTTPException(status_code=400, detail="Esa persona ya tiene un perfil de docente")

    datos = data.model_dump()
    nuevo = Docente(
        id_persona=persona.id_persona,
        grado=datos.get("grado"),
        titulo=datos.get("titulo"),
        estado=datos.get("estado", "activo"),
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    resp = DocenteResponse.model_validate(nuevo)
    resp.tiene_modulos_activos = False
    return resp

def _ids_con_contratos(db: Session) -> set[int]:
    filas = db.query(ContratacionDocente.id_docente).filter(
        ContratacionDocente.estado != "truncado",
    ).distinct().all()
    return {r[0] for r in filas}

@router.get("/", response_model=list[DocenteResponse])
def listar(estado: str | None = None, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.ver"))):
    query = db.query(Docente).join(Persona, Docente.id_persona == Persona.id_persona)
    if estado:
        query = query.filter(Docente.estado == estado)
    docentes = query.order_by(Persona.apellido, Persona.nombre).all()
    ids_con_contratos = _ids_con_contratos(db)
    respuestas = []
    for d in docentes:
        r = DocenteResponse.model_validate(d)
        r.tiene_modulos_activos = d.id_docente in ids_con_contratos
        respuestas.append(r)
    return respuestas

@router.get("/mi-perfil", response_model=DocenteResponse)
def mi_perfil(db: Session = Depends(get_db), current_user: UserResponse = Depends(get_current_user)):
    if current_user.profile_type != "docente" or not current_user.id_profile:
        raise HTTPException(status_code=400, detail="El usuario actual no es un docente")
    docente = db.query(Docente).filter(Docente.id_docente == current_user.id_profile).first()
    if not docente:
        raise HTTPException(status_code=404, detail="Perfil de docente no encontrado")
    r = DocenteResponse.model_validate(docente)
    r.tiene_modulos_activos = docente.id_docente in _ids_con_contratos(db)
    return r

@router.get("/{id}", response_model=DocenteResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.ver"))):
    docente = db.query(Docente).filter(Docente.id_docente == id).first()
    if not docente:
        raise HTTPException(status_code=404, detail="No encontrado")
    resp = DocenteResponse.model_validate(docente)
    resp.tiene_modulos_activos = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_docente == id,
        ContratacionDocente.estado != "truncado",
    ).first() is not None
    return resp

@router.patch("/{id}", response_model=DocenteResponse)
def editar(id: int, data: DocenteUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.editar"))):
    docente = db.query(Docente).filter(Docente.id_docente == id).first()
    if not docente:
        raise HTTPException(status_code=404, detail="No encontrado")

    cambios = data.model_dump(exclude_unset=True)
    persona = docente.persona

    campos_persona = {"ci", "correo", "nombre", "apellido", "genero", "expedido", "celular"}
    cambios_persona = {k: v for k, v in cambios.items() if k in campos_persona}
    cambios_docente = {k: v for k, v in cambios.items() if k not in campos_persona}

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
            usuario_docente = db.query(Usuario).filter(Usuario.id_usuario == persona.id_usuario).first()
            if usuario_docente:
                usuario_docente.email = nuevo_correo

    for key, value in cambios_persona.items():
        setattr(persona, key, value)
    for key, value in cambios_docente.items():
        setattr(docente, key, value)

    db.commit()
    db.refresh(docente)
    resp = DocenteResponse.model_validate(docente)
    resp.tiene_modulos_activos = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_docente == id,
        ContratacionDocente.estado != "truncado",
    ).first() is not None
    return resp

@router.patch("/{id}/cancelar", response_model=DocenteResponse)
def cancelar(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.editar"))):
    docente = db.query(Docente).filter(Docente.id_docente == id).first()
    if not docente:
        raise HTTPException(status_code=404, detail="No encontrado")
    if docente.estado == "inactivo":
        raise HTTPException(status_code=400, detail="El docente ya está inactivo")
    contratos_activos = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_docente == id,
        ContratacionDocente.estado != "truncado",
    ).first()
    if contratos_activos:
        raise HTTPException(
            status_code=400,
            detail="No se puede dar de baja al docente porque tiene contrataciones activas"
        )
    docente.estado = "inactivo"
    db.commit()
    db.refresh(docente)
    resp = DocenteResponse.model_validate(docente)
    resp.tiene_modulos_activos = False
    return resp
