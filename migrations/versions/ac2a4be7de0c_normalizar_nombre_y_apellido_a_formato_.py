"""normalizar nombre y apellido a formato propio

Revision ID: ac2a4be7de0c
Revises: 0f4e05c92136
Create Date: 2026-10-19 02:21:46.507777

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ac2a4be7de0c'
down_revision: Union[str, Sequence[str], None] = '0f4e05c92136'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Normaliza nombre/apellido a formato propio (Nombre Propio) para las
    filas cargadas en MAYÚSCULA por la migración histórica de Excel. Solo
    toca filas donde AMBOS campos están en mayúscula (así quedan intactos
    los nombres ya cargados en formato correcto vía formulario)."""
    op.execute("""
        UPDATE personas
        SET nombre = initcap(nombre), apellido = initcap(apellido)
        WHERE nombre = UPPER(nombre) AND apellido = UPPER(apellido)
          AND (nombre ~ '[A-Za-zÁÉÍÓÚÑ]' OR apellido ~ '[A-Za-zÁÉÍÓÚÑ]')
    """)


def downgrade() -> None:
    """No reversible: tras el upgrade no se puede distinguir una fila que ya
    estaba en formato propio de una que fue normalizada acá (initcap(x) de
    un nombre bien escrito da el mismo resultado). Revertir a mayúscula
    afectaría también los nombres que siempre estuvieron correctos."""
    pass
