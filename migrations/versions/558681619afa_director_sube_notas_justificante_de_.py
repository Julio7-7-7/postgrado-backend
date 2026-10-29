"""director sube notas: justificante de recuperatorio

Revision ID: 558681619afa
Revises: 6cf21267892b
Create Date: 2026-10-28 14:32:52.336849

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '558681619afa'
down_revision: Union[str, Sequence[str], None] = '6cf21267892b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        CREATE TABLE justificante_recuperatorio (
            id_justificante SERIAL PRIMARY KEY,
            id_detalle_programa_modulo INTEGER NOT NULL REFERENCES detalle_programa_modulo(id_detalle_programa_modulo),
            motivo TEXT NOT NULL,
            ruta_archivo VARCHAR(255) NOT NULL,
            id_usuario INTEGER REFERENCES usuarios(id_usuario),
            created_at TIMESTAMP NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        ALTER TABLE nota_historial
        ADD COLUMN id_justificante INTEGER REFERENCES justificante_recuperatorio(id_justificante)
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE nota_historial DROP COLUMN id_justificante")
    op.execute("DROP TABLE justificante_recuperatorio")
