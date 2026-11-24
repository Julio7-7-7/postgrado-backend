"""consolidar roles duplicados canonico vs legacy

Instalaciones viejas terminaron con dos filas de `roles` para el mismo rol
real (nombre canonico snake_case + etiqueta legacy, ej. "adm_informatico" y
"Administrativo Informático") — el bug de sincronizacion que dejaba una de
las dos sin permisos ya se corrigio en seed.py, pero las filas duplicadas en
si seguian sin consolidarse. Esta migracion fusiona cada par: conserva la
fila canonica, reasigna `usuario_roles`/`roles_permisos` de la fila legacy a
la canonica (evitando choques de clave primaria compuesta) y borra la fila
legacy. Si una instalacion no tiene el duplicado, no hace nada.

Revision ID: 23e9bd0766ba
Revises: b83bda7fb865
Create Date: 2026-11-24 09:26:30.570618

"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text as sa_text


# revision identifiers, used by Alembic.
revision: str = '23e9bd0766ba'
down_revision: Union[str, Sequence[str], None] = 'b83bda7fb865'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Mismos pares que _ALIASES_ROL en seed.py (solo los que tienen alias legacy).
PARES_CANONICO_LEGACY = {
    "adm_informatico": "Administrativo Informático",
    "adm_academico": "Administrativo Académico",
    "adm_legal": "Administrativo Legal",
    "adm_contable": "Administrativo Contable",
    "adm_director": "Director",
}


def upgrade() -> None:
    bind = op.get_bind()
    for canonico, legacy in PARES_CANONICO_LEGACY.items():
        fila_canonica = bind.execute(
            sa_text("SELECT id_rol FROM roles WHERE nombre = :n"), {"n": canonico}
        ).fetchone()
        fila_legacy = bind.execute(
            sa_text("SELECT id_rol FROM roles WHERE nombre = :n"), {"n": legacy}
        ).fetchone()
        if not fila_canonica or not fila_legacy:
            continue  # no hay duplicado en esta instalacion

        keeper_id = fila_canonica[0]
        loser_id = fila_legacy[0]

        # usuario_roles: mover, salvo que el usuario ya tenga el rol canonico
        # (PK compuesta (id_usuario, id_rol) — un UPDATE directo chocaria).
        bind.execute(
            sa_text(
                "DELETE FROM usuario_roles ur USING usuario_roles ur2 "
                "WHERE ur.id_rol = :loser AND ur2.id_rol = :keeper "
                "AND ur.id_usuario = ur2.id_usuario"
            ),
            {"loser": loser_id, "keeper": keeper_id},
        )
        bind.execute(
            sa_text("UPDATE usuario_roles SET id_rol = :keeper WHERE id_rol = :loser"),
            {"keeper": keeper_id, "loser": loser_id},
        )

        # roles_permisos: mismo criterio, PK compuesta (id_rol, id_permiso).
        bind.execute(
            sa_text(
                "DELETE FROM roles_permisos rp USING roles_permisos rp2 "
                "WHERE rp.id_rol = :loser AND rp2.id_rol = :keeper "
                "AND rp.id_permiso = rp2.id_permiso"
            ),
            {"loser": loser_id, "keeper": keeper_id},
        )
        bind.execute(
            sa_text("UPDATE roles_permisos SET id_rol = :keeper WHERE id_rol = :loser"),
            {"keeper": keeper_id, "loser": loser_id},
        )

        bind.execute(sa_text("DELETE FROM roles WHERE id_rol = :loser"), {"loser": loser_id})


def downgrade() -> None:
    # Fusion de datos — no hay vuelta atras que recupere la fila legacy borrada.
    pass
