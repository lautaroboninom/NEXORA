-- Revierte me073_pila_y_pack_kangaroo_20261118_aplicar.sql: la ficha 9143 (ME073) vuelve a ser
-- «Pack Bateria Kangaroo…» a USD 33,80 con los equipos Kangaroo, se borra la ficha 1509011 y los 3
-- registros de repuestos_cambios del 18/11.
-- Sólo revierte si las dos fichas siguen exactamente como las dejó el script y si nadie usó todavía la
-- 1509011 (presupuestos, carga técnica, solicitudes, stock, proveedores…); si no, aborta.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  nuevo_id integer;
  fk record;
  usado boolean;
BEGIN
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Pila ME073 y pack Kangaroo 18/11/2026%') <> 3 THEN
    RAISE EXCEPTION 'No están los 3 registros del 18/11: no hay nada que revertir o ya se revirtió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos
                  WHERE id = 9143 AND codigo = 'ME073' AND bejerman_codigo = 'ME073'
                    AND nombre = 'Pila Ni-MH 3,6V 80mAh 2 pines' AND costo_moneda = 'USD' AND costo_usd = 1.74
                    AND costo_neto = 2644.80 AND multiplicador IS NULL AND precio_venta IS NULL
                    AND fecha_ultima_compra = DATE '2025-12-17' AND estado = 'Longfian | JAY-5'
                    AND notas = 'No es el pack de la bomba Kangaroo: ese es el 1509011.') THEN
    RAISE EXCEPTION 'La ficha 9143 cambió después del 18/11: revisar a mano antes de revertir.';
  END IF;

  SELECT id INTO nuevo_id FROM catalogo_repuestos
   WHERE codigo = '1509011' AND bejerman_codigo IS NULL AND subrubro_codigo = '1509'
     AND nombre = 'Pack de baterías 7,2V para bomba Kangaroo 224/324'
     AND costo_moneda = 'USD' AND costo_usd = 33.80 AND costo_neto = 51376.00
     AND multiplicador IS NULL AND precio_venta IS NULL AND COALESCE(stock_on_hand, 0) = 0;
  IF nuevo_id IS NULL THEN
    RAISE EXCEPTION 'La ficha 1509011 cambió (o se vinculó con Bejerman) después del 18/11: revisar a mano.';
  END IF;

  -- Nadie tiene que estar usando la ficha nueva: tablas con FK a catalogo_repuestos y las que no tienen FK.
  FOR fk IN
    SELECT c.conrelid::regclass AS tabla, a.attname AS columna
      FROM pg_constraint c
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
     WHERE c.contype = 'f' AND c.confrelid = 'catalogo_repuestos'::regclass
       AND c.conrelid <> 'repuestos_cambios'::regclass
  LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE %I = $1)', fk.tabla, fk.columna) INTO usado USING nuevo_id;
    IF usado THEN
      RAISE EXCEPTION 'La ficha 1509011 ya se usa en %.%: no se revierte.', fk.tabla, fk.columna;
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = nuevo_id OR UPPER(BTRIM(repuesto_codigo)) = '1509011')
     OR EXISTS (SELECT 1 FROM technical_catalog_requests WHERE tipo = 'repuesto' AND resolved_catalog_id = nuevo_id)
     OR EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones WHERE request_payload::text LIKE '%"1509011"%') THEN
    RAISE EXCEPTION 'La ficha 1509011 ya está en un presupuesto, una solicitud o una operación de stock: no se revierte.';
  END IF;
END
$$;

DELETE FROM repuestos_cambios WHERE nota LIKE '%Pila ME073 y pack Kangaroo 18/11/2026%';
DELETE FROM catalogo_repuestos WHERE codigo = '1509011' AND bejerman_codigo IS NULL;

UPDATE catalogo_repuestos
   SET nombre = 'Pack Bateria Kangaroo 3,6V 80mA Ni-Mh 2 Pines',
       costo_moneda = 'USD', costo_usd = 33.80, costo_neto = 0.00,
       fecha_ultima_compra = NULL,
       estado = E'Kangaroo\nKANGAROO | 324',
       notas = NULL,
       updated_at = NOW()
 WHERE id = 9143;

SELECT id, codigo, nombre, costo_moneda, costo_usd, costo_neto, replace(estado, E'\n', ' // ') AS equipos, notas
  FROM catalogo_repuestos WHERE id = 9143 OR codigo = '1509011';
