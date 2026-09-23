"""quitar sigla de carreras

Revision ID: e36ed6316a60
Revises: a095ec721969
Create Date: 2026-09-23 14:10:55.826145

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e36ed6316a60'
down_revision: Union[str, Sequence[str], None] = 'a095ec721969'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column('carreras', 'sigla')


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column('carreras', sa.Column('sigla', sa.String(length=30), nullable=True))
