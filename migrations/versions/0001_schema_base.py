"""Esquema completo consolidado (unifica la cadena alembic previa)

Revision ID: 0001_schema_base
Revises:
Create Date: 2026-09-08

El historial alembic anterior (60+ archivos) era una cadena legacy rota
(revision a1b2c3d4e5f6 presente más de una vez + cabezas divergentes) y
además producía un esquema desactualizado. El esquema real y mantenido vive
en `migrations/000_schema_base.sql` (dump consolidado). Este baseline lo
aplica de una sola pieza: `alembic upgrade head` en un servidor nuevo genera
el esquema completo actual.
"""
import os
import re

from alembic import op

revision = "0001_schema_base"
down_revision = None
branch_labels = None
depends_on = None

_SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "..", "000_schema_base.sql")


def _cargar_sql() -> str:
    with open(_SCHEMA_FILE, encoding="utf-8") as f:
        sql = f.read()
    # Alembic gestiona alembic_version por su cuenta:
    # no debe crearse dentro de la migración.
    sql = re.sub(
        r"CREATE TABLE public\.alembic_version.*?;\n?",
        "",
        sql,
        flags=re.S,
    )
    sql = re.sub(
        r"ALTER TABLE ONLY public\.alembic_version.*?;\n?",
        "",
        sql,
        flags=re.S,
    )
    # Quitar meta-comandos de psql del dump (ej. la línea `\unrestrict`
    # que emite pg_dump moderno) — no son SQL válido.
    sql = "\n".join(l for l in sql.splitlines() if not l.lstrip().startswith("\\"))
    # pg_dump 18 resetea search_path a '' (set_config). Como la migración
    # corre en la misma transacción que el registro de alembic_version,
    # eso deja sin schema a las sentencias de Alembic (CREATE/INSERT de
    # alembic_version, sin calificar). Se elimina para conservar search_path
    # por defecto (public), como el dump legacy original.
    sql = "\n".join(
        l for l in sql.splitlines()
        if "set_config('search_path'" not in l and "SET search_path" not in l
    )
    # `transaction_timeout` es un GUC de PostgreSQL 17+; en PG16 la sentencia
    # `SET transaction_timeout = 0;` (emitida por pg_dump 18) falla con
    # "unrecognized configuration parameter". Se elimina del dump.
    sql = "\n".join(
        l for l in sql.splitlines()
        if "transaction_timeout" not in l
    )
    if not sql.rstrip().endswith(";"):
        sql += ";"
    return sql


def upgrade() -> None:
    op.execute(_cargar_sql())


def downgrade() -> None:
    # No se revierte: la cadena legacy no era reproducible (corrupta).
    pass