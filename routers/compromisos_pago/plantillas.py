from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from database import get_db
from dependencies import require_permiso
from models.plantilla_compromiso_pago import PlantillaCompromisoPago
from schemas.compromiso_pago import (
    PlantillaCompromisoPagoCreate,
    PlantillaCompromisoPagoUpdate,
    PlantillaCompromisoPagoResponse,
)
router = APIRouter(
    prefix="/compromisos-pago/plantillas",
    tags=["Compromisos de Pago"],
    dependencies=[Depends(require_permiso("compromisos_pago.gestionar"))],
)


def _a_response(p: PlantillaCompromisoPago) -> PlantillaCompromisoPagoResponse:
    return PlantillaCompromisoPagoResponse(
        id_plantilla_compromiso_pago=p.id_plantilla_compromiso_pago,
        id_tipo_programa=p.id_tipo_programa,
        tipo_programa_nombre=p.tipo_programa.nombre,
        id_tipo_descuento=p.id_tipo_descuento,
        tipo_descuento_nombre=p.tipo_descuento.nombre if p.tipo_descuento else None,
        nombre=p.nombre,
        contenido_html=p.contenido_html,
        estado=p.estado,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _cargar(query):
    return query.options(
        joinedload(PlantillaCompromisoPago.tipo_programa),
        joinedload(PlantillaCompromisoPago.tipo_descuento),
    )


@router.get("/", response_model=list[PlantillaCompromisoPagoResponse])
def listar(db: Session = Depends(get_db)):
    plantillas = _cargar(db.query(PlantillaCompromisoPago)).order_by(
        PlantillaCompromisoPago.id_tipo_programa, PlantillaCompromisoPago.nombre
    ).all()
    return [_a_response(p) for p in plantillas]


@router.post("/", response_model=PlantillaCompromisoPagoResponse, status_code=201)
def crear(data: PlantillaCompromisoPagoCreate, db: Session = Depends(get_db)):
    existente = db.query(PlantillaCompromisoPago).filter(
        PlantillaCompromisoPago.id_tipo_programa == data.id_tipo_programa,
        PlantillaCompromisoPago.id_tipo_descuento == data.id_tipo_descuento,
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe una plantilla para esa combinación de tipo de programa y beca")

    nueva = PlantillaCompromisoPago(
        id_tipo_programa=data.id_tipo_programa,
        id_tipo_descuento=data.id_tipo_descuento,
        nombre=data.nombre,
        contenido_html=data.contenido_html,
    )
    db.add(nueva)
    db.commit()
    db.refresh(nueva)
    return _a_response(_cargar(db.query(PlantillaCompromisoPago)).filter(
        PlantillaCompromisoPago.id_plantilla_compromiso_pago == nueva.id_plantilla_compromiso_pago
    ).first())


@router.patch("/{id}", response_model=PlantillaCompromisoPagoResponse)
def editar(id: int, data: PlantillaCompromisoPagoUpdate, db: Session = Depends(get_db)):
    plantilla = db.query(PlantillaCompromisoPago).filter(
        PlantillaCompromisoPago.id_plantilla_compromiso_pago == id
    ).first()
    if not plantilla:
        raise HTTPException(status_code=404, detail="No encontrada")

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(plantilla, key, value)

    db.commit()
    return _a_response(_cargar(db.query(PlantillaCompromisoPago)).filter(
        PlantillaCompromisoPago.id_plantilla_compromiso_pago == id
    ).first())
