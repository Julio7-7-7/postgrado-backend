"""desactivado_por en escala_calificacion

Revision ID: a7ad0fb3acc6
Revises: 7b4fe60ef0ff
Create Date: 2026-10-23 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7ad0fb3acc6'
down_revision: Union[str, Sequence[str], None] = '7b4fe60ef0ff'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "escala_calificacion",
        sa.Column("desactivado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("escala_calificacion", "desactivado_por_id_usuario")
