-- Reversión de piezas_internas_compresor_20261119_aplicar.sql.
-- Restaura desde ops_bkp_20261119_piezas_internas las fichas, los renglones de cargas, los presupuestos abiertos
-- y sus fotos técnicas; borra la ficha 1514019 y los registros de repuestos_cambios; no baja «revision».
-- Se niega si la 1514019 ya está vinculada con Bejerman o se usó en una carga o un presupuesto.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  nuevo integer;
  r record;
  n integer;
BEGIN
  IF to_regclass('public.ops_bkp_20261119_piezas_internas') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_piezas_internas: no hay nada que revertir.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Piezas internas de compresor 19/11/2026%') <> 23 THEN
    RAISE EXCEPTION 'No están los 23 registros de la corrección en repuestos_cambios.';
  END IF;
  SELECT id INTO nuevo FROM catalogo_repuestos WHERE codigo = '1514019';
  IF nuevo IS NULL OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = nuevo AND bejerman_codigo IS NOT NULL) THEN
    RAISE EXCEPTION 'La ficha 1514019 no está o ya está vinculada con Bejerman: revertir a mano.';
  END IF;
  -- La ficha nueva no puede tener uso fuera de los registros propios de la corrección.
  FOR r IN
    SELECT tc.relname AS tabla, a.attname AS columna
      FROM pg_constraint k
      JOIN pg_class tc ON tc.oid = k.conrelid
      JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY (k.conkey)
     WHERE k.contype = 'f' AND k.confrelid = 'catalogo_repuestos'::regclass AND array_length(k.conkey, 1) = 1
       AND tc.relname NOT IN ('repuestos_cambios')
  LOOP
    EXECUTE format('SELECT COUNT(*) FROM %I WHERE %I = $1', r.tabla, r.columna) INTO n USING nuevo;
    IF n > 0 THEN
      RAISE EXCEPTION 'La ficha 1514019 ya se usa en %.% (% filas): revertir a mano.', r.tabla, r.columna, n;
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_codigo = '1514019') THEN
    RAISE EXCEPTION 'La 1514019 figura en un presupuesto: revertir a mano.';
  END IF;
  -- Los renglones movidos siguen donde los dejó la corrección.
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_piezas_internas b
               LEFT JOIN technical_intervention_items t ON t.id = b.fila_id
              WHERE b.tabla = 'technical_intervention_items'
                AND (t.id IS NULL OR t.repuesto_id <> CASE (b.datos->>'repuesto_id')::int WHEN 7893 THEN 9357 ELSE 8914 END)) THEN
    RAISE EXCEPTION 'Algún renglón de carga movido ya cambió: revertir a mano.';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_piezas_internas b
               LEFT JOIN quote_items qi ON qi.id = b.fila_id
              WHERE b.tabla = 'quote_items' AND (qi.id IS NULL OR qi.repuesto_id <> 9357 OR qi.repuesto_codigo <> '1514005')) THEN
    RAISE EXCEPTION 'Algún renglón de presupuesto movido ya cambió: revertir a mano.';
  END IF;
END
$$;

-- Fichas: valores anteriores de las columnas que tocó la corrección.
UPDATE catalogo_repuestos c
   SET nombre = r.nombre, estado = r.estado, notas = r.notas, activo = r.activo, costo_moneda = r.costo_moneda,
       costo_usd = r.costo_usd, costo_neto = r.costo_neto, multiplicador = r.multiplicador, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).*
          FROM ops_bkp_20261119_piezas_internas b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;

UPDATE technical_intervention_items t
   SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_piezas_internas b
 WHERE b.tabla = 'technical_intervention_items' AND t.id = b.fila_id;

UPDATE quote_items qi
   SET repuesto_id = (b.datos->>'repuesto_id')::int, repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261119_piezas_internas b
 WHERE b.tabla = 'quote_items' AND qi.id = b.fila_id;

UPDATE quotes q
   SET technical_snapshot = b.datos->'technical_snapshot'
  FROM ops_bkp_20261119_piezas_internas b
 WHERE b.tabla = 'quotes' AND q.id = b.fila_id;

DELETE FROM repuestos_cambios WHERE nota LIKE '%Piezas internas de compresor 19/11/2026%';
DELETE FROM catalogo_repuestos WHERE codigo = '1514019' AND bejerman_codigo IS NULL;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = '1514019')
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id IN (7893, 7895)) <> 45
     OR (SELECT COUNT(*) FROM quote_items WHERE id IN (4315, 4810, 4886, 4902) AND repuesto_id = 7893 AND repuesto_codigo = '1518001') <> 4
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (7893, 7895) AND activo) <> 2
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (3843,3844,8914,9357) AND costo_usd <> 17.00) THEN
    RAISE EXCEPTION 'Postcheck de la reversión: algo no volvió como estaba.';
  END IF;
END
$$;

DROP TABLE ops_bkp_20261119_piezas_internas;

\echo '=== Fichas después de revertir ==='
SELECT id, codigo, nombre, activo, costo_usd, multiplicador FROM catalogo_repuestos
 WHERE id IN (3843,3844,8914,9357,9265,9266,7893,7895,9356,9239,567) ORDER BY codigo;
