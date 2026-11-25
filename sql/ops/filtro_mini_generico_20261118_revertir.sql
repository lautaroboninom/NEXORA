-- Revierte filtro_mini_generico_20261118_aplicar.sql: la ficha 510 (1208004) vuelve a llamarse «Filtro de aire Auto CPAP
-- BMC MINI Genérico», con costo USD 38,00 (neto $55.290) y sin multiplicador propio, y se borran los 2 registros del 18/11
-- en repuestos_cambios. Sólo revierte si la ficha sigue exactamente como la dejó el script; si alguien la editó después, aborta.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE repuesto_id = 510 AND nota LIKE '%Filtro MINI genérico 18/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'No están los 2 registros del 18/11: no hay nada que revertir o ya se revirtió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos
                  WHERE id = 510 AND codigo = '1208004' AND nombre = 'Filtro de aire Auto CPAP BMC MINI'
                    AND costo_moneda = 'USD' AND costo_usd = 1.00 AND costo_neto = 1520.00 AND multiplicador = 4.5) THEN
    RAISE EXCEPTION 'La ficha 510 cambió después del 18/11: revisar a mano antes de revertir.';
  END IF;
END
$$;

UPDATE catalogo_repuestos
   SET nombre = 'Filtro de aire Auto CPAP BMC MINI Genérico',
       costo_moneda = 'USD', costo_usd = 38.00, costo_neto = 55290.00, multiplicador = NULL,
       updated_at = NOW()
 WHERE id = 510;

DELETE FROM repuestos_cambios WHERE repuesto_id = 510 AND nota LIKE '%Filtro MINI genérico 18/11/2026%';

SELECT id, codigo, nombre, costo_moneda, costo_usd, costo_neto, multiplicador FROM catalogo_repuestos WHERE id = 510;
