-- Reversión de familias_compresor_20261119_aplicar.sql.
-- Restaura desde ops_bkp_20261119_familias las fichas, los renglones de cargas y el presupuesto 8629; devuelve el stock y
-- las compras de Bejerman a las fichas de origen; borra las 4 fichas nuevas y los registros de repuestos_cambios; no baja «revision».
-- Se niega si alguna ficha nueva ya se usa en cargas, presupuestos, movimientos u otras tablas, o si cambió su stock de Bejerman.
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
  IF to_regclass('public.ops_bkp_20261119_familias') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_familias: no hay nada que revertir.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Familias de compresor 19/11/2026%') <> 31 THEN
    RAISE EXCEPTION 'No están los 31 registros de la corrección en repuestos_cambios.';
  END IF;
  SELECT array_agg(id) INTO nuevas FROM catalogo_repuestos WHERE codigo IN ('1504010','1519001','1519002','1519003') AND bejerman_codigo = codigo;
  IF COALESCE(array_length(nuevas, 1), 0) <> 4 THEN
    RAISE EXCEPTION 'No están las 4 fichas nuevas vinculadas con Bejerman: revertir a mano.';
  END IF;
  -- Las fichas nuevas no pueden tener uso fuera de los registros propios de la corrección.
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
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_codigo IN ('1504010','1519001','1519002','1519003')
                AND repuesto_id = ANY (nuevas)) THEN
    RAISE EXCEPTION 'Una ficha nueva figura en un presupuesto: revertir a mano.';
  END IF;
  -- El stock de Bejerman de las nuevas debe ser el que se movió (si el sync lo cambió, no hay vuelta exacta).
  IF (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id = ANY (nuevas)) <> 3 + 2 + 2 + 2 THEN
    RAISE EXCEPTION 'Cambió la cantidad de filas de stock de Bejerman de las fichas nuevas: revertir a mano.';
  END IF;
  -- Renglones movidos: siguen donde los dejó la corrección.
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_familias b LEFT JOIN technical_intervention_items t ON t.id = b.fila_id
              WHERE b.tabla = 'technical_intervention_items' AND (t.id IS NULL OR t.repuesto_id <> 567)) THEN
    RAISE EXCEPTION 'Algún renglón de carga movido ya cambió: revertir a mano.';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_familias b LEFT JOIN quote_items qi ON qi.id = b.fila_id
              WHERE b.tabla = 'quote_items' AND (qi.id IS NULL OR qi.repuesto_id <> 567 OR qi.repuesto_codigo <> '1514001')) THEN
    RAISE EXCEPTION 'El renglón de presupuesto movido ya cambió: revertir a mano.';
  END IF;
END
$$;

-- Stock y compras vuelven a las fichas de origen.
UPDATE repuestos_stock_bejerman s SET repuesto_id = m.viejo
  FROM (VALUES ('1504010', 7859), ('1519001', 8911), ('1519002', 7877), ('1519003', 7907)) AS m(codigo, viejo)
 WHERE s.repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = m.codigo AND bejerman_codigo = m.codigo);
UPDATE repuestos_compras_historial h SET repuesto_id = m.viejo
  FROM (VALUES ('1504010', 7859), ('1519001', 8911)) AS m(codigo, viejo)
 WHERE h.repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = m.codigo AND bejerman_codigo = m.codigo);

-- Las fichas nuevas se borran antes de restaurar los códigos viejos (el código es único).
DELETE FROM repuestos_cambios WHERE nota LIKE '%Familias de compresor 19/11/2026%';
DELETE FROM catalogo_repuestos WHERE codigo IN ('1504010','1519001','1519002','1519003') AND bejerman_codigo = codigo;

-- Fichas: valores anteriores.
UPDATE catalogo_repuestos c
   SET codigo = r.codigo, nombre = r.nombre, estado = r.estado, notas = r.notas, activo = r.activo,
       bejerman_codigo = r.bejerman_codigo, bejerman_descripcion = r.bejerman_descripcion,
       bejerman_controla_stock = r.bejerman_controla_stock, bejerman_controla_partida = r.bejerman_controla_partida,
       bejerman_factor_conversion = r.bejerman_factor_conversion, subrubro_codigo = r.subrubro_codigo,
       stock_on_hand = r.stock_on_hand, costo_moneda = r.costo_moneda, costo_usd = r.costo_usd, costo_neto = r.costo_neto,
       multiplicador = r.multiplicador, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).*
          FROM ops_bkp_20261119_familias b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;

UPDATE technical_intervention_items t SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_familias b WHERE b.tabla = 'technical_intervention_items' AND t.id = b.fila_id;
UPDATE quote_items qi SET repuesto_id = (b.datos->>'repuesto_id')::int, repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261119_familias b WHERE b.tabla = 'quote_items' AND qi.id = b.fila_id;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (7859, 8911, 7877, 7907) AND bejerman_codigo IS DISTINCT FROM codigo)
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('1504010','1519001','1519002','1519003')) <> 4
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 135) <> 9
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (135, 136) AND activo) <> 2
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 567 AND costo_usd <> 220.00) THEN
    RAISE EXCEPTION 'Postcheck de la reversión: algo no volvió como estaba.';
  END IF;
END
$$;

DROP TABLE ops_bkp_20261119_familias;

\echo '=== Fichas después de revertir ==='
SELECT id, codigo, nombre, activo, costo_usd, multiplicador, stock_on_hand FROM catalogo_repuestos
 WHERE id IN (567,9250,9251,9248,7859,8911,7877,7907,135,136) ORDER BY codigo;
