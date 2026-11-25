-- Revierte fuente_1409061_costo_nombre_20261118_aplicar.sql: la ficha 9313 (1409061) vuelve a quedar
-- sin costo y con el nombre de Bejerman, y se borran los 2 registros de repuestos_cambios del 18/11.
-- Sólo revierte si la ficha sigue exactamente como la dejó el script (si alguien la editó después, aborta).
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE repuesto_id = 9313 AND nota LIKE '%Fuente 1409061 18/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'No están los 2 registros del 18/11: no hay nada que revertir o ya se revirtió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos
                  WHERE id = 9313 AND codigo = '1409061' AND costo_moneda = 'USD' AND costo_usd = 11.05
                    AND costo_neto = 16796.00 AND multiplicador IS NULL AND precio_venta IS NULL
                    AND nombre = 'FUENTE 12V 4A KISOJIMAT FSW-1240TT') THEN
    RAISE EXCEPTION 'La ficha 9313 cambió después del 18/11: revisar a mano antes de revertir.';
  END IF;
END
$$;

UPDATE catalogo_repuestos
   SET costo_moneda = 'USD', costo_usd = NULL, costo_neto = 0.00,
       nombre = 'FUENTE ALIMENTACION KISOJIMAT FSW-1240TT', updated_at = NOW()
 WHERE id = 9313;

DELETE FROM repuestos_cambios WHERE repuesto_id = 9313 AND nota LIKE '%Fuente 1409061 18/11/2026%';

SELECT id, codigo, nombre, costo_moneda, costo_usd, costo_neto, multiplicador, precio_venta
  FROM catalogo_repuestos WHERE id = 9313;
