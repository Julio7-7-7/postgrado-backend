from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from database import get_db
from dependencies import get_current_user, require_permiso
from models.contratacion_docente import ContratacionDocente
from models.docente import Docente
from models.persona import Persona
from models.detalle_programa_modulo import DetalleProgramaModulo
from models.programa_version_edicion import ProgramaVersionEdicion
from models.programa_version import ProgramaVersion
from schemas.contrataciones_docente import (
    ContratacionDocenteCreate,
    ContratacionDocenteUpdate,
    ContratacionDocenteResponse,
)
from schemas.auth import UserResponse
import logging

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/contratacion-docente",
    tags=["Contratacion Docente"],
    dependencies=[Depends(get_current_user)]
)


def verificar_disponibilidad(db, id_docente, id_detalle_modulo):
    detalle = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == id_detalle_modulo
    ).first()
    if not detalle:
        return

    edicion_id = detalle.id_programa_version_edicion
    nuevo_ini = detalle.fecha_inicio
    nuevo_fin = detalle.fecha_fin

    activas = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_docente == id_docente,
        ContratacionDocente.estado != "truncado",
    ).all()

    otros_detalle_ids = [c.id_detalle_modulo for c in activas if c.id_detalle_modulo != id_detalle_modulo]
    otros_detalles_map = {}
    if otros_detalle_ids:
        otros_detalles = db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_detalle_programa_modulo.in_(otros_detalle_ids)
        ).all()
        otros_detalles_map = {d.id_detalle_programa_modulo: d for d in otros_detalles}

    if nuevo_ini and nuevo_fin:
        for c in activas:
            if c.id_detalle_modulo == id_detalle_modulo:
                continue
            otro_detalle = otros_detalles_map.get(c.id_detalle_modulo)
            if not otro_detalle:
                continue
            if otro_detalle.fecha_inicio and otro_detalle.fecha_fin:
                if otro_detalle.fecha_inicio < nuevo_fin and otro_detalle.fecha_fin > nuevo_ini:
                    raise HTTPException(
                        status_code=400,
                        detail="El docente ya tiene una contratación activa en el rango de fechas indicado",
                    )

    # Regla 2: máximo 2 por edición del programa
    count_misma_edicion = db.query(ContratacionDocente).join(
        DetalleProgramaModulo,
        ContratacionDocente.id_detalle_modulo == DetalleProgramaModulo.id_detalle_programa_modulo,
    ).filter(
        ContratacionDocente.id_docente == id_docente,
        ContratacionDocente.estado != "truncado",
        ContratacionDocente.id_detalle_modulo != id_detalle_modulo,
        DetalleProgramaModulo.id_programa_version_edicion == edicion_id,
    ).count()
    if count_misma_edicion >= 2:
        raise HTTPException(
            status_code=400,
            detail="El docente ya tiene el máximo de 2 contrataciones en esta edición del programa",
        )


def query_base(db):
    from models.modulo import Modulo
    from models.programa_version import ProgramaVersion
    from models.programa import Programa
    return db.query(ContratacionDocente).options(
        joinedload(ContratacionDocente.docente),
        joinedload(ContratacionDocente.detalle_modulo).joinedload(DetalleProgramaModulo.modulo),
        joinedload(ContratacionDocente.detalle_modulo).joinedload(DetalleProgramaModulo.programa_version_edicion).joinedload(ProgramaVersionEdicion.programa_version).joinedload(ProgramaVersion.programa),
    )


@router.post("/", response_model=ContratacionDocenteResponse, status_code=201)
def crear(data: ContratacionDocenteCreate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.crear"))):
    try:
        if not db.query(Docente).filter(Docente.id_docente == data.id_docente).first():
            raise HTTPException(status_code=400, detail="El docente especificado no existe")
        if not db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_detalle_programa_modulo == data.id_detalle_modulo
        ).first():
            raise HTTPException(status_code=400, detail="El detalle de módulo especificado no existe")

        activa = db.query(ContratacionDocente).filter(
            ContratacionDocente.id_detalle_modulo == data.id_detalle_modulo,
            ContratacionDocente.estado != "truncado",
        ).first()
        if activa:
            raise HTTPException(
                status_code=400,
                detail="Ya existe una contratación activa para este módulo. Trúncala antes de crear una nueva.",
            )

        verificar_disponibilidad(db, data.id_docente, data.id_detalle_modulo)

        nuevo = ContratacionDocente(**data.model_dump())
        detalle = db.query(DetalleProgramaModulo).filter(
            DetalleProgramaModulo.id_detalle_programa_modulo == data.id_detalle_modulo
        ).first()
        if detalle:
            nuevo.fecha_inicio = detalle.fecha_inicio
            nuevo.fecha_fin = detalle.fecha_fin
        db.add(nuevo)
        try:
            db.commit()
        except IntegrityError:
            # Carrera entre el chequeo de "ya existe una contratación activa" (arriba)
            # y el índice único uq_contratacion_vigente: si dos requests casi
            # simultáneas pasan ambas el SELECT, la segunda choca acá — mismo mensaje
            # amigable en vez de un 500 crudo (la primera sí quedó guardada).
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail="Ya existe una contratación activa para este módulo. Trúncala antes de crear una nueva.",
            )
        db.refresh(nuevo)

        # La ruta documental se inicializa automáticamente (según las etapas
        # configuradas para el tipo de programa). Sin etapas configuradas, la
        # contratación queda sin documentación hasta que se configuren.
        from routers.docentes.documentos_control import _inicializar_docs_para_contratacion
        try:
            _inicializar_docs_para_contratacion(nuevo.id_contratacion, db)
        except Exception as e:
            logger.error(f"Error inicializando documentos al crear contratación {nuevo.id_contratacion}: {e}")
            db.rollback()

        return query_base(db).filter(
            ContratacionDocente.id_contratacion == nuevo.id_contratacion
        ).first()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en crear contratación: {e}")
        db.rollback()
        raise


@router.get("/", response_model=list[ContratacionDocenteResponse])
def listar(
    docente_id: int | None = None,
    detalle_id: int | None = None,
    estado: str | None = None,
    q: str | None = None,
    programa_id: int | None = None,
    id_programa_version: int | None = None,
    id_programa_version_edicion: int | None = None,
    anio: int | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("contrataciones.ver")),
):
    try:
        query = query_base(db)
        if docente_id:
            query = query.filter(ContratacionDocente.id_docente == docente_id)
        if detalle_id:
            query = query.filter(ContratacionDocente.id_detalle_modulo == detalle_id)
        if estado:
            query = query.filter(ContratacionDocente.estado == estado)
        if q:
            query = query.join(ContratacionDocente.docente).join(
                Persona, Docente.id_persona == Persona.id_persona
            ).filter(
                or_(
                    Persona.nombre.ilike(f"%{q}%"),
                    Persona.apellido.ilike(f"%{q}%"),
                    Persona.ci.ilike(f"%{q}%"),
                    Persona.celular.ilike(f"%{q}%"),
                )
            )
        if programa_id or id_programa_version or id_programa_version_edicion or anio:
            query = (
                query
                .join(ContratacionDocente.detalle_modulo)
                .join(DetalleProgramaModulo.programa_version_edicion)
                .join(ProgramaVersionEdicion.programa_version)
            )
            if programa_id:
                query = query.filter(ProgramaVersion.id_programa == programa_id)
            if id_programa_version:
                query = query.filter(ProgramaVersion.id_programa_version == id_programa_version)
            if id_programa_version_edicion:
                query = query.filter(
                    ProgramaVersionEdicion.id_programa_version_edicion == id_programa_version_edicion
                )
            if anio:
                query = query.filter(ProgramaVersionEdicion.anio == anio)
        return query.all()
    except Exception as e:
        logger.error(f"Error en listar contrataciones: {e}")
        db.rollback()
        raise


@router.get("/{id}", response_model=ContratacionDocenteResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.ver"))):
    try:
        contratacion = query_base(db).filter(
            ContratacionDocente.id_contratacion == id
        ).first()
        if not contratacion:
            raise HTTPException(status_code=404, detail="Contratación no encontrada")
        return contratacion
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en obtener contratación: {e}")
        db.rollback()
        raise


@router.patch("/{id}", response_model=ContratacionDocenteResponse)
def editar(id: int, data: ContratacionDocenteUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.editar"))):
    try:
        contratacion = query_base(db).filter(
            ContratacionDocente.id_contratacion == id
        ).first()
        if not contratacion:
            raise HTTPException(status_code=404, detail="Contratación no encontrada")

        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(contratacion, key, value)

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail="Ese código de oferta ya está en uso por otra contratación.",
            )
        db.refresh(contratacion)

        if "codigo_oferta" in data.model_dump(exclude_unset=True):
            # Si los documentos ya estaban todos aceptados y solo faltaba el
            # código, cargarlo ahora puede formalizar la contratación sin
            # esperar un nuevo evento de aprobación de documento.
            from routers.docentes.documentos_control import _verificar_formalizacion_automatica
            _verificar_formalizacion_automatica(id, db)

        return query_base(db).filter(
            ContratacionDocente.id_contratacion == id
        ).first()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en editar contratación: {e}")
        db.rollback()
        raise


@router.patch("/{id}/truncar", response_model=ContratacionDocenteResponse)
def truncar(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.editar"))):
    try:
        contratacion = query_base(db).filter(
            ContratacionDocente.id_contratacion == id
        ).first()
        if not contratacion:
            raise HTTPException(status_code=404, detail="Contratación no encontrada")
        if contratacion.estado == "truncado":
            raise HTTPException(status_code=400, detail="La contratación ya está truncada")
        if contratacion.estado == "formalizado":
            raise HTTPException(
                status_code=400,
                detail="No se puede truncar una contratación formalizada",
            )
        contratacion.estado = "truncado"
        db.commit()
        db.refresh(contratacion)
        return query_base(db).filter(
            ContratacionDocente.id_contratacion == id
        ).first()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en truncar contratación: {e}")
        db.rollback()
        raise
