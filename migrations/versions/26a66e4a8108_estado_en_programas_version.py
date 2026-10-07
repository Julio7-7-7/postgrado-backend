"""estado en programas_version

Revision ID: 26a66e4a8108
Revises: e36ed6316a60
Create Date: 2026-10-07 14:55:37.083319

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '26a66e4a8108'
down_revision: Union[str, Sequence[str], None] = 'e36ed6316a60'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "programas_version",
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="activo"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("programas_version", "estado")
