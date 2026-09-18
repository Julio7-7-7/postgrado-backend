from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.docente import Docente
from models.alumno import Alumno
from models.administrativo import Administrativo
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.contratacion_docente import ContratacionDocente
from schemas.docente import DocenteCreate, DocenteUpdate, DocenteResponse, DocenteBuscarResponse
from schemas.auth import UserResponse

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

    filas_administrativos = db.query(Administrativo).filter(or_(
        Administrativo.nombre.ilike(patron),
        Administrativo.apellido.ilike(patron),
        Administrativo.ci.ilike(patron),
        Administrativo.correo.ilike(patron),
    )).order_by(Administrativo.apellido, Administrativo.nombre).limit(limit).all()

    todos = [*filas_docentes, *filas_alumnos, *filas_administrativos]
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
    for titular, es_docente in [*[(d, True) for d in filas_docentes], *[(a, False) for a in filas_alumnos], *[(t, False) for t in filas_administrativos]]:
        clave = (titular.ci or "").lower() or (titular.correo or "").lower()
        if not clave or clave in claves_vistas:
            continue
        claves_vistas.add(clave)
        if es_docente:
            id_docente = titular.id_docente
        else:
            id_docente = next((d.id_docente for d in filas_docentes if d.ci == titular.ci), None)
        respuestas.append(
            DocenteBuscarResponse(
                id_usuario=titular.id_usuario,
                email=titular.correo or "",
                ci=titular.ci,
                expedido=getattr(titular, "expedido", None),
                nombre=titular.nombre,
                apellido=titular.apellido,
                genero=getattr(titular, "genero", None),
                celular=titular.celular,
                roles=roles_por_usuario.get(titular.id_usuario, []),
                es_docente=es_docente,
                id_docente=id_docente,
            )
        )
    return respuestas[:limit]

@router.post("/", response_model=DocenteResponse, status_code=201)
def crear(data: DocenteCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.crear"))):
    existente = db.query(Docente).filter(
        (Docente.ci == data.ci) | (Docente.correo == data.correo)
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un docente con ese CI o correo")

    nuevo = Docente(**data.model_dump())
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
    query = db.query(Docente)
    if estado:
        query = query.filter(Docente.estado == estado)
    docentes = query.order_by(Docente.apellido, Docente.nombre).all()
    ids_con_contratos = _ids_con_contratos(db)
    respuestas = []
    for d in docentes:
        r = DocenteResponse.model_validate(d)
        r.tiene_modulos_activos = d.id_docente in ids_con_contratos
        respuestas.append(r)
    return respuestas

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

    if "ci" in cambios or "correo" in cambios:
        filtros = []
        if "ci" in cambios:
            filtros.append(Docente.ci == cambios["ci"])
        if "correo" in cambios:
            filtros.append(Docente.correo == cambios["correo"])
        existente = db.query(Docente).filter(
            or_(*filtros), Docente.id_docente != id
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Ya existe otro docente con ese CI o correo")

    # Si cambia el correo, debe mantenerse sincronizado con el Usuario de login
    # asociado al docente (su email es el que se usa para acceder al sistema).
    if "correo" in cambios:
        nuevo_correo = cambios["correo"]
        # El nuevo correo no debe pertenecer a OTRO usuario (distinto del propio docente).
        otro_usuario = db.query(Usuario).filter(
            Usuario.email == nuevo_correo,
            Usuario.id_usuario != docente.id_usuario,
        ).first()
        if otro_usuario:
            raise HTTPException(
                status_code=400,
                detail="Ese correo ya está asociado a otro usuario del sistema",
            )
        if docente.id_usuario:
            usuario_docente = db.query(Usuario).filter(
                Usuario.id_usuario == docente.id_usuario
            ).first()
            if usuario_docente:
                usuario_docente.email = nuevo_correo

    for key, value in cambios.items():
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
