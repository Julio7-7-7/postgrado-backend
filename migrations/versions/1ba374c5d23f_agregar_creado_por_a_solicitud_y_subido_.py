"""agregar creado_por a solicitud y subido_por a documento_solicitud

Revision ID: 1ba374c5d23f
Revises: 76ca8de44686
Create Date: 2026-09-19 17:53:52.180498

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1ba374c5d23f'
down_revision: Union[str, Sequence[str], None] = '76ca8de44686'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "solicitud",
        sa.Column("creado_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
    )
    op.add_column(
        "documento_solicitud",
        sa.Column("subido_por_id_usuario", sa.Integer(), sa.ForeignKey("usuarios.id_usuario"), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("documento_solicitud", "subido_por_id_usuario")
    op.drop_column("solicitud", "creado_por_id_usuario")
