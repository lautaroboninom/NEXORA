-- Revierte g2s_c20_usado_20261125_aplicar.sql: la placa usada vuelve al código 1502018.
-- Sólo corre si el 1502018 sigue libre (si ya se dio de alta la placa nueva, no se puede revertir).
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off
SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261125_g2s_c20_usado') IS NULL THEN RAISE EXCEPTION 'No hay respaldo.'; END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9385 AND codigo = '1502034') THEN
    RAISE EXCEPTION 'La ficha 9385 ya no tiene el 1502034.'; END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = '1502018' OR bejerman_codigo = '1502018')
     OR EXISTS (SELECT 1 FROM repuestos_altas_bejerman WHERE codigo = '1502018') THEN
    RAISE EXCEPTION 'El 1502018 ya lo ocupa la placa nueva.'; END IF;
END $$;

UPDATE catalogo_repuestos c SET codigo = b.datos->>'codigo', notas = b.datos->>'notas', updated_at = NOW()
  FROM ops_bkp_20261125_g2s_c20_usado b WHERE b.tabla = 'catalogo_repuestos' AND c.id = b.fila_id;
UPDATE quote_items qi SET repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261125_g2s_c20_usado b WHERE b.tabla = 'quote_items' AND qi.id = b.fila_id AND qi.repuesto_codigo = '1502034';
UPDATE quotes qq SET technical_snapshot = b.datos->'technical_snapshot'
  FROM ops_bkp_20261125_g2s_c20_usado b WHERE b.tabla = 'quotes' AND qq.id = b.fila_id;
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota)
VALUES (9385, '1502018', 'recodificacion', 'Reversión: código devuelto de 1502034 a 1502018. 25/11/2026');
DROP TABLE ops_bkp_20261125_g2s_c20_usado;
SELECT id, codigo, tipo_articulo FROM catalogo_repuestos WHERE id = 9385;
