"""fecha_revision nullable en control documentacion contratacion

Revision ID: a06f7618621b
Revises: c57f453eda77
Create Date: 2026-09-12 15:51:15.720198

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a06f7618621b'
down_revision: Union[str, Sequence[str], None] = 'c57f453eda77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Quita NOT NULL de fecha_revision: los documentos pendientes se crean sin revisión
    (se setea la fecha al aprobar/rechazar). La columna sigue con DEFAULT CURRENT_DATE
    para amortiguar inserciones que no la provean."""
    op.alter_column(
        "control_documentacion_contratacion",
        "fecha_revision",
        nullable=True,
    )


def downgrade() -> None:
    """Revertir: vuelve a exigir fecha_revision (riesgo si hay filas NULL)."""
    op.execute(
        "UPDATE control_documentacion_contratacion "
        "SET fecha_revision = CURRENT_DATE WHERE fecha_revision IS NULL"
    )
    op.alter_column(
        "control_documentacion_contratacion",
        "fecha_revision",
        nullable=False,
    )
