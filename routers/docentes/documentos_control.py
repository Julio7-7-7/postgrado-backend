from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session, joinedload
from datetime import date
from database import get_db
from dependencies import get_current_user, require_permiso
from models.control_documentacion_contratacion import ControlDocumentacionContratacion
from models.contratacion_docente import ContratacionDocente
from models.etapa_contratacion import EtapaContratacion
from models.etapa_requisito import EtapaRequisito
from schemas.control_documentacion_contratacion import (
    ControlDocContratacionUpdate,
    ControlDocContratacionResponse,
)
from schemas.auth import UserResponse
from routers._utils import nombre_usuario
import uuid
import os
import logging

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/doc-contratacion",
    tags=["Documentos Contratacion"],
    dependencies=[Depends(get_current_user)],
)

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "media", "contratos_doc")


def _inicializar_docs_para_contratacion(contratacion_id: int, db: Session) -> bool:
    """Inicializa control_documentacion_contratacion para una contratación.

    Crea registros basándose en las etapas configuradas para el tipo de programa
    y asigna la primera etapa como actual. Retorna True si se inicializó,
    False si no había etapas configuradas o ya existían documentos.
    """
    from models.detalle_programa_modulo import DetalleProgramaModulo
    from models.programa_version_edicion import ProgramaVersionEdicion
    from models.programa_version import ProgramaVersion

    existentes = db.query(ControlDocumentacionContratacion).filter(
        ControlDocumentacionContratacion.id_contratacion == contratacion_id
    ).count()
    if existentes > 0:
        return False

    contratacion = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_contratacion == contratacion_id
    ).first()
    if not contratacion:
        return False

    detalle = db.query(DetalleProgramaModulo).filter(
        DetalleProgramaModulo.id_detalle_programa_modulo == contratacion.id_detalle_modulo
    ).first()
    if not detalle:
        return False

    pv = db.query(ProgramaVersion).join(
        ProgramaVersionEdicion, ProgramaVersionEdicion.id_programa_version == ProgramaVersion.id_programa_version
    ).filter(ProgramaVersionEdicion.id_programa_version_edicion == detalle.id_programa_version_edicion).first()
    if not pv:
        return False

    etapas = db.query(EtapaContratacion).filter(
        EtapaContratacion.id_tipo_programa == pv.programa.id_tipo_programa
    ).order_by(EtapaContratacion.orden.asc()).all()

    if not etapas:
        return False

    primera_etapa = etapas[0]
    contratacion.id_etapa_actual = primera_etapa.id_etapa

    for etapa in etapas:
        requisitos_etapa = db.query(EtapaRequisito).filter(
            EtapaRequisito.id_etapa == etapa.id_etapa
        ).order_by(EtapaRequisito.orden.asc()).all()
        for req in requisitos_etapa:
            nuevo_doc = ControlDocumentacionContratacion(
                id_contratacion=contratacion_id,
                id_requisito=req.id_requisito,
                id_etapa=etapa.id_etapa,
                estado="pendiente",
            )
            db.add(nuevo_doc)

    db.commit()
    db.refresh(contratacion)
    return True


def _cargar_con_relations(query):
    return query.options(
        joinedload(ControlDocumentacionContratacion.requisito),
        joinedload(ControlDocumentacionContratacion.etapa),
        joinedload(ControlDocumentacionContratacion.contratacion),
    )


def _serializar_docs(db: Session, docs) -> list[dict]:
    return [
        {
            **ControlDocContratacionResponse.model_validate(d).model_dump(),
            "revisado_por": nombre_usuario(db, d.revisado_por_id_usuario),
        }
        for d in docs
    ]


@router.get("/", response_model=list[ControlDocContratacionResponse])
def listar(
    contratacion_id: int | None = None,
    etapa_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("contrataciones.ver")),
):
    query = db.query(ControlDocumentacionContratacion)
    if contratacion_id:
        query = query.filter(ControlDocumentacionContratacion.id_contratacion == contratacion_id)
    if etapa_id:
        query = query.filter(ControlDocumentacionContratacion.id_etapa == etapa_id)
    return _serializar_docs(db, _cargar_con_relations(query.order_by(
        ControlDocumentacionContratacion.id_etapa.asc(),
        ControlDocumentacionContratacion.id_control_doc_contratacion.asc(),
    )).all())


@router.get("/{id}", response_model=ControlDocContratacionResponse)
def obtener(id: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.ver"))):
    doc = _cargar_con_relations(db.query(ControlDocumentacionContratacion)).filter(
        ControlDocumentacionContratacion.id_control_doc_contratacion == id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return _serializar_docs(db, [doc])[0]


@router.post("/inicializar/{id_contratacion}", response_model=list[ControlDocContratacionResponse], status_code=201)
def inicializar_documentos(id_contratacion: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.crear"))):
    contratacion = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_contratacion == id_contratacion
    ).first()
    if not contratacion:
        raise HTTPException(status_code=404, detail="Contratación no encontrada")

    inicializado = _inicializar_docs_para_contratacion(id_contratacion, db)
    if not inicializado:
        raise HTTPException(status_code=400, detail="No hay etapas configuradas para el tipo de programa de esta contratación o ya existen documentos")

    return _serializar_docs(db, _cargar_con_relations(db.query(ControlDocumentacionContratacion)).filter(
        ControlDocumentacionContratacion.id_contratacion == id_contratacion
    ).all())


@router.post("/{id}/subir", response_model=ControlDocContratacionResponse, status_code=200)
async def subir_documento(id: int, archivo: UploadFile = File(...), db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.editar"))):
    doc = db.query(ControlDocumentacionContratacion).filter(
        ControlDocumentacionContratacion.id_control_doc_contratacion == id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado")

    contratacion = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_contratacion == doc.id_contratacion
    ).first()
    if contratacion.estado in ("truncado", "formalizado"):
        raise HTTPException(status_code=400, detail="No se pueden subir documentos a una contratación truncada o formalizada")

    if contratacion.id_etapa_actual != doc.id_etapa:
        raise HTTPException(status_code=400, detail="Solo se pueden subir documentos de la etapa actual")

    # Secuencia obligatoria: sin archivo solo se puede subir el primer requisito pendiente de la etapa.
    if not doc.url_documento:
        docs_etapa = db.query(ControlDocumentacionContratacion).filter(
            ControlDocumentacionContratacion.id_contratacion == doc.id_contratacion,
            ControlDocumentacionContratacion.id_etapa == doc.id_etapa,
        ).order_by(ControlDocumentacionContratacion.id_control_doc_contratacion.asc()).all()
        primero_pendiente = next((d for d in docs_etapa if not d.url_documento), None)
        if primero_pendiente is not None and primero_pendiente.id_control_doc_contratacion != doc.id_control_doc_contratacion:
            raise HTTPException(status_code=400, detail="Suba los documentos de la etapa en orden (hay un documento anterior pendiente)")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(archivo.filename)[1] if archivo.filename else ".pdf"
    filename = f"{uuid.uuid4()}{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)

    content = await archivo.read()
    with open(filepath, "wb") as f:
        f.write(content)

    doc.url_documento = f"/media/contratos_doc/{filename}"
    doc.estado = "entregado"
    db.commit()
    db.refresh(doc)

    return _serializar_docs(db, [_cargar_con_relations(db.query(ControlDocumentacionContratacion)).filter(
        ControlDocumentacionContratacion.id_control_doc_contratacion == id
    ).first()])[0]


@router.patch("/{id}", response_model=ControlDocContratacionResponse)
def actualizar_estado(id: int, data: ControlDocContratacionUpdate, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.editar"))):
    doc = db.query(ControlDocumentacionContratacion).filter(
        ControlDocumentacionContratacion.id_control_doc_contratacion == id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado")

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(doc, key, value)
    if doc.estado in ("aceptado", "rechazado"):
        doc.revisado_por_id_usuario = current_user.id_usuario
        doc.fecha_revision = date.today()
    db.commit()
    db.refresh(doc)

    return _serializar_docs(db, [_cargar_con_relations(db.query(ControlDocumentacionContratacion)).filter(
        ControlDocumentacionContratacion.id_control_doc_contratacion == id
    ).first()])[0]


@router.post("/{id_contratacion}/avanzar-etapa", response_model=list[ControlDocContratacionResponse])
def avanzar_etapa(id_contratacion: int, db: Session = Depends(get_db), current_user: UserResponse = Depends(require_permiso("contrataciones.editar"))):
    contratacion = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_contratacion == id_contratacion
    ).first()
    if not contratacion:
        raise HTTPException(status_code=404, detail="Contratación no encontrada")
    if contratacion.estado in ("truncado", "formalizado"):
        raise HTTPException(status_code=400, detail="No se puede avanzar una contratación truncada o formalizada")
    if not contratacion.id_etapa_actual:
        raise HTTPException(status_code=400, detail="La contratación no tiene etapa actual asignada")

    docs_etapa_actual = db.query(ControlDocumentacionContratacion).filter(
        ControlDocumentacionContratacion.id_contratacion == id_contratacion,
        ControlDocumentacionContratacion.id_etapa == contratacion.id_etapa_actual,
        ControlDocumentacionContratacion.estado != "aceptado",
    ).all()

    if docs_etapa_actual:
        raise HTTPException(
            status_code=400,
            detail=f"Hay {len(docs_etapa_actual)} documentos pendientes de revisión en la etapa actual",
        )

    etapa_actual = db.query(EtapaContratacion).filter(
        EtapaContratacion.id_etapa == contratacion.id_etapa_actual
    ).first()

    siguiente = db.query(EtapaContratacion).filter(
        EtapaContratacion.id_tipo_programa == etapa_actual.id_tipo_programa,
        EtapaContratacion.orden > etapa_actual.orden,
    ).order_by(EtapaContratacion.orden.asc()).first()

    if siguiente:
        contratacion.id_etapa_actual = siguiente.id_etapa
    else:
        contratacion.estado = "formalizado"

    db.commit()
    db.refresh(contratacion)

    return _serializar_docs(db, _cargar_con_relations(db.query(ControlDocumentacionContratacion)).filter(
        ControlDocumentacionContratacion.id_contratacion == id_contratacion
    ).all())
