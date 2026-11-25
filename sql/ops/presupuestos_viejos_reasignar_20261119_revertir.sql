-- Reversión de presupuestos_viejos_reasignar_20261119_aplicar.sql: los 7 renglones y los 5 movimientos vuelven a su ficha anterior.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261119_reasignar') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_reasignar: no hay nada que revertir.';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_reasignar b LEFT JOIN quote_items qi ON qi.id = b.fila_id
              WHERE b.tabla = 'quote_items' AND (qi.id IS NULL OR qi.repuesto_id NOT IN (9312, 9251)))
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_reasignar b LEFT JOIN repuestos_movimientos m ON m.id = b.fila_id
              WHERE b.tabla = 'repuestos_movimientos' AND (m.id IS NULL OR m.repuesto_id NOT IN (9312, 9251))) THEN
    RAISE EXCEPTION 'Algún renglón o movimiento reasignado ya cambió: revertir a mano.';
  END IF;
END
$$;

UPDATE quote_items qi SET repuesto_id = (b.datos->>'repuesto_id')::int, repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261119_reasignar b WHERE b.tabla = 'quote_items' AND qi.id = b.fila_id;
UPDATE repuestos_movimientos m SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_reasignar b WHERE b.tabla = 'repuestos_movimientos' AND m.id = b.fila_id;
DELETE FROM repuestos_cambios WHERE nota LIKE '%Presupuestos viejos reasignados 19/11/2026%';

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4470, 4462, 4468, 4489, 4492, 4522) AND repuesto_id = 9239 AND repuesto_codigo = '1514007') <> 6
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 4039 AND repuesto_id = 8914 AND repuesto_codigo = '1514004')
     OR (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (506, 518, 522, 524, 314) AND repuesto_id IN (9239, 8914)) <> 5 THEN
    RAISE EXCEPTION 'Postcheck de la reversión: algo no volvió como estaba.';
  END IF;
END
$$;

DROP TABLE ops_bkp_20261119_reasignar;
\echo 'Revertido.'
