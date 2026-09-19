"""normalizar expedido personas, grado docentes, estado legacy contratacion

Revision ID: 76ca8de44686
Revises: cb36c21e66f3
Create Date: 2026-09-19 13:19:23.198902

Corrige datos sucios que rompen la (de)serialización de los endpoints
`/contratacion-docente/` (y potencialmente cualquier listado de personas):

1. `personas.expedido` tenía códigos de placa vehicular (SCZ, ORU, CBA, CHS,
   BEN, TJA, LPZ) en vez de los códigos canónicos de `ExpedidoEnum`
   (SC, OR, CB, CH, BN, TRJ, LP) — probablemente entraron así por el script
   de carga masiva `carga_2026.sql`. Se normalizan en las 199 filas afectadas
   (alumnos y docentes).
2. `docentes.grado` tenía 2 filas con `'MsC.'` (casing distinto a `'MSc.'`
   del `GradoEnum`).
3. `contratacion_docente.estado` tenía 3 filas con valores del viejo sistema
   de etapas (`verificacion`, `convocatoria`) ya eliminado — se migran a
   `pendiente` (mismo estado "en curso, sin formalizar" del modelo plano).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '76ca8de44686'
down_revision: Union[str, Sequence[str], None] = 'cb36c21e66f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_EXPEDIDO_MAP = {
    "SCZ": "SC",
    "ORU": "OR",
    "CBA": "CB",
    "CHS": "CH",
    "BEN": "BN",
    "TJA": "TRJ",
    "LPZ": "LP",
}


def upgrade() -> None:
    """Upgrade schema."""
    for codigo_viejo, codigo_nuevo in _EXPEDIDO_MAP.items():
        op.execute(
            f"UPDATE personas SET expedido = '{codigo_nuevo}' WHERE expedido = '{codigo_viejo}'"
        )

    op.execute("UPDATE docentes SET grado = 'MSc.' WHERE grado = 'MsC.'")

    op.execute(
        "UPDATE contratacion_docente SET estado = 'pendiente' "
        "WHERE estado IN ('verificacion', 'convocatoria', 'seleccion', 'resolucion', 'legal')"
    )


def downgrade() -> None:
    """Downgrade schema. No revierte los datos (no hay forma de distinguir
    qué filas tenían cada código viejo tras la normalización)."""
    pass
