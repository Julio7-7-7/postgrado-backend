"""codigos_planes_carreras_y_programas

Revision ID: a29711394cea
Revises: 0004_expedido
Create Date: 2026-09-15 05:34:25.604522

Refactor pedido por el usuario (2026-09-15):
- Carreras pasan a identificarse por COMBINACIÓN código + plan (código 187 =
  Ing. Informática; planes 3 y 7 → "187-3" / "187-7"; Ing. en Sistemas hermana
  comparte código con plan distinto "187-4"). Se permite repetir NOMBRE; la
  unicidad pasa a (codigo, plan) case-insensitive. El unique viejo de
  lower(nombre) se elimina.
- Programas reciben su propio CÓDIGO (único global). Las versiones reciben un
  código libre; el compuesto programa-versión es "codigo-codigo_version"
  (ej. "1234-5"). Las ediciones solo arrastran el compuesto de sus padres.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a29711394cea'
down_revision: Union[str, Sequence[str], None] = '0004_expedido'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # ── Carreras: codigo + plan, el nombre deja de ser único ──
    op.add_column("carreras", sa.Column("codigo", sa.String(20), nullable=True))
    op.add_column("carreras", sa.Column("plan", sa.String(20), nullable=True))
    op.drop_index("uq_carreras_nombre", table_name="carreras")
    op.create_index(
        "uq_carreras_codigo_plan",
        "carreras",
        [sa.text("lower(codigo)"), sa.text("lower(plan)")],
        unique=True,
    )

    # ── Programas: codigo único global, el nombre deja de ser único ──
    op.add_column("programas", sa.Column("codigo", sa.String(20), nullable=True))
    op.drop_constraint("uq_programas_nombre_programa", "programas", type_="unique")
    op.create_index("uq_programas_codigo", "programas", ["codigo"], unique=True)

    # ── Versiones: codigo_version libre, único por programa ──
    op.add_column(
        "programas_version",
        sa.Column("codigo_version", sa.String(20), nullable=True),
    )
    op.create_index(
        "uq_programa_version_codigo",
        "programas_version",
        ["id_programa", "codigo_version"],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_programa_version_codigo", table_name="programas_version")
    op.drop_column("programas_version", "codigo_version")

    op.drop_index("uq_programas_codigo", table_name="programas")
    op.create_unique_constraint(
        "uq_programas_nombre_programa", "programas", ["nombre_programa"]
    )
    op.drop_column("programas", "codigo")

    op.drop_index("uq_carreras_codigo_plan", table_name="carreras")
    op.create_index("uq_carreras_nombre", "carreras", [sa.text("lower(nombre)")], unique=True)
    op.drop_column("carreras", "plan")
    op.drop_column("carreras", "codigo")