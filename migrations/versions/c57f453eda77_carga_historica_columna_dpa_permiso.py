"""carga historica: columna dpa + permiso

1. Añade `detalle_programa_alumno.carga_historica` (Boolean default false): marca
   registros backfilled de una edición histórica (origen / auditoría).
2. Crea el permiso `carga_historica` y se lo asigna a los roles de administración
   (`adm_informatico` y el legacy "Adm Informatico" si existe).

Revision ID: c57f453eda77
Revises: b1fad9a8feba
Create Date: 2026-09-12

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c57f453eda77'
down_revision: Union[str, Sequence[str], None] = 'b1fad9a8feba'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE detalle_programa_alumno "
        "ADD COLUMN carga_historica BOOLEAN NOT NULL DEFAULT false"
    )

    op.execute(
        "INSERT INTO permisos (codigo, created_at) "
        "SELECT 'carga_historica', now() "
        "WHERE NOT EXISTS (SELECT 1 FROM permisos WHERE codigo = 'carga_historica')"
    )

    # Asignar a roles de administración (id_id en rol 'adm_informatico' y 'Adm Informatico')
    op.execute(
        """
        INSERT INTO roles_permisos (id_rol, id_permiso)
        SELECT r.id_rol, p.id_permiso
        FROM roles r, permisos p
        WHERE p.codigo = 'carga_historica'
          AND r.nombre IN ('adm_informatico', 'Adm Informatico')
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM roles_permisos WHERE id_permiso IN "
        "(SELECT id_permiso FROM permisos WHERE codigo = 'carga_historica')"
    )
    op.execute("DELETE FROM permisos WHERE codigo = 'carga_historica'")
    op.execute("ALTER TABLE detalle_programa_alumno DROP COLUMN carga_historica")