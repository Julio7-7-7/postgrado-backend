"""quitar ver personas del admin informatico

Revision ID: f3a9c21b7d88
Revises: 6ca408b4f064
Create Date: 2026-09-17 17:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3a9c21b7d88'
down_revision: Union[str, Sequence[str], None] = '6ca408b4f064'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PERMISOS_PERSONA_VER = [
    "alumnos.ver",
    "docentes.ver",
    "administrativos.ver",
]

ROLES_ADMIN = ["adm_informatico", "Adm Informatico"]


def upgrade() -> None:
    """Continúa la corrección del tribunal (ver 6ca408b4f064): el admin informático
    tampoco debe poder VER alumnos/docentes/administrativos (solo asignar credenciales
    vía `usuarios.gestionar` sobre el índice de personas en `GET /personas`).
    """
    conn = op.get_bind()
    for nombre_rol in ROLES_ADMIN:
        result = conn.execute(
            sa.text("SELECT id_rol FROM roles WHERE nombre = :n"),
            {"n": nombre_rol},
        )
        row = result.fetchone()
        if row is None:
            continue
        id_rol = row[0]
        for codigo in PERMISOS_PERSONA_VER:
            conn.execute(
                sa.text(
                    "DELETE FROM roles_permisos "
                    "WHERE id_rol = :id_rol AND id_permiso IN "
                    "(SELECT id_permiso FROM permisos WHERE codigo = :codigo)"
                ),
                {"id_rol": id_rol, "codigo": codigo},
            )


def downgrade() -> None:
    """No reasigna permisos (el seed es la fuente de verdad de roles/permisos)."""
    pass
