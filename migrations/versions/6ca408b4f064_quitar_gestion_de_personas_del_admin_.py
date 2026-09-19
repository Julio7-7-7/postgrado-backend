"""quitar gestion de personas del admin informatico

Revision ID: 6ca408b4f064
Revises: a29711394cea
Create Date: 2026-09-17 08:30:52.823082

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6ca408b4f064'
down_revision: Union[str, Sequence[str], None] = 'a29711394cea'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PERMISOS_PERSONA = [
    "alumnos.crear",
    "alumnos.editar",
    "docentes.crear",
    "docentes.editar",
    "administrativos.crear",
    "administrativos.editar",
]

ROLES_ADMIN = ["adm_informatico", "Adm Informatico"]


def upgrade() -> None:
    """Corrección del tribunal: el admin informático no gestiona personas.

    Retira del rol (y su variante legacy) la creación/edición de alumnos,
    docentes y administrativos. El seed luego asigna esos permisos a
    adm_academico y adm_legal (solo agrega, nunca borra).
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
        for codigo in PERMISOS_PERSONA:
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
