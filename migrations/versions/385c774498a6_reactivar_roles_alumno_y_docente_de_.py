"""reactivar roles alumno y docente de julio toledo

usuario_roles.rol_activo quedó en false (dato histórico, no causado por
ningún cambio de esta sesión) para las filas alumno/docente del usuario
julio.toledo2030@gmail.com, pese a tener solo adm_informatico en true. Como
_obtener_roles_usuario() filtra por rol_activo=true, el login saltaba
directo a ese rol único sin mostrar el selector. El camino normal para
arreglarlo (PUT /usuarios/{id}/roles vía la pantalla "Gestionar Roles") está
bloqueado a propósito para auto-edición (routers/personas/usuarios.py:444-445
"No podés cambiar tus propios roles desde aquí") — sin excepción para el
único admin informático, de ahí la migración en vez del camino de la UI.

Revision ID: 385c774498a6
Revises: 58f702454c8b
Create Date: 2026-11-25 15:21:16.662740

"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text as sa_text


# revision identifiers, used by Alembic.
revision: str = '385c774498a6'
down_revision: Union[str, Sequence[str], None] = '58f702454c8b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMAIL = "julio.toledo2030@gmail.com"
ROLES_A_ACTIVAR = ("alumno", "docente")


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa_text(
            "UPDATE usuario_roles SET rol_activo = true "
            "FROM usuarios u, roles r "
            "WHERE usuario_roles.id_usuario = u.id_usuario "
            "AND usuario_roles.id_rol = r.id_rol "
            "AND u.email = :email "
            "AND r.nombre = ANY(:roles) "
            "AND usuario_roles.rol_activo = false"
        ),
        {"email": EMAIL, "roles": list(ROLES_A_ACTIVAR)},
    )


def downgrade() -> None:
    # No se revierte: no hay forma de distinguir, desde este momento, si
    # estas filas estaban en false por bug o a propósito antes de esta
    # migracion.
    pass
