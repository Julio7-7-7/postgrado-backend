"""limpieza de correo previa a la tabla persona

Revision ID: a1b2c3d4e5f7
Revises: f3a9c21b7d88
Create Date: 2026-09-18 10:00:00.000000

Corrige inconsistencias de datos detectadas al planificar la tabla `personas`
(el correo pasará a ser único por persona, así que debe quedar consistente
antes de migrar el esquema):

1. Borrado en cascada de 14 filas de `alumnos` (ids 8,9,10,11,12,13,14,15,16,
   17,24,25,26,27) detectadas con `id_usuario` desplazado respecto al propio
   (ej. alumno #8 "Ana García" con `id_usuario` apuntando al Usuario real de
   otro alumno) — patrón sistemático de un bug de siembra de datos de
   prueba, no personas reales. Decisión del usuario: eliminar por completo
   (no solo desvincular), incluyendo lo que arrastran en cascada: 10 filas de
   `detalle_programa_alumno`, 38 `notas`, 15 `control_documentacion`, 14
   `orden_pago`, 27 `transaccion_pago`, 35 `pagos`. Se verificó que estas 14
   filas no tienen `solicitud`, `historial_inscripcion` ni
   `certificados_notas` asociados (0 en las tres). El alumno #46 (Cristian
   Choque) tenía el mismo síntoma pero es persona real — se resuelve en el
   punto 3, no se borra acá.

2. Sincroniza `correo` de cada fila de alumnos/docentes/administrativos con el
   email real de su propio Usuario vinculado (hoy `correo` es una copia que
   puede quedar desactualizada; el email real vive en `usuarios.email`).
   Encontrado: docente CI 13275108 (Julio César Toledo Vaca) tenía guardado
   el correo de OTRA persona (julio.toledo2030@gmail.com, que es el de CI
   12345678) en vez del suyo propio (julio.toledo3200@gmail.com).

3. Caso puntual: Cristian Choque (CI 157157) tenía dos cuentas de Usuario
   separadas — Usuario 59 (alumno2@ejemplo.com, con perfil de alumno) y
   Usuario 134 (alumno1@ejemplo.com, con perfil de docente). Decisión del
   usuario: se fusiona en Usuario 134. El perfil de alumno se re-vincula a
   Usuario 134, se le agrega el rol `alumno`, y Usuario 59 queda desactivado
   (no se borra, por trazabilidad).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a1b2c3d4e5f7'
down_revision: Union[str, Sequence[str], None] = 'f3a9c21b7d88'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLAS_PERSONA = ["alumnos", "docentes", "administrativos"]

ALUMNOS_PRUEBA_CORRUPTOS = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 24, 25, 26, 27]


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Borrado en cascada de las 14 filas de alumno de prueba corruptas — va
    # PRIMERO porque el paso 2 (sincronizar correo) colisionaría con estas filas
    # si siguieran existiendo (varias comparten correo con el Usuario real de
    # otra fila del mismo lote corrupto).
    ids = ALUMNOS_PRUEBA_CORRUPTOS
    conn.execute(sa.text(
        "DELETE FROM pagos WHERE id_transaccion IN ("
        "  SELECT id_transaccion FROM transaccion_pago WHERE id_detalle_programa_alumno IN ("
        "    SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        "  ) OR id_orden_pago IN ("
        "    SELECT id_orden_pago FROM orden_pago WHERE id_detalle_programa_alumno IN ("
        "      SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        "    )"
        "  )"
        ")"
    ), {"ids": ids})
    conn.execute(sa.text(
        "DELETE FROM transaccion_pago WHERE id_detalle_programa_alumno IN ("
        "  SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        ") OR id_orden_pago IN ("
        "  SELECT id_orden_pago FROM orden_pago WHERE id_detalle_programa_alumno IN ("
        "    SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        "  )"
        ")"
    ), {"ids": ids})
    conn.execute(sa.text(
        "DELETE FROM orden_pago WHERE id_detalle_programa_alumno IN ("
        "  SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        ")"
    ), {"ids": ids})
    conn.execute(sa.text(
        "DELETE FROM control_documentacion WHERE id_detalle_programa_alumno IN ("
        "  SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        ")"
    ), {"ids": ids})
    conn.execute(sa.text(
        "DELETE FROM notas WHERE id_detalle_programa_alumno IN ("
        "  SELECT id_detalle_programa_alumno FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
        ")"
    ), {"ids": ids})
    conn.execute(sa.text(
        "DELETE FROM detalle_programa_alumno WHERE id_alumno = ANY(:ids)"
    ), {"ids": ids})
    conn.execute(sa.text(
        "DELETE FROM alumnos WHERE id_alumno = ANY(:ids)"
    ), {"ids": ids})

    # 2. Sincronizar correo con el Usuario vinculado en las 3 tablas.
    for tabla in TABLAS_PERSONA:
        conn.execute(sa.text(
            f"UPDATE {tabla} t SET correo = u.email "
            f"FROM usuarios u WHERE t.id_usuario = u.id_usuario AND t.correo <> u.email"
        ))

    # 3. Fusión puntual Cristian Choque (CI 157157): alumno pasa de Usuario 59 a 134.
    conn.execute(sa.text(
        "UPDATE alumnos SET id_usuario = 134, correo = 'alumno1@ejemplo.com' "
        "WHERE ci = '157157' AND id_usuario = 59"
    ))
    conn.execute(sa.text(
        "INSERT INTO usuario_roles (id_usuario, id_rol, rol_activo, created_at) "
        "SELECT 134, id_rol, true, now() FROM roles WHERE nombre = 'alumno' "
        "ON CONFLICT (id_usuario, id_rol) DO UPDATE SET rol_activo = true"
    ))
    conn.execute(sa.text(
        "UPDATE usuarios SET activo = false WHERE id_usuario = 59"
    ))


def downgrade() -> None:
    """No revierte los datos (limpieza de inconsistencias, no hay valor original
    correcto al que volver)."""
    pass
