-- Migración 029: control_documentacion con UNIQUE(id_dpt, id_requisito)
--
-- Problema: con autoflush=False el dedupe de generar_control_descuento no veía
-- los controles de la modalidad recién agregados en la sesión → ciertos DPAs
-- terminaron con 2 filas para el mismo requisito (una por la modalidad y otra
-- por el descuento). El administrador aprobaba 5 y quedaban 2 duplicadas
-- "pendientes para siempre" que la matriz ni siquiera muestra.
--
-- Aquí: (1) se deduplican los duplicados existentes conservando por
-- (id_detalle_programa_alumno, id_requisito) la fila de mejor estado
-- (aceptado > entregado > rechazado > pendiente), con archivo primero y luego
-- la de mayor id; (2) se agrega la constraint UNIQUE para que la BD lo
-- garantice (futuros duplicados tiran error de integridad, no silencio).

WITH ordenadas AS (
    SELECT
        id_control_documentacion,
        row_number() OVER (
            PARTITION BY id_detalle_programa_alumno, id_requisito
            ORDER BY
                CASE estado
                    WHEN 'aceptado'  THEN 4
                    WHEN 'entregado' THEN 3
                    WHEN 'rechazado' THEN 2
                    ELSE 1
                END DESC,
                (url_documento IS NOT NULL) DESC,
                id_control_documentacion DESC
        ) AS rn
    FROM control_documentacion
)
DELETE FROM control_documentacion c
WHERE EXISTS (
    SELECT 1 FROM ordenadas o
    WHERE o.id_control_documentacion = c.id_control_documentacion
      AND o.rn > 1
);

ALTER TABLE control_documentacion
    ADD CONSTRAINT uq_control_documentacion_dpa_requisito
    UNIQUE (id_detalle_programa_alumno, id_requisito);