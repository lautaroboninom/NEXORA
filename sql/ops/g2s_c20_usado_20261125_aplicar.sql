-- Placa de control G2S C20 usada: 1502018 → 1502034. 25/11/2026.
--   La placa salió sin uso de un equipo nuevo y no lleva stock en Bejerman: queda como repuesto usado.
--   El 1502018 (libre en SBDASEP y SBDAMGBI) se reserva para el alta en Bejerman de la placa nueva que se compre.
--   El 1502034 está libre en NEXORA, SEPID y MG BIO (verificado el 25/11).
--   El renglón del presupuesto 16128 (OS 29966) y su foto técnica siguen a la misma ficha y muestran el código nuevo.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off
SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261125_g2s_c20_usado') IS NOT NULL THEN RAISE EXCEPTION 'Ya se aplicó.'; END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9385 AND codigo = '1502018' AND tipo_articulo = 'usado'
                   AND bejerman_codigo IS NULL AND nro_parte = '61210582') THEN
    RAISE EXCEPTION 'La ficha 9385 cambió.'; END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = '1502034' OR bejerman_codigo = '1502034')
     OR EXISTS (SELECT 1 FROM repuestos_altas_bejerman WHERE codigo IN ('1502034', '1502018')) THEN
    RAISE EXCEPTION 'El 1502034 ya está usado o hay un alta en curso.'; END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE repuesto_id = 9385 OR repuesto_codigo = '1502018') <> 1
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 4956 AND repuesto_id = 9385 AND repuesto_codigo = '1502018')
     OR (SELECT COUNT(*) FROM quotes WHERE technical_snapshot::text LIKE '%1502018%') <> 1
     OR NOT EXISTS (SELECT 1 FROM quotes WHERE id = 16128 AND technical_snapshot::text LIKE '%1502018%') THEN
    RAISE EXCEPTION 'Cambiaron los presupuestos que usan la ficha.'; END IF;
END $$;

CREATE TABLE ops_bkp_20261125_g2s_c20_usado (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261125_g2s_c20_usado
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id = 9385
UNION ALL SELECT 'quote_items', id, to_jsonb(t) FROM quote_items t WHERE id = 4956
UNION ALL SELECT 'quotes', id, jsonb_build_object('id', id, 'technical_snapshot', technical_snapshot) FROM quotes WHERE id = 16128;

UPDATE catalogo_repuestos
   SET codigo = '1502034',
       notas = COALESCE(NULLIF(BTRIM(notas), '') || E'\n', '')
               || '25/11/2026: placa sin uso, extraída de un equipo nuevo. Se cataloga como usada porque no entró por compra '
               || 'y no lleva stock en Bejerman. Código cambiado de 1502018 a 1502034; el 1502018 queda reservado para la placa nueva que se compre.',
       updated_at = NOW()
 WHERE id = 9385;
UPDATE quote_items SET repuesto_codigo = '1502034' WHERE id = 4956;
UPDATE quotes qq SET technical_snapshot = jsonb_set(qq.technical_snapshot, '{items}',
       (SELECT jsonb_agg(CASE WHEN e->>'repuesto_id' = '9385'
                              THEN e || '{"codigo": "1502034", "tipo_articulo": "usado"}'::jsonb ELSE e END ORDER BY x.ord)
          FROM jsonb_array_elements(qq.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE qq.id = 16128 AND jsonb_typeof(qq.technical_snapshot->'items') = 'array';

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota) VALUES
  (9385, '1502034', 'recodificacion',
   'Código actualizado de 1502018 a 1502034: placa usada (sin uso, extraída de un equipo nuevo). El 1502018 se reserva para la placa nueva en Bejerman. 25/11/2026');

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = '1502018')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9385 AND codigo = '1502034' AND tipo_articulo = 'usado')
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_codigo = '1502018')
     OR EXISTS (SELECT 1 FROM quotes WHERE technical_snapshot::text LIKE '%"1502018"%') THEN
    RAISE EXCEPTION 'Postcheck: quedó algo con 1502018.'; END IF;
END $$;
SELECT id, codigo, nombre, tipo_articulo, notas FROM catalogo_repuestos WHERE id = 9385;
SELECT id, quote_id, repuesto_codigo FROM quote_items WHERE id = 4956;
