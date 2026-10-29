"""nota_historial: auditoria de notas

Revision ID: 6cf21267892b
Revises: 8adc794d0b83
Create Date: 2026-10-27 19:20:53.262570

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6cf21267892b'
down_revision: Union[str, Sequence[str], None] = '8adc794d0b83'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        CREATE TABLE nota_historial (
            id_historial SERIAL PRIMARY KEY,
            id_nota INTEGER NOT NULL REFERENCES notas(id_nota),
            nota_anterior NUMERIC(5,2),
            nota_nueva NUMERIC(5,2) NOT NULL,
            id_usuario INTEGER REFERENCES usuarios(id_usuario),
            created_at TIMESTAMP NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_nota_historial_id_nota ON nota_historial (id_nota)")
    op.execute("""
        INSERT INTO nota_historial (id_nota, nota_anterior, nota_nueva, id_usuario, created_at)
        SELECT id_nota, NULL, nota, NULL, created_at
        FROM notas
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TABLE nota_historial")
