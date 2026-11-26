-- Reversión de compresores_fabricacion_1409_20261126_aplicar.sql (restaura desde ops_bkp_20261126_compresores_1409):
-- las tres fichas vuelven a 1510019, 1510020 y 1510021 en el subrubro 1510 «Compresores».
-- Revertir también Bejerman (outputs/compresores_subrubros_20261126/devolver_1409_revertir_SBDASEP.sql y
-- devolver_1409_revertir_SBDAMGBI.sql) en el mismo rato.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261126_compresores_1409') IS NULL THEN
    RAISE EXCEPTION 'No hay respaldo: la corrección no se aplicó.';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261126_compresores_1409 WHERE tabla = 'revertido') THEN
    RAISE EXCEPTION 'La reversión ya se corrió.';
  END IF;
END
$$;

-- Fichas: código, vínculo, subrubro, N° de parte y nota como estaban
UPDATE catalogo_repuestos c
   SET codigo = b.codigo, bejerman_codigo = b.bejerman_codigo, subrubro_codigo = b.subrubro_codigo,
       nro_parte = b.nro_parte, notas = b.notas, updated_at = NOW()
  FROM ops_bkp_20261126_compresores_1409 k
 CROSS JOIN LATERAL jsonb_populate_record(NULL::catalogo_repuestos, k.datos) b
 WHERE k.tabla = 'catalogo_repuestos' AND c.id = b.id;

UPDATE quote_items qi SET repuesto_codigo = b.repuesto_codigo
  FROM ops_bkp_20261126_compresores_1409 k
 CROSS JOIN LATERAL jsonb_populate_record(NULL::quote_items, k.datos) b
 WHERE k.tabla = 'quote_items' AND qi.id = b.id;
UPDATE quotes q SET technical_snapshot = k.datos->'technical_snapshot'
  FROM ops_bkp_20261126_compresores_1409 k WHERE k.tabla = 'quotes' AND q.id = k.fila_id::bigint;
UPDATE repuestos_compras_historial t SET article_code = k.datos->>'article_code', repuesto_id = (k.datos->>'repuesto_id')::bigint
  FROM ops_bkp_20261126_compresores_1409 k
 WHERE k.tabla = 'repuestos_compras_historial'
   AND concat_ws('|', t.company_key, t.remote_company, t.remote_branch, t.remote_document_id, t.remote_line_id) = k.fila_id;
UPDATE bejerman_purchase_entry_lines t SET article_code = k.datos->>'article_code', updated_at = NOW()
  FROM ops_bkp_20261126_compresores_1409 k WHERE k.tabla = 'bejerman_purchase_entry_lines' AND t.id::text = k.fila_id;
UPDATE production_order_components t SET codigo = k.datos->>'codigo'
  FROM ops_bkp_20261126_compresores_1409 k WHERE k.tabla = 'production_order_components' AND t.id::text = k.fila_id;

DELETE FROM repuestos_cambios WHERE nota LIKE '%Fabricación 1409 26/11/2026';

INSERT INTO ops_bkp_20261126_compresores_1409 (tabla, fila_id, datos) VALUES ('revertido', '1', jsonb_build_object('at', NOW()));

SELECT id, codigo, bejerman_codigo, subrubro_codigo, activo, nombre FROM catalogo_repuestos
 WHERE id IN (SELECT fila_id::bigint FROM ops_bkp_20261126_compresores_1409 WHERE tabla = 'catalogo_repuestos') ORDER BY codigo;
