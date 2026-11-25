-- Revierte filtro_mini_usado_20261118_aplicar.sql: borra la ficha usada U1208049, su stock del taller y el
-- registro de repuestos_cambios del 18/11. Sólo si la ficha no se usó (presupuesto, movimiento o conteo), el
-- taller sigue en 0 y nadie la editó después; si no, aborta sin cambiar nada.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  rid integer;
BEGIN
  SELECT repuesto_id INTO rid FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI usado 18/11/2026%';
  IF rid IS NULL THEN
    RAISE EXCEPTION 'No está el alta del 18/11: no hay nada que revertir o ya se revirtió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = rid AND codigo = 'U1208049' AND tipo_articulo = 'usado') THEN
    RAISE EXCEPTION 'La ficha % ya no es la U1208049 usada: revisar a mano.', rid;
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE repuesto_id = rid AND nota NOT LIKE '%Filtro MINI usado 18/11/2026%') THEN
    RAISE EXCEPTION 'La ficha U1208049 tuvo otros cambios después del alta: revisar a mano.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = rid)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = rid)
     OR EXISTS (SELECT 1 FROM repuestos_conteos WHERE repuesto_id = rid) THEN
    RAISE EXCEPTION 'La ficha U1208049 ya se usó (presupuesto, movimiento o conteo): revertir a mano.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_stock_local WHERE repuesto_id = rid AND cantidad <> 0) THEN
    RAISE EXCEPTION 'El taller tiene stock de U1208049: registrar un conteo en 0 antes de revertir.';
  END IF;
END
$$;

DELETE FROM repuestos_stock_local
 WHERE repuesto_id = (SELECT repuesto_id FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI usado 18/11/2026%');
-- Si otra tabla todavía apunta a la ficha, la clave foránea corta acá y no se borra nada.
DELETE FROM catalogo_repuestos
 WHERE id = (SELECT repuesto_id FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI usado 18/11/2026%')
   AND codigo = 'U1208049';
DELETE FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI usado 18/11/2026%';

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = 'U1208049')
     OR EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI usado 18/11/2026%') THEN
    RAISE EXCEPTION 'Postcheck: la reversión no quedó completa.';
  END IF;
END
$$;

SELECT COUNT(*) AS fichas_u1208049 FROM catalogo_repuestos WHERE codigo = 'U1208049';
