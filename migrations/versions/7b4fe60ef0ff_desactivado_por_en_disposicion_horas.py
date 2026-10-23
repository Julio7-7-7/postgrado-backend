"""desactivado_por en disposicion_horas

Revision ID: 7b4fe60ef0ff
Revises: 46e4c317ec6f
Create Date: 2026-10-23 12:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7b4fe60ef0ff'
down_revision: Union[str, Sequence[str], None] = '46e4c317ec6f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "disposicion_horas",
        sa.Column("desactivado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("disposicion_horas", "desactivado_por_id_usuario")
