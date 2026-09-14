"""permisos administrativos: crear si faltan y asignar a roles adm_informatico

Revision ID: d3f7a1b2c4e5
Revises: a06f7618621b
Create Date: 2026-09-14
"""
from alembic import op
import sqlalchemy as sa

revision = "d3f7a1b2c4e5"
down_revision = "a06f7618621b"
branch_labels = None
depends_on = None


PERMISOS = [
    ("administrativos.ver", "Ver listado de administrativos"),
    ("administrativos.crear", "Crear administrativos"),
    ("administrativos.editar", "Editar administrativos"),
]

ROLES_ADMIN = ["adm_informatico", "Adm Informatico"]


def upgrade() -> None:
    conn = op.get_bind()

    # 1) Insertar permisos si no existen (idempotente)
    for codigo, descripcion in PERMISOS:
        conn.execute(
            sa.text(
                "INSERT INTO permisos (codigo, descripcion) "
                "VALUES (:codigo, :descripcion) "
                "ON CONFLICT (codigo) DO NOTHING"
            ),
            {"codigo": codigo, "descripcion": descripcion},
        )

    # 2) Asignar permisos a ambos roles de administrador
    for nombre_rol in ROLES_ADMIN:
        result = conn.execute(
            sa.text("SELECT id_rol FROM roles WHERE nombre = :n"),
            {"n": nombre_rol},
        )
        row = result.fetchone()
        if row is None:
            continue
        id_rol = row[0]

        for codigo, _ in PERMISOS:
            result_perm = conn.execute(
                sa.text("SELECT id_permiso FROM permisos WHERE codigo = :c"),
                {"c": codigo},
            )
            p_row = result_perm.fetchone()
            if p_row is None:
                continue
            id_permiso = p_row[0]
            conn.execute(
                sa.text(
                    "INSERT INTO roles_permisos (id_rol, id_permiso) "
                    "VALUES (:id_rol, :id_permiso) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"id_rol": id_rol, "id_permiso": id_permiso},
            )


def downgrade() -> None:
    conn = op.get_bind()
    for codigo, _ in PERMISOS:
        result = conn.execute(
            sa.text("SELECT id_permiso FROM permisos WHERE codigo = :c"),
            {"c": codigo},
        )
        p_row = result.fetchone()
        if p_row is None:
            continue
        conn.execute(
            sa.text("DELETE FROM roles_permisos WHERE id_permiso = :id"),
            {"id": p_row[0]},
        )
        conn.execute(
            sa.text("DELETE FROM permisos WHERE id_permiso = :id"),
            {"id": p_row[0]},
        )