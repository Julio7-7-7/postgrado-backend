from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session, joinedload
from datetime import date
from database import get_db
from dependencies import get_current_user, require_permiso
from models.control_documentacion_contratacion import ControlDocumentacionContratacion
from models.contratacion_docente import ContratacionDocente
from models.tipo_programa_requisito import TipoProgramaRequisito
from schemas.control_documentacion_contratacion import (
    ControlDocContratacionUpdate,
    ControlDocContratacionResponse,
)
from schemas.auth import UserResponse
from routers._utils import (
    nombres_usuarios_batch, MAX_FILE_SIZE, FORMATOS_PERMITIDOS,
    _magic_bytes_valido, _comprimir_imagen, _formato_bytes,
)
from routers.media import MEDIA_ROOT
import uuid
import os
import logging

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/doc-contratacion",
    tags=["Documentos Contratacion"],
    dependencies=[Depends(get_current_user)],
)

UPLOAD_DIR = str(MEDIA_ROOT / "contratos_doc")


def _inicializar_docs_para_contratacion(contratacion_id: int, db: Session) -> bool:
    """Inicializa control_documentacion_contratacion para una contratación.

    Arma de una sola vez el checklist plano de requisitos exigidos para el
    tipo de programa, en el orden configurado en /ruta-documental-docentes
    (sin etapas — mismo patrón que generar_control_documentacion() para
    estudiantes). Retorna True si se inicializó, False si no hay requisitos
    configurados o ya existían documentos.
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

    requisitos_ids = [
        r[0] for r in db.query(TipoProgramaRequisito.id_requisito).filter(
            TipoProgramaRequisito.id_tipo_programa == pv.programa.id_tipo_programa
        ).order_by(TipoProgramaRequisito.orden).all()
    ]
    if not requisitos_ids:
        return False

    for id_requisito in requisitos_ids:
        db.add(ControlDocumentacionContratacion(
            id_contratacion=contratacion_id,
            id_requisito=id_requisito,
            estado="pendiente",
        ))

    db.commit()
    db.refresh(contratacion)
    return True


def _verificar_formalizacion_automatica(id_contratacion: int, db: Session):
    """Si todos los requisitos de la contratación quedaron aceptados, la
    formaliza sola — mismo patrón que verificar_inscripcion_automatica()
    para estudiantes."""
    contratacion = db.query(ContratacionDocente).filter(
        ContratacionDocente.id_contratacion == id_contratacion
    ).first()
    if not contratacion or contratacion.estado in ("truncado", "formalizado"):
        return

    docs = db.query(ControlDocumentacionContratacion).filter(
        ControlDocumentacionContratacion.id_contratacion == id_contratacion
    ).all()
    if not docs:
        return

    # El código de oferta lo carga Anzio días después de iniciada la
    # contratación — aunque ya estén todos los documentos aceptados, no se
    # formaliza hasta que esté cargado (ver AGENTS.md / modelo).
    if all(d.estado == "aceptado" for d in docs) and contratacion.codigo_oferta:
        contratacion.estado = "formalizado"
        db.commit()


def _cargar_con_relations(query):
    return query.options(
        joinedload(ControlDocumentacionContratacion.requisito),
        joinedload(ControlDocumentacionContratacion.contratacion),
    )


def _serializar_docs(db: Session, docs) -> list[dict]:
    nombres = nombres_usuarios_batch(db, {d.revisado_por_id_usuario for d in docs if d.revisado_por_id_usuario})
    return [
        {
            **ControlDocContratacionResponse.model_validate(d).model_dump(),
            "revisado_por": nombres.get(d.revisado_por_id_usuario),
        }
        for d in docs
    ]


@router.get("/", response_model=list[ControlDocContratacionResponse])
def listar(
    contratacion_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(require_permiso("contrataciones.ver")),
):
    query = db.query(ControlDocumentacionContratacion)
    if contratacion_id:
        query = query.filter(ControlDocumentacionContratacion.id_contratacion == contratacion_id)
    return _serializar_docs(db, _cargar_con_relations(query.order_by(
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
        raise HTTPException(status_code=400, detail="No hay requisitos configurados para el tipo de programa de esta contratación (configurá la Ruta Documental primero) o ya existen documentos")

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

    content = await archivo.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Archivo demasiado grande (~{_formato_bytes(len(content))}). "
                   f"Máximo permitido: {_formato_bytes(MAX_FILE_SIZE)}.",
        )

    extension = (os.path.splitext(archivo.filename)[1].lstrip(".").lower() if archivo.filename else "") or "pdf"
    if extension not in FORMATOS_PERMITIDOS:
        raise HTTPException(
            status_code=400,
            detail=f"Formato no soportado: {extension}. Use: {', '.join(FORMATOS_PERMITIDOS)}",
        )
    _magic_bytes_valido(content, extension)
    content = _comprimir_imagen(content, extension)

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    filename = f"{uuid.uuid4()}.{extension}"
    filepath = os.path.join(UPLOAD_DIR, filename)
    with open(filepath, "wb") as f:
        f.write(content)

    doc.url_documento = f"/media/contratos_doc/{filename}"
    doc.estado = "entregado"
    doc.fecha_entrega = date.today()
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

    if doc.estado == "aceptado" and not (doc.numero_cite or "").strip():
        db.rollback()
        raise HTTPException(status_code=400, detail="El número de documento es obligatorio para aceptar un requisito")

    if doc.estado in ("aceptado", "rechazado"):
        doc.revisado_por_id_usuario = current_user.id_usuario
        doc.fecha_revision = date.today()
    db.commit()

    if doc.estado == "aceptado":
        _verificar_formalizacion_automatica(doc.id_contratacion, db)

    db.refresh(doc)
    return _serializar_docs(db, [_cargar_con_relations(db.query(ControlDocumentacionContratacion)).filter(
        ControlDocumentacionContratacion.id_control_doc_contratacion == id
    ).first()])[0]
