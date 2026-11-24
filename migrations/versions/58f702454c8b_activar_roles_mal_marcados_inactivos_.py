"""activar roles mal marcados inactivos con usuarios reales

`adm_informatico`, `adm_legal`, `adm_contable` y `adm_pasante` quedaron con
`estado='inactivo'` (dato previo a esta migracion, no causado por la
consolidacion de roles duplicados en 23e9bd0766ba) a pesar de tener usuarios
reales asignados via `usuario_roles` (ej. adm_informatico con 2, adm_legal
con 1, adm_pasante con 1) — un rol inactivo no aparece como opcion
seleccionable en el login (`dependencies.py:_obtener_roles_usuario` filtra
por `estado == 'activo'`), bloqueando a esos usuarios de ese rol.

Revision ID: 58f702454c8b
Revises: 23e9bd0766ba
Create Date: 2026-11-24 15:28:31.185047

"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text as sa_text


# revision identifiers, used by Alembic.
revision: str = '58f702454c8b'
down_revision: Union[str, Sequence[str], None] = '23e9bd0766ba'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLES_A_ACTIVAR = ("adm_informatico", "adm_legal", "adm_contable", "adm_pasante")


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa_text("UPDATE roles SET estado = 'activo' WHERE nombre = ANY(:nombres) AND estado = 'inactivo'"),
        {"nombres": list(ROLES_A_ACTIVAR)},
    )


def downgrade() -> None:
    # No se revierte: no hay forma de distinguir, desde este momento, cuales
    # de estos roles estaban inactivos por bug vs a proposito antes de esta
    # migracion.
    pass
