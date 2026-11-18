"""normalizar codigo de tipo_solicitud y CHECK canonico

Revision ID: 0d90d3314ab9
Revises: 50d459e13dc9
Create Date: 2026-11-18 12:12:03.862125

"""
import unicodedata
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0d90d3314ab9'
down_revision: Union[str, Sequence[str], None] = '50d459e13dc9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CODIGOS_CANONICOS = ("incorporacion", "migracion", "reincorporacion", "inscripcion")


def _normalizar(valor: str) -> str:
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", valor) if not unicodedata.combining(c)
    )
    return sin_acentos.strip().lower()


def upgrade() -> None:
    """Upgrade schema."""
    # El codigo de tipo_solicitud se compara en el codigo con strings literales
    # ("migracion", "incorporacion", ...) pero nunca hubo seed que garantice ese
    # valor exacto entre entornos — cada base se armo con un INSERT manual (la
    # tabla no esta en seed.py ni trae datos en el dump base). Produccion termino
    # con una variante en mayuscula/con tilde, rompiendo la solicitud de
    # migracion con "Tipo de solicitud 'migracion' no encontrado en el sistema".
    conn = op.get_bind()
    filas = conn.execute(sa.text("SELECT id_tipo_solicitud, codigo FROM tipo_solicitud")).fetchall()
    for id_tipo, codigo in filas:
        normalizado = _normalizar(codigo)
        if normalizado != codigo:
            conn.execute(
                sa.text("UPDATE tipo_solicitud SET codigo = :nuevo WHERE id_tipo_solicitud = :id"),
                {"nuevo": normalizado, "id": id_tipo},
            )

    op.create_check_constraint(
        "ck_tipo_solicitud_codigo_canonico",
        "tipo_solicitud",
        f"codigo IN {CODIGOS_CANONICOS}",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("ck_tipo_solicitud_codigo_canonico", "tipo_solicitud", type_="check")
