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

FIX 2026-09-21 (incidente en producción): los pasos 1 y 3 estaban escritos
con IDs fijos (`id_alumno` 8-27, `id_usuario` 59/134) tomados de UNA base de
desarrollo puntual. Al correr esta migración contra otra base (producción,
un dev fresco, staging) esos mismos números casi seguro pertenecen a
personas/registros completamente distintos — o a nadie. Eso rompió
`alembic upgrade head` en producción con un `ForeignKeyViolation` porque
`id_usuario=134` no existe ahí (ver INSERT del paso 3), y el paso 1 era
además más peligroso todavía: un DELETE físico en cascada (viola la regla
del proyecto de "no DELETE físicos") que en cualquier base con ≥27 alumnos
reales borraría en silencio los registros de las personas que ocupan esos
IDs — notas, pagos e inscripciones incluidos, sin ningún error que lo
avise. Se corrige así:

- Paso 3: cada statement queda condicionado a que el UPDATE puntual
  (`ci='157157' AND id_usuario=59`) haya afectado una fila Y a que
  `id_usuario=134` exista de verdad en `usuarios` — si el escenario exacto
  no se da (cualquier base que no sea la de desarrollo original), todo el
  bloque queda como no-op limpio.
- Paso 1: el DELETE en cascada queda detrás de la variable de entorno
  `CONFIRMAR_LIMPIEZA_DEV_A1B2C3D4E5F7=1`, que solo se declara a mano en la
  base donde se diagnosticó el patrón. Sin esa variable (el caso de
  cualquier otra instalación, incluida producción), el bloque no se
  ejecuta — cero riesgo de borrar datos reales por coincidencia de IDs.
"""
import os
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

    # 1. Borrado en cascada de las 14 filas de alumno de prueba corruptas.
    # SOLO corre si se declara explícitamente CONFIRMAR_LIMPIEZA_DEV_A1B2C3D4E5F7=1
    # — los ids son específicos de la base donde se diagnosticó el patrón (ver
    # docstring del módulo); en cualquier otra base (producción, un dev fresco,
    # staging) esos mismos ids casi seguro son estudiantes reales, y esto es un
    # DELETE físico irreversible. Sin la variable, este bloque es un no-op.
    if os.getenv("CONFIRMAR_LIMPIEZA_DEV_A1B2C3D4E5F7") == "1":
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

    # 2. Sincronizar correo con el Usuario vinculado en las 3 tablas. Genérico,
    # sin ids fijos: seguro en cualquier base.
    for tabla in TABLAS_PERSONA:
        conn.execute(sa.text(
            f"UPDATE {tabla} t SET correo = u.email "
            f"FROM usuarios u WHERE t.id_usuario = u.id_usuario AND t.correo <> u.email"
        ))

    # 3. Fusión puntual Cristian Choque (CI 157157): alumno pasa de Usuario 59 a 134.
    # Cada paso queda condicionado a que el anterior haya encontrado ALGO —
    # si esta base no tiene exactamente ese alumno con id_usuario=59, o no
    # existe un usuario 134, todo el bloque es un no-op limpio (antes el
    # INSERT/UPDATE de abajo se ejecutaban sin condición y reventaban con
    # ForeignKeyViolation en cualquier base sin usuario 134 — el bug reportado
    # en producción).
    resultado = conn.execute(sa.text(
        "UPDATE alumnos SET id_usuario = 134, correo = 'alumno1@ejemplo.com' "
        "WHERE ci = '157157' AND id_usuario = 59 "
        "AND EXISTS (SELECT 1 FROM usuarios WHERE id_usuario = 134)"
    ))
    if resultado.rowcount > 0:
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
