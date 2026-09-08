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
    if not sql.rstrip().endswith(";"):
        sql += ";"
    return sql


def upgrade() -> None:
    op.execute(_cargar_sql())


def downgrade() -> None:
    # No se revierte: la cadena legacy no era reproducible (corrupta).
    pass