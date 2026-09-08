from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path

from dependencies import get_current_user_query
from schemas.auth import UserResponse

MEDIA_ROOT = Path(__file__).resolve().parent.parent / "media"

router = APIRouter(prefix="/media", tags=["Media"])


@router.get("/{path:path}")
def servir_archivo(
    path: str,
    _user: UserResponse = Depends(get_current_user_query),
):
    """Sirve un archivo de /media autenticado (token por header o ?token=).

    Evita path traversal: rechaza cualquier ruta que quede fuera de MEDIA_ROOT.
    """
    try:
        full_path = (MEDIA_ROOT / path).resolve()
        if not str(full_path).startswith(str(MEDIA_ROOT.resolve())):
            raise HTTPException(status_code=403, detail="Ruta no permitida")
    except Exception:
        raise HTTPException(status_code=403, detail="Ruta no permitida")

    if not full_path.is_file():
        raise HTTPException(status_code=404, detail="Archivo no encontrado")

    return FileResponse(str(full_path))