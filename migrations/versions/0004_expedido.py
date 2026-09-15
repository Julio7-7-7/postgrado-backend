"""unificar terminologia: renombrar columnas `extension` a `expedido`

Revision ID: 0004_expedido
Revises: 0003_lista_inscritos
Create Date: 2026-09-14

Unificación pedida por el usuario: el lugar de expedición del documento de
identidad pasa a llamarse `expedido` en todo el código y base de datos.
Aquí solo se renombran las columnas físicas creadas como `extension`.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0004_expedido"
down_revision: Union[str, Sequence[str], None] = "0003_lista_inscritos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("alumnos", "extension", new_column_name="expedido")
    op.alter_column("administrativos", "extension", new_column_name="expedido")
    op.alter_column("docentes", "extension", new_column_name="expedido")


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("docentes", "expedido", new_column_name="extension")
    op.alter_column("administrativos", "expedido", new_column_name="extension")
    op.alter_column("alumnos", "expedido", new_column_name="extension")