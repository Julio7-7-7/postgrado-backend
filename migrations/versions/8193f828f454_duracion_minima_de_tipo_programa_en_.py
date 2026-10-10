"""duracion minima de tipo programa en dias en vez de meses

duracion_minima_meses no podía expresar un mínimo menor a 1 mes (ej. un
curso corto de 2 semanas) y la validación dependía de un diff de meses
calendario con casos borde (día 31 vs 28). Se reemplaza por
duracion_minima_dias — unidad atómica de la que semanas/meses se derivan
sin pérdida, y la validación pasa a ser una resta de fechas directa. Los
valores sembrados se convierten a razón de 30 días/mes (backfill
aproximado, ajustable a mano después si algún tipo de programa necesita
un valor más preciso).

Revision ID: 8193f828f454
Revises: 9a931f79c875
Create Date: 2026-10-10 09:22:33.319290

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8193f828f454'
down_revision: Union[str, Sequence[str], None] = '9a931f79c875'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("tipos_programa", sa.Column("duracion_minima_dias", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE tipos_programa
        SET duracion_minima_dias = duracion_minima_meses * 30
        WHERE duracion_minima_meses IS NOT NULL
    """)
    op.drop_column("tipos_programa", "duracion_minima_meses")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column("tipos_programa", sa.Column("duracion_minima_meses", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE tipos_programa
        SET duracion_minima_meses = duracion_minima_dias / 30
        WHERE duracion_minima_dias IS NOT NULL
    """)
    op.drop_column("tipos_programa", "duracion_minima_dias")
