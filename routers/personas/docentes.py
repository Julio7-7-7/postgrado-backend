from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, func
from database import get_db
from dependencies import get_current_user, require_permiso
from models.docente import Docente
from models.alumno import Alumno
from models.administrativo import Administrativo
from models.usuario import Usuario
from models.usuario_rol import UsuarioRol
from models.rol import Rol
from models.contratacion_docente import ContratacionDocente
from schemas.docente import DocenteCreate, DocenteUpdate, DocenteResponse, DocenteBuscarResponse
from schemas.auth import UserResponse
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

router = APIRouter(
    prefix="/docentes",
    tags=["Docentes"],
    dependencies=[Depends(get_current_user)]
)

def _asegurar_rol_docente(db: Session, id_usuario: int) -> None:
    rol_docente = db.query(Rol).filter(Rol.nombre == "docente").first()
    if not rol_docente:
        raise HTTPException(status_code=500, detail="Rol 'docente' no encontrado en el sistema")
    existe = db.query(UsuarioRol).filter(
        UsuarioRol.id_usuario == id_usuario,
        UsuarioRol.id_rol == rol_docente.id_rol,
    ).first()
    if not existe:
        db.add(UsuarioRol(id_usuario=id_usuario, id_rol=rol_docente.id_rol))

@router.get("/buscar", response_model=list[DocenteBuscarResponse])
def buscar_personas(
    q: str = Query(..., min_length=1, max_length=80),
    limit: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("docentes.crear")),
):
    patron = f"%{q.strip()}%"
    usuarios = (
        db.query(Usuario)
        .options(
            joinedload(Usuario.usuario_roles),
            joinedload(Usuario.alumno),
            joinedload(Usuario.docente),
            joinedload(Usuario.administrativo),
        )
        .outerjoin(Usuario.alumno)
        .outerjoin(Usuario.docente)
        .outerjoin(Usuario.administrativo)
        .filter(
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
        .order_by(
            func.coalesce(Alumno.apellido, Docente.apellido, Administrativo.apellido, ''),
            func.coalesce(Alumno.nombre, Docente.nombre, Administrativo.nombre, ''),
        )
        .limit(limit)
        .all()
    )

    respuestas = []
    for u in usuarios:
        perfil = u.docente or u.administrativo or u.alumno
        respuestas.append(
            DocenteBuscarResponse(
                id_usuario=u.id_usuario,
                email=u.email,
                ci=perfil.ci if perfil else None,
                nombre=perfil.nombre if perfil else None,
                apellido=perfil.apellido if perfil else None,
                genero=getattr(perfil, "genero", None) if perfil else None,
                celular=getattr(perfil, "celular", None) if perfil else None,
                roles=[r.nombre for r in u.roles],
                es_docente=u.docente is not None,
                id_docente=u.docente.id_docente if u.docente else None,
            )
        )
    return respuestas

@router.post("/", response_model=DocenteResponse, status_code=201)
def crear(data: DocenteCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("docentes.crear"))):
    existente = db.query(Docente).filter(
        (Docente.ci == data.ci) | (Docente.correo == data.correo)
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un docente con ese CI o correo")

    nuevo = Docente(**data.model_dump())

    password_inicial = None
    usuario_creado = False

    if data.id_usuario:
        usuario_existente = db.query(Usuario).filter(Usuario.id_usuario == data.id_usuario).first()
        if not usuario_existente:
            raise HTTPException(status_code=400, detail="El usuario a vincular no existe")
        _asegurar_rol_docente(db, usuario_existente.id_usuario)
        nuevo.id_usuario = usuario_existente.id_usuario
    else:
        usuario_existente = db.query(Usuario).filter(Usuario.email == data.correo).first()
        if usuario_existente:
            nuevo.id_usuario = usuario_existente.id_usuario
            _asegurar_rol_docente(db, usuario_existente.id_usuario)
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
