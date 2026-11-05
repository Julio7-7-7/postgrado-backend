"""lista_modulo_generada auditoria

Revision ID: c8b1ce9fe04e
Revises: 15887af3022a
Create Date: 2026-11-05 12:00:37.557233

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8b1ce9fe04e'
down_revision: Union[str, Sequence[str], None] = '15887af3022a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        CREATE TABLE lista_modulo_generada (
            id_lista_modulo SERIAL PRIMARY KEY,
            id_detalle_programa_modulo INTEGER NOT NULL
                REFERENCES detalle_programa_modulo(id_detalle_programa_modulo),
            id_usuario INTEGER REFERENCES usuarios(id_usuario),
            incluyo_no_pagados BOOLEAN NOT NULL DEFAULT false,
            alumnos JSONB NOT NULL,
            cantidad_alumnos INTEGER NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE INDEX ix_lista_modulo_generada_dpm
        ON lista_modulo_generada (id_detalle_programa_modulo)
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TABLE lista_modulo_generada")
