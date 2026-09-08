from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import or_
from database import get_db
from dependencies import get_current_user, require_permiso
from models.docente import Docente
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from models.contratacion_docente import ContratacionDocente
from schemas.docente import DocenteCreate, DocenteUpdate, DocenteResponse
from schemas.auth import UserResponse
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

router = APIRouter(
    prefix="/docentes",
    tags=["Docentes"],
    dependencies=[Depends(get_current_user)]
)

@router.post("/", response_model=DocenteResponse, status_code=201)
def crear(data: DocenteCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.crear"))):
    existente = db.query(Docente).filter(
        (Docente.ci == data.ci) | (Docente.correo == data.correo)
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un docente con ese CI o correo")

    nuevo = Docente(**data.model_dump())

    usuario_existente = db.query(Usuario).filter(Usuario.email == data.correo).first()
    password_inicial = None
    usuario_creado = False

    if usuario_existente:
        nuevo.id_usuario = usuario_existente.id_usuario
    else:
        password_inicial = data.ci
        rol_docente = db.query(Rol).filter(Rol.nombre == "docente").first()
        if not rol_docente:
            raise HTTPException(status_code=500, detail="Rol 'docente' no encontrado en el sistema")
        usuario = Usuario(
            email=data.correo,
            password_hash=pwd_context.hash(password_inicial),
            activo=True,
            must_change_password=True,
        )
        db.add(usuario)
        db.flush()
        db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=rol_docente.id_rol))
        rol_alumno = db.query(Rol).filter(Rol.nombre == "alumno").first()
        if rol_alumno:
            db.add(UsuarioRol(id_usuario=usuario.id_usuario, id_rol=rol_alumno.id_rol))
        nuevo.id_usuario = usuario.id_usuario
        usuario_creado = True

    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    resp = DocenteResponse.model_validate(nuevo)
    resp.tiene_modulos_activos = False
    resp.usuario_creado = usuario_creado
    resp.email_login = data.correo
    resp.password_inicial = password_inicial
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
    docentes = query.all()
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
