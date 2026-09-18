"""tabla persona (normaliza alumnos/docentes/administrativos)

Revision ID: b2c4d6e8f0a1
Revises: a1b2c3d4e5f7
Create Date: 2026-09-18 11:00:00.000000

Introduce `personas` como tabla base de la que `alumnos`/`docentes`/
`administrativos` pasan a depender (joined-table inheritance): cada una
mantiene su propio PK (`id_alumno`/`id_docente`/`id_administrativo`, así que
ningún FK externo se rompe — confirmado que solo 4 tablas referencian esas
PKs y ninguna deja de existir) y gana `id_persona`. Los campos personales
(ci, pasaporte, correo, nombre, apellido, celular, dirección, fecha de
nacimiento, género, expedido) y `id_usuario` se mudan a `personas`.

Requiere que la migración `a1b2c3d4e5f7` (limpieza de datos) ya haya
corrido — sin eso, el backfill de acá puede toparse con los mismos
conflictos de correo/CI que esa migración resuelve.

El backfill empareja por `ci` (o `pasaporte` si no hay CI) para que una
misma persona con más de un rol termine en una sola fila de `personas`.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2c4d6e8f0a1'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Columnas de datos personales que existen en cada tabla origen. `None` en el
# valor significa que esa tabla no tiene esa columna (queda NULL en Persona).
COLUMNAS_POR_TABLA = {
    "alumnos": {
        "idcol": "id_alumno",
        "pasaporte": "pasaporte", "direccion": "direccion",
        "fecha_nacimiento": "fecha_nacimiento", "genero": "genero", "expedido": "expedido",
    },
    "docentes": {
        "idcol": "id_docente",
        "pasaporte": None, "direccion": None,
        "fecha_nacimiento": None, "genero": "genero", "expedido": "expedido",
    },
    "administrativos": {
        "idcol": "id_administrativo",
        "pasaporte": None, "direccion": None,
        "fecha_nacimiento": None, "genero": None, "expedido": "expedido",
    },
}

# Nombre real de la unique constraint de `ci` en cada tabla (confirmado contra
# el esquema real: no siguen un patrón uniforme de nombres).
UQ_CI = {
    "alumnos": "alumno_ci_key",
    "docentes": "docente_ci_key",
    "administrativos": "administrativos_ci_key",
}


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Crear tabla personas.
    op.create_table(
        "personas",
        sa.Column("id_persona", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("ci", sa.String(length=20), nullable=True),
        sa.Column("pasaporte", sa.String(length=30), nullable=True),
        sa.Column("correo", sa.String(length=100), nullable=False),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("apellido", sa.String(length=100), nullable=False),
        sa.Column("celular", sa.String(length=20), nullable=True),
        sa.Column("direccion", sa.String(length=300), nullable=True),
        sa.Column("fecha_nacimiento", sa.Date(), nullable=True),
        sa.Column("genero", sa.String(length=20), nullable=True),
        sa.Column("expedido", sa.String(length=5), nullable=True),
        sa.Column("id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("ci", name="uq_personas_ci"),
        sa.UniqueConstraint("pasaporte", name="uq_personas_pasaporte"),
        sa.UniqueConstraint("correo", name="uq_personas_correo"),
        sa.UniqueConstraint("id_usuario", name="uq_personas_id_usuario"),
    )

    # 2. Agregar id_persona (nullable por ahora) a las 3 tablas.
    for tabla in COLUMNAS_POR_TABLA:
        op.add_column(tabla, sa.Column("id_persona", sa.Integer(), nullable=True))

    # 3. Backfill: emparejar por CI (o pasaporte si no hay CI) a través de las
    # 3 tablas, para que una persona con varios roles quede en una sola fila.
    personas_tbl = sa.table(
        "personas",
        sa.column("id_persona", sa.Integer),
        sa.column("ci", sa.String), sa.column("pasaporte", sa.String), sa.column("correo", sa.String),
        sa.column("nombre", sa.String), sa.column("apellido", sa.String), sa.column("celular", sa.String),
        sa.column("direccion", sa.String), sa.column("fecha_nacimiento", sa.Date),
        sa.column("genero", sa.String), sa.column("expedido", sa.String), sa.column("id_usuario", sa.Integer),
    )

    por_ci: dict[str, int] = {}
    por_pasaporte: dict[str, int] = {}

    for tabla, meta in COLUMNAS_POR_TABLA.items():
        idcol = meta["idcol"]
        filas = conn.execute(sa.text(
            f"SELECT {idcol} AS id, ci, correo, nombre, apellido, celular, "
            f"{meta['pasaporte'] or 'NULL'} AS pasaporte, {meta['direccion'] or 'NULL'} AS direccion, "
            f"{meta['fecha_nacimiento'] or 'NULL'} AS fecha_nacimiento, {meta['genero'] or 'NULL'} AS genero, "
            f"{meta['expedido'] or 'NULL'} AS expedido, id_usuario FROM {tabla}"
        )).fetchall()

        for fila in filas:
            f = fila._mapping
            clave_ci = (f["ci"] or "").strip() or None
            clave_pasaporte = (f["pasaporte"] or "").strip() or None

            id_persona = None
            if clave_ci and clave_ci in por_ci:
                id_persona = por_ci[clave_ci]
            elif clave_pasaporte and clave_pasaporte in por_pasaporte:
                id_persona = por_pasaporte[clave_pasaporte]

            if id_persona is None:
                result = conn.execute(
                    personas_tbl.insert().values(
                        ci=clave_ci, pasaporte=clave_pasaporte, correo=f["correo"],
                        nombre=f["nombre"], apellido=f["apellido"], celular=f["celular"],
                        direccion=f["direccion"], fecha_nacimiento=f["fecha_nacimiento"],
                        genero=f["genero"], expedido=f["expedido"], id_usuario=f["id_usuario"],
                    ).returning(personas_tbl.c.id_persona)
                )
                id_persona = result.scalar_one()
                if clave_ci:
                    por_ci[clave_ci] = id_persona
                if clave_pasaporte:
                    por_pasaporte[clave_pasaporte] = id_persona

            conn.execute(sa.text(f"UPDATE {tabla} SET id_persona = :pid WHERE {idcol} = :rid"),
                         {"pid": id_persona, "rid": f["id"]})

    # 4. id_persona pasa a NOT NULL + FK, y se quitan las columnas movidas.
    for tabla, meta in COLUMNAS_POR_TABLA.items():
        op.alter_column(tabla, "id_persona", nullable=False)
        op.create_unique_constraint(f"uq_{tabla}_id_persona", tabla, ["id_persona"])
        op.create_foreign_key(f"fk_{tabla}_persona", tabla, "personas", ["id_persona"], ["id_persona"])

        op.drop_constraint(UQ_CI[tabla], tabla, type_="unique")
        if tabla == "alumnos":
            op.drop_constraint("uq_alumnos_pasaporte", tabla, type_="unique")
            op.drop_constraint("uq_alumnos_correo", tabla, type_="unique")

        for col in ["ci", "correo", "nombre", "apellido", "celular", "id_usuario"]:
            op.drop_column(tabla, col)
        for campo in ["pasaporte", "direccion", "fecha_nacimiento", "genero", "expedido"]:
            if meta.get(campo):
                op.drop_column(tabla, campo)


def downgrade() -> None:
    """No se implementa el downgrade completo (recuperar las columnas movidas
    requeriría el camino inverso del backfill, no solo DDL); el seed y esta
    migración son la fuente de verdad hacia adelante, igual que el resto de
    migraciones de esquema de este proyecto que tocan datos existentes."""
    pass
