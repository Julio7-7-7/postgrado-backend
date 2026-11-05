"""retiro administrativo: tabla respaldo_retiro

Revision ID: e3a4dcd26f4e
Revises: 558681619afa
Create Date: 2026-10-30 15:38:48.023052

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3a4dcd26f4e'
down_revision: Union[str, Sequence[str], None] = '558681619afa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        CREATE TABLE respaldo_retiro (
            id_respaldo SERIAL PRIMARY KEY,
            id_historial INTEGER NOT NULL UNIQUE REFERENCES historial_inscripcion(id_historial),
            ruta_archivo VARCHAR(255) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TABLE respaldo_retiro")
