-- Reversión de choques_1507_1509_20261119_aplicar.sql.
-- Restaura desde ops_bkp_20261119_choques las fichas 9250, 9251, 3814, 9150, 9242 y 7885 y el renglón 3972; devuelve el stock y las
-- compras de Bejerman a las fichas de origen; borra las 3 fichas nuevas y los registros de repuestos_cambios.
-- Se niega si alguna ficha nueva ya se usa en cargas, presupuestos, movimientos u otras tablas.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  r record;
  n integer;
  nuevas integer[];
BEGIN
  IF to_regclass('public.ops_bkp_20261119_choques') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_choques: no hay nada que revertir.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Choques 1507 y 1509 19/11/2026%') <> 12 THEN
    RAISE EXCEPTION 'No están los 12 registros de la corrección en repuestos_cambios.';
  END IF;
  SELECT array_agg(id) INTO nuevas FROM catalogo_repuestos WHERE codigo IN ('1507005','1507006','1509008') AND bejerman_codigo = codigo;
  IF COALESCE(array_length(nuevas, 1), 0) <> 3 THEN
    RAISE EXCEPTION 'No están las 3 fichas nuevas vinculadas con Bejerman: revertir a mano.';
  END IF;
  FOR r IN
    SELECT tc.relname AS tabla, a.attname AS columna
      FROM pg_constraint k
      JOIN pg_class tc ON tc.oid = k.conrelid
      JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY (k.conkey)
     WHERE k.contype = 'f' AND k.confrelid = 'catalogo_repuestos'::regclass AND array_length(k.conkey, 1) = 1
       AND tc.relname NOT IN ('repuestos_cambios', 'repuestos_stock_bejerman', 'repuestos_compras_historial')
  LOOP
    EXECUTE format('SELECT COUNT(*) FROM %I WHERE %I = ANY($1)', r.tabla, r.columna) INTO n USING nuevas;
    IF n > 0 THEN
      RAISE EXCEPTION 'Una ficha nueva ya se usa en %.% (% filas): revertir a mano.', r.tabla, r.columna, n;
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = ANY (nuevas)) THEN
    RAISE EXCEPTION 'Una ficha nueva figura en un presupuesto: revertir a mano.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id = ANY (nuevas)) <> 6 THEN
    RAISE EXCEPTION 'Cambió la cantidad de filas de stock de Bejerman de las fichas nuevas: revertir a mano.';
  END IF;
END
$$;

UPDATE repuestos_stock_bejerman s SET repuesto_id = m.viejo
  FROM (VALUES ('1507005', 9150), ('1507006', 9242), ('1509008', 7885)) AS m(codigo, viejo)
 WHERE s.repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = m.codigo AND bejerman_codigo = m.codigo);
UPDATE repuestos_compras_historial h SET repuesto_id = m.viejo
  FROM (VALUES ('1507005', 9150), ('1507006', 9242), ('1509008', 7885)) AS m(codigo, viejo)
 WHERE h.repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = m.codigo AND bejerman_codigo = m.codigo);

-- Las fichas nuevas se borran antes de restaurar los códigos viejos (el código es único).
DELETE FROM repuestos_cambios WHERE nota LIKE '%Choques 1507 y 1509 19/11/2026%';
DELETE FROM catalogo_repuestos WHERE codigo IN ('1507005','1507006','1509008') AND bejerman_codigo = codigo;

UPDATE catalogo_repuestos c
   SET codigo = r.codigo, nombre = r.nombre, estado = r.estado, notas = r.notas, activo = r.activo,
       bejerman_codigo = r.bejerman_codigo, bejerman_descripcion = r.bejerman_descripcion,
       bejerman_controla_stock = r.bejerman_controla_stock, bejerman_controla_partida = r.bejerman_controla_partida,
       bejerman_factor_conversion = r.bejerman_factor_conversion, subrubro_codigo = r.subrubro_codigo,
       stock_on_hand = r.stock_on_hand, costo_moneda = r.costo_moneda, costo_usd = r.costo_usd, costo_neto = r.costo_neto,
       multiplicador = r.multiplicador, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).*
          FROM ops_bkp_20261119_choques b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;
UPDATE quote_items qi SET repuesto_id = (b.datos->>'repuesto_id')::int, repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261119_choques b WHERE b.tabla = 'quote_items' AND qi.id = b.fila_id;

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9150, 9242, 7885) AND bejerman_codigo = codigo) <> 3
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('1507005','1507006','1509008')) <> 3
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3814 AND multiplicador IS DISTINCT FROM 1.3)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9251 AND nombre = 'Compresor LONG FIAN JAY 10') THEN
    RAISE EXCEPTION 'Postcheck de la reversión: algo no volvió como estaba.';
  END IF;
END
$$;

DROP TABLE ops_bkp_20261119_choques;

\echo '=== Fichas después de revertir ==='
SELECT id, codigo, nombre, activo, costo_usd, multiplicador, stock_on_hand FROM catalogo_repuestos
 WHERE id IN (9250, 9251, 3814, 9150, 9242, 7885) ORDER BY codigo;
