-- Reversión de cierre_articulos_20261119_aplicar.sql: nombres y consumos 20 y 22 como estaban.
-- Las descripciones de Bejerman se revierten aparte: outputs/articulos_bejerman_20261119/descripciones.py prod --revert.
-- Se niega si un consumo ya mandó un movimiento a Bejerman.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261119_cierre') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_cierre: no hay nada que revertir.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o, jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d
              WHERE o.id IN (20, 22) AND d.value->>'status' IN ('sending','uncertain','confirmed')) THEN
    RAISE EXCEPTION 'Un consumo ya tiene un movimiento en Bejerman: revertir a mano.';
  END IF;
END
$$;

UPDATE catalogo_repuestos c
   SET nombre = r.nombre, bejerman_descripcion = r.bejerman_descripcion, estado = r.estado, nro_parte = r.nro_parte, notas = r.notas, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).* FROM ops_bkp_20261119_cierre b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;
UPDATE repuestos_presupuesto_operaciones x
   SET request_payload = b.datos->'request_payload', estado = b.datos->>'estado', last_error = b.datos->>'last_error', updated_at = NOW()
  FROM ops_bkp_20261119_cierre b WHERE b.tabla = 'repuestos_presupuesto_operaciones' AND x.id = b.fila_id;
DELETE FROM repuestos_conciliaciones WHERE tipo = 'asignacion_operacion' AND detalle->>'nota' = 'Cierre de artículos 19/11/2026';
DELETE FROM repuestos_cambios WHERE nota LIKE '%Cierre de artículos 19/11/2026%';
DROP TABLE ops_bkp_20261119_cierre;
