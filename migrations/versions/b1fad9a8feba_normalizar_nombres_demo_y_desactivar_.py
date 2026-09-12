"""normalizar nombres demo y desactivar usuarios/demo

Cambia/aluminates de prueba julio/toledo/vaca:
1. Colapsa espacios duplicados en nombre/apellido de alumnos, docentes y administrativos.
2. Corrige las filas donde el nombre fue partido mal (alumnos 2, administrativos 17): 'Julio|César  Toledo Vaca' → nombre='Julio César', apellido='Toledo Vaca'.
3. Desactiva las cuentas demo (usuarios 6, 7, 23) y sus perfiles docentes (3, 16) y administrativos (16, 17).
4. NO toca usuario 1 (la cuenta real del admin) ni sus perfiles docente 4 / administrativo 1.
5. NO borra físicamente ninguna fila; alumnos no tiene columna de estado.

Revision ID: b1fad9a8feba
Revises: 6c666ac881bd
Create Date: 2026-09-12

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b1fad9a8feba'
down_revision: Union[str, Sequence[str], None] = '6c666ac881bd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Colapsar espacios dobles en nombre/apellido (seguro para todas las filas)
    for tabla in ('alumnos', 'docentes', 'administrativos'):
        for col in ('nombre', 'apellido'):
            op.execute(
                f"UPDATE {tabla} SET {col} = regexp_replace({col}, '\\s{2,}', ' ', 'g') "
                f"WHERE {col} ~ '\\s{{2,}}'"
            )

    # 2. Corregir filas partidas (las que quedaron con 'Julio' / 'César  Toledo Vaca' → 'Julio César' / 'Toledo Vaca')
    op.execute(
        "UPDATE alumnos SET nombre = 'Julio César', apellido = 'Toledo Vaca' "
        "WHERE id_alumno = 2 AND nombre = 'Julio' AND apellido LIKE 'César%Toledo%'"
    )
    op.execute(
        "UPDATE administrativos SET nombre = 'Julio César', apellido = 'Toledo Vaca' "
        "WHERE id_administrativo = 17 AND nombre = 'Julio' AND apellido LIKE 'César%Toledo%'"
    )

    # 3. Desactivar usuarios demo
    op.execute("UPDATE usuarios SET activo = false WHERE id_usuario IN (6, 7, 23)")

    # 4. Desactivar perfiles docentes / administrativos de esos usuarios
    op.execute("UPDATE docentes SET estado = 'inactivo' WHERE id_docente IN (3, 16)")
    op.execute("UPDATE administrativos SET estado = 'inactivo' WHERE id_administrativo IN (16, 17)")


def downgrade() -> None:
    # Reactivar cuentas (el usuario 1 no fue desactivado, así que solo reactivamos los que se bajaron)
    op.execute("UPDATE usuarios SET activo = true WHERE id_usuario IN (6, 7, 23)")
    op.execute("UPDATE docentes SET estado = 'activo' WHERE id_docente IN (3, 16)")
    op.execute("UPDATE administrativos SET estado = 'activo' WHERE id_administrativo IN (16, 17)")

    # Nota: los cambios de whitespace y las correcciones de nombre partido son
    # difíciles de revertir con exactitud (se perdería 'Julio César' → 'Julio').
    # Para desarrollo esto es suficiente; en producción habría respaldo previo.
