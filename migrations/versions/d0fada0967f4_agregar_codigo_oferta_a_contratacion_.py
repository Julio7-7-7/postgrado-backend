"""agregar codigo_oferta a contratacion_docente

El código de oferta lo genera el sistema externo (Anzio) y llega varios días
después de iniciada la contratación — nullable a propósito. Es único por sí
solo (no compuesto con docente/módulo: esa combinación puede repetirse
legítimamente en otra gestión), y una vez cargado queda reservado para
siempre, incluso si la contratación se trunca después — por eso el UNIQUE es
completo, no un índice parcial como uq_contratacion_vigente.

Revision ID: d0fada0967f4
Revises: c2ea272b8a08
Create Date: 2026-10-09 04:59:40.880895

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd0fada0967f4'
down_revision: Union[str, Sequence[str], None] = 'c2ea272b8a08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("contratacion_docente", sa.Column("codigo_oferta", sa.String(length=50), nullable=True))
    op.create_unique_constraint("uq_contratacion_codigo_oferta", "contratacion_docente", ["codigo_oferta"])


def downgrade() -> None:
    op.drop_constraint("uq_contratacion_codigo_oferta", "contratacion_docente", type_="unique")
    op.drop_column("contratacion_docente", "codigo_oferta")
