-- Reversión de codigos_formato_20261124_aplicar.sql: vuelven NX-2E4621037379, NX-847A52240360 y U1208049 (fichas, renglones de
-- presupuesto y foto técnica del 16110), se reinsertan las fichas borradas 9321 y 8162 con su id (el disparador les vuelve a crear la
-- barrera), sus registros de repuestos_cambios recuperan el repuesto_id, BI001 recupera su N° de parte y se borran los registros
-- «Códigos con formato 24/11/2026».
-- Se niega si alguno de los códigos viejos ya lo tomó otra ficha o si las fichas cambiaron de código después.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off
SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261124_codigos') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261124_codigos: no hay nada que revertir.'; END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES (9323,'1524003'),(9322,'1502032'),(9353,'1208069')) v(id,cod)
        ON v.id = c.id AND c.codigo = v.cod) <> 3 THEN RAISE EXCEPTION 'Alguna ficha recodificada cambió de código: revertir a mano.'; END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (9321, 8162)) THEN RAISE EXCEPTION 'Las fichas 9321 u 8162 ya existen.'; END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(codigo) IN ('NX-2E4621037379','NX-847A52240360','U1208049','NX-4D8B81D31F5D','R12116')) THEN
    RAISE EXCEPTION 'Algún código viejo ya lo usa otra ficha.'; END IF;
END $$;

UPDATE catalogo_repuestos c
   SET codigo = r.codigo, subrubro_codigo = r.subrubro_codigo, nro_parte = r.nro_parte, notas = r.notas, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).* FROM ops_bkp_20261124_codigos b
         WHERE b.tabla = 'catalogo_repuestos' AND b.fila_id IN (9323, 9322, 9353, 9259)) r
 WHERE c.id = r.id;

INSERT INTO catalogo_repuestos
SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).*
  FROM ops_bkp_20261124_codigos b WHERE b.tabla = 'catalogo_repuestos' AND b.fila_id IN (9321, 8162);

UPDATE quote_items qi SET repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261124_codigos b WHERE b.tabla = 'quote_items' AND qi.id = b.fila_id;
UPDATE quotes qq SET technical_snapshot = b.datos->'technical_snapshot'
  FROM ops_bkp_20261124_codigos b WHERE b.tabla = 'quotes' AND qq.id = b.fila_id;
UPDATE repuestos_cambios rc SET repuesto_id = (b.datos->>'repuesto_id')::bigint
  FROM ops_bkp_20261124_codigos b WHERE b.tabla = 'repuestos_cambios' AND rc.id = b.fila_id AND rc.repuesto_id IS NULL;

DELETE FROM repuestos_cambios WHERE nota LIKE '%Códigos con formato 24/11/2026%';

DO $$ BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9321, 8162, 9323, 9322, 9353)) <> 5
     OR NOT EXISTS (SELECT 1 FROM production_component_guards WHERE order_id IS NULL AND repuesto_id = 9321)
     OR NOT EXISTS (SELECT 1 FROM production_component_guards WHERE order_id IS NULL AND repuesto_id = 8162) THEN
    RAISE EXCEPTION 'Postcheck de la reversión falló.'; END IF;
END $$;
DROP TABLE ops_bkp_20261124_codigos;
SELECT id, codigo, nombre, activo FROM catalogo_repuestos WHERE id IN (9321, 9322, 9323, 9353, 8162) ORDER BY id;
