-- Compresores y partes de compresor: códigos nuevos en NEXORA. 26/11/2026.
-- Pedido: el subrubro 1510 queda para los compresores enteros («Compresores») y el 1514 para las piezas y los kits
-- («Partes de compresor»), con ajuste histórico. Va DESPUÉS de recodificar los mismos artículos en Bejerman
-- (outputs/compresores_subrubros_20261126/aplicar_SBDASEP.sql y aplicar_SBDAMGBI.sql), en el mismo rato:
-- si no, la sincronización de stock no encuentra los códigos.
--   1) 17 fichas toman el código nuevo (código, vínculo con Bejerman y subrubro); el código anterior queda en
--      «N° de parte» si estaba vacío y en la nota.
--   2) Sus renglones de presupuesto, la foto técnica de los presupuestos, el historial de compras y los renglones
--      de ingresos de compra pasan al código nuevo. Lo que se guarda por ficha (cargas, movimientos, stock) ya la sigue.
--   3) La ficha local 1510007 «COMPRESOR KONSUNG KSOC-5» (sin artículo en Bejerman) duplica al compresor KSOC-5 de
--      Bejerman: sus presupuestos, cargas y movimientos pasan a esa ficha y se da de baja. Sus 2 de stock local se
--      resuelven en el conteo.
--   4) Los subrubros se ven con el nombre nuevo sin esperar la sincronización del catálogo.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: compresores_subrubros_20261126_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

CREATE TEMP TABLE cmp_mapa (id bigint PRIMARY KEY, viejo text NOT NULL UNIQUE, nuevo text NOT NULL UNIQUE, sub text NOT NULL) ON COMMIT DROP;
INSERT INTO cmp_mapa (id, viejo, nuevo, sub) VALUES
  -- 1510010 no se usa: desde el 25/11 es la ficha usada local «Compresor everflo» (id 9424).
  (567,  '1514001', '1510011', '1510'),
  (9248, '1514008', '1510012', '1510'),
  (9249, '1514009', '1510013', '1510'),
  (9250, '1514010', '1510014', '1510'),
  (9251, '1514011', '1510015', '1510'),
  (9252, '1514012', '1510016', '1510'),
  (9253, '1514013', '1510017', '1510'),
  (9140, '1514017', '1510018', '1510'),
  (9312, '1409059', '1510019', '1510'),
  (2182, '1409040', '1510020', '1510'),
  (8475, '1409049', '1510021', '1510'),
  (593,  '1510002', '1514030', '1514'),
  (649,  '1510003', '1514031', '1514'),
  (8917, '1510005', '1514032', '1514'),
  (8918, '1510006', '1514033', '1514'),
  (9158, '1510008', '1514034', '1514'),
  (8919, '1510009', '1514035', '1514');

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261126_compresores') IS NOT NULL THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó (existe ops_bkp_20261126_compresores).';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN cmp_mapa m ON m.id = c.id
       WHERE c.codigo = m.viejo AND c.bejerman_codigo = m.viejo) <> 17 THEN
    RAISE EXCEPTION 'Alguna ficha ya no tiene el código esperado: revisarla.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos c JOIN cmp_mapa m ON UPPER(c.codigo) = m.nuevo OR UPPER(c.bejerman_codigo) = m.nuevo) THEN
    RAISE EXCEPTION 'Algún código nuevo ya está usado en el catálogo.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9156 AND codigo = '1510007' AND bejerman_codigo IS NULL
                   AND nombre = 'COMPRESOR KONSUNG KSOC-5') THEN
    RAISE EXCEPTION 'La ficha local 1510007 cambió: revisarla.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_subrubros WHERE codigo = '1510') OR NOT EXISTS (SELECT 1 FROM repuestos_subrubros WHERE codigo = '1514') THEN
    RAISE EXCEPTION 'Faltan los subrubros 1510 o 1514.';
  END IF;
END
$$;

-- Respaldo
CREATE TABLE ops_bkp_20261126_compresores (tabla text NOT NULL, fila_id text NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261126_compresores
SELECT 'catalogo_repuestos', c.id::text, to_jsonb(c) FROM catalogo_repuestos c WHERE c.id IN (SELECT id FROM cmp_mapa) OR c.id = 9156
UNION ALL SELECT 'quote_items', t.id::text, to_jsonb(t) FROM quote_items t WHERE t.repuesto_id IN (SELECT id FROM cmp_mapa) OR t.repuesto_id = 9156
UNION ALL SELECT 'quotes', q.id::text, jsonb_build_object('id', q.id, 'technical_snapshot', q.technical_snapshot) FROM quotes q
           WHERE jsonb_typeof(q.technical_snapshot->'items') = 'array'
             AND EXISTS (SELECT 1 FROM jsonb_array_elements(q.technical_snapshot->'items') e
                          WHERE e->>'repuesto_id' IN (SELECT id::text FROM cmp_mapa UNION SELECT '9156'))
UNION ALL SELECT 'technical_intervention_items', t.id::text, to_jsonb(t) FROM technical_intervention_items t WHERE t.repuesto_id = 9156
UNION ALL SELECT 'repuestos_movimientos', t.id::text, to_jsonb(t) FROM repuestos_movimientos t WHERE t.repuesto_id = 9156
UNION ALL SELECT 'repuestos_compras_historial', concat_ws('|', t.company_key, t.remote_company, t.remote_branch, t.remote_document_id, t.remote_line_id),
                 jsonb_build_object('article_code', t.article_code, 'repuesto_id', t.repuesto_id)
            FROM repuestos_compras_historial t JOIN cmp_mapa m ON UPPER(TRIM(t.article_code)) = m.viejo
UNION ALL SELECT 'bejerman_purchase_entry_lines', t.id::text, to_jsonb(t) FROM bejerman_purchase_entry_lines t JOIN cmp_mapa m ON UPPER(TRIM(t.article_code)) = m.viejo
UNION ALL SELECT 'repuestos_subrubros', s.codigo, to_jsonb(s) FROM repuestos_subrubros s WHERE s.codigo IN ('1510', '1514');

-- 1) Fichas
UPDATE catalogo_repuestos c
   SET codigo = m.nuevo, bejerman_codigo = m.nuevo, subrubro_codigo = m.sub,
       nro_parte = CASE WHEN COALESCE(BTRIM(c.nro_parte), '') = '' THEN m.viejo ELSE c.nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(c.notas), '') = '' THEN '' ELSE c.notas || ' ' END
               || 'Código cambiado de ' || m.viejo || ' a ' || m.nuevo || ' el 26/11/2026: el subrubro 1510 es «Compresores» '
               || '(compresores enteros) y el 1514, «Partes de compresor».',
       updated_at = NOW()
  FROM cmp_mapa m
 WHERE c.id = m.id;

-- 3) Ficha local 1510007: su historia pasa al compresor KSOC-5 de Bejerman (9248)
UPDATE quote_items SET repuesto_id = 9248 WHERE repuesto_id = 9156;
UPDATE technical_intervention_items SET repuesto_id = 9248 WHERE repuesto_id = 9156;
UPDATE repuestos_movimientos SET repuesto_id = 9248 WHERE repuesto_id = 9156;
UPDATE catalogo_repuestos SET estado = (SELECT estado FROM catalogo_repuestos WHERE id = 9156), updated_at = NOW()
 WHERE id = 9248 AND COALESCE(BTRIM(estado), '') = '';
UPDATE catalogo_repuestos
   SET activo = FALSE,
       notas = CASE WHEN COALESCE(BTRIM(notas), '') = '' THEN '' ELSE notas || ' ' END
               || 'Duplicada del compresor KSOC-5 de Bejerman (1510012, antes 1514008). Dada de baja el 26/11/2026: sus presupuestos, '
               || 'cargas y movimientos pasaron a esa ficha. Su stock local se resuelve en el conteo.',
       updated_at = NOW()
 WHERE id = 9156;

-- 2) Renglones y fotos con el código
UPDATE quote_items qi SET repuesto_codigo = c.codigo
  FROM catalogo_repuestos c
 WHERE c.id = qi.repuesto_id AND qi.repuesto_id IN (SELECT id FROM cmp_mapa)
   AND qi.repuesto_codigo IS DISTINCT FROM c.codigo;
UPDATE quotes q SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
       (SELECT jsonb_agg(CASE
                 WHEN e->>'repuesto_id' = '9156' THEN e || jsonb_build_object('repuesto_id', 9248, 'codigo', '1510012')
                 WHEN m.id IS NOT NULL AND e ? 'codigo' THEN e || jsonb_build_object('codigo', m.nuevo)
                 ELSE e END ORDER BY x.ord)
          FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, ord)
          LEFT JOIN cmp_mapa m ON m.id::text = x.e->>'repuesto_id'))
 WHERE q.id IN (SELECT fila_id::bigint FROM ops_bkp_20261126_compresores WHERE tabla = 'quotes');
UPDATE repuestos_compras_historial t SET article_code = m.nuevo, repuesto_id = m.id
  FROM cmp_mapa m WHERE UPPER(TRIM(t.article_code)) = m.viejo;
UPDATE bejerman_purchase_entry_lines t SET article_code = m.nuevo, updated_at = NOW()
  FROM cmp_mapa m WHERE UPPER(TRIM(t.article_code)) = m.viejo;

-- 4) Subrubros
UPDATE repuestos_subrubros SET nombre = 'Compresores', updated_at = NOW() WHERE codigo = '1510';
UPDATE repuestos_subrubros SET nombre = 'Partes de compresor', updated_at = NOW() WHERE codigo = '1514';

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota)
SELECT m.id, m.nuevo, 'recodificacion',
       'Código actualizado de ' || m.viejo || ' a ' || m.nuevo || ' (subrubro ' || m.sub || ' «'
       || CASE m.sub WHEN '1510' THEN 'Compresores' ELSE 'Partes de compresor' END || '»), con su historia en Bejerman. Compresores 26/11/2026'
  FROM cmp_mapa m
UNION ALL
SELECT 9156, '1510007', 'baja', 'Duplicada del compresor KSOC-5 de Bejerman (id 9248, 1510012). Compresores 26/11/2026';

-- Postcontrol
DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN cmp_mapa m ON m.id = c.id
       WHERE c.codigo = m.nuevo AND c.bejerman_codigo = m.nuevo AND c.subrubro_codigo = m.sub) <> 17 THEN
    RAISE EXCEPTION 'Postcontrol: alguna ficha no quedó con el código nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items qi JOIN cmp_mapa m ON m.id = qi.repuesto_id WHERE qi.repuesto_codigo = m.viejo)
     OR EXISTS (SELECT 1 FROM repuestos_compras_historial t JOIN cmp_mapa m ON UPPER(TRIM(t.article_code)) = m.viejo)
     OR EXISTS (SELECT 1 FROM bejerman_purchase_entry_lines t JOIN cmp_mapa m ON UPPER(TRIM(t.article_code)) = m.viejo)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 9156)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 9156)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 9156) THEN
    RAISE EXCEPTION 'Postcontrol: quedaron referencias a los códigos viejos.';
  END IF;
END
$$;

SELECT c.id, m.viejo, c.codigo, c.subrubro_codigo, c.activo, c.nombre
  FROM catalogo_repuestos c JOIN cmp_mapa m ON m.id = c.id ORDER BY c.codigo;
SELECT codigo, nombre FROM repuestos_subrubros WHERE codigo IN ('1510', '1514') ORDER BY codigo;
