"""agregar orden a tipo_programa_requisito

La ruta documental de contratación no tenía forma de elegir el orden de los
requisitos: la tabla de asociación no guardaba ninguno y la UI listaba los
requisitos en el orden que devolviera Postgres (en la práctica, por
id_requisito ascendente) sin importar en qué orden se agregaran. Como
_inicializar_docs_para_contratacion() crea el checklist de documentos de cada
contratación recorriendo esa misma lista, el orden de revisión secuencial en
/contrataciones/:id tampoco era configurable. Se agrega `orden` y se
backfillea con el orden actual (por id_requisito) para no romper las filas
existentes.

Revision ID: 9a931f79c875
Revises: d0fada0967f4
Create Date: 2026-10-10 06:29:52.231241

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9a931f79c875'
down_revision: Union[str, Sequence[str], None] = 'd0fada0967f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("tipo_programa_requisito", sa.Column("orden", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE tipo_programa_requisito t
        SET orden = sub.rn
        FROM (
            SELECT id_tipo_programa, id_requisito,
                   row_number() OVER (PARTITION BY id_tipo_programa ORDER BY id_requisito) AS rn
            FROM tipo_programa_requisito
        ) sub
        WHERE t.id_tipo_programa = sub.id_tipo_programa
          AND t.id_requisito = sub.id_requisito
    """)
    op.alter_column("tipo_programa_requisito", "orden", nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("tipo_programa_requisito", "orden")
