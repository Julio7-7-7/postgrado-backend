from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db
from models.permiso import Permiso
from schemas.admin import PermisoResponse
from dependencies import get_current_user, require_permiso
from schemas.auth import UserResponse
from permiso_dependencias import PERMISO_DEPENDENCIAS

router = APIRouter(prefix="/permisos", tags=["Permisos"], dependencies=[Depends(get_current_user)])


@router.get("/", response_model=list[PermisoResponse])
def listar_permisos(
    db: Session = Depends(get_db),
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    return db.query(Permiso).order_by(Permiso.codigo).all()


@router.get("/dependencias", response_model=dict[str, list[str]])
def obtener_dependencias(
    _: UserResponse = Depends(require_permiso("roles.gestionar")),
):
    """Mapa permiso -> permisos que necesita para funcionar (ver
    permiso_dependencias.py). El formulario de Rol lo usa para avisar, nunca
    para auto-marcar casillas — esa decisión es siempre manual."""
    return PERMISO_DEPENDENCIAS
