"""estado en roles

Revision ID: a095ec721969
Revises: 1ba374c5d23f
Create Date: 2026-09-21 11:00:12.769648

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a095ec721969'
down_revision: Union[str, Sequence[str], None] = '1ba374c5d23f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "roles",
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="activo"),
    )


def downgrade() -> None:
    op.drop_column("roles", "estado")
