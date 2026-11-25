-- Códigos con un solo formato (subrubro + 3 dígitos). 24/11/2026. Pedido del jefe: «este tipo de código no puede aparecer más».
--   Usados con códigos raros pasan a códigos libres en NEXORA, SEPID y MG BIO: NX-2E4621037379 → 1524003 (carcasa G2S, junto a las
--   otras carcasas usadas), NX-847A52240360 → 1502032 (placa aspirador Konsung 9E), U1208049 → 1208069 (filtro MINI usado).
--   Sus renglones de presupuesto y la foto técnica del 16110 muestran el código nuevo.
--   Se borran dos duplicados inactivos y sin uso: 9321 NX-4D8B81D31F5D «TRANSISTOR BC 549» (la pieza es 1403004/1403014) y
--   8162 R12116 «Bisagra portillo PC-307» (unificada el 19/11 con BI001, que guarda R12116 como N° de parte).
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off
SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261124_codigos') IS NOT NULL THEN RAISE EXCEPTION 'Ya se aplicó.'; END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES (9323,'NX-2E4621037379'),(9322,'NX-847A52240360'),(9353,'U1208049'),(9321,'NX-4D8B81D31F5D'),(8162,'R12116')) v(id,cod)
        ON v.id = c.id AND c.codigo = v.cod) <> 5 THEN RAISE EXCEPTION 'Alguna ficha cambió.'; END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo IN ('1524003','1502032','1208069') OR bejerman_codigo IN ('1524003','1502032','1208069')) THEN
    RAISE EXCEPTION 'Algún código nuevo ya está usado.'; END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (9321, 8162) AND activo)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id IN (9321, 8162))
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id IN (9321, 8162))
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id IN (9321, 8162))
     OR EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (9321, 8162))
     OR EXISTS (SELECT 1 FROM repuestos_proveedores WHERE repuesto_id IN (9321, 8162)) THEN
    RAISE EXCEPTION 'Los duplicados a borrar tienen uso.'; END IF;
END $$;

CREATE TABLE ops_bkp_20261124_codigos (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261124_codigos
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id IN (9323, 9322, 9353, 9321, 8162, 9259)
UNION ALL SELECT 'quote_items', id, to_jsonb(t) FROM quote_items t WHERE repuesto_id IN (9323, 9322, 9353)
UNION ALL SELECT 'quotes', id, jsonb_build_object('id', id, 'technical_snapshot', technical_snapshot) FROM quotes WHERE id = 16110
UNION ALL SELECT 'repuestos_cambios', id, to_jsonb(t) FROM repuestos_cambios t WHERE repuesto_id IN (9321, 8162);

UPDATE catalogo_repuestos c SET codigo = v.nuevo, subrubro_codigo = v.sub,
       nro_parte = CASE WHEN COALESCE(BTRIM(c.nro_parte),'') = '' THEN v.viejo ELSE c.nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(c.notas),'') = '' THEN '' ELSE c.notas || ' ' END || 'Código cambiado de ' || v.viejo || ' a ' || v.nuevo || ' el 24/11/2026: todos los códigos con el formato subrubro + 3 dígitos.',
       updated_at = NOW()
  FROM (VALUES (9323,'NX-2E4621037379','1524003','1524'),(9322,'NX-847A52240360','1502032','1502'),(9353,'U1208049','1208069','1208')) v(id, viejo, nuevo, sub)
 WHERE c.id = v.id;
UPDATE quote_items qi SET repuesto_codigo = c.codigo FROM catalogo_repuestos c WHERE c.id = qi.repuesto_id AND qi.repuesto_id IN (9323, 9322, 9353);
UPDATE quotes qq SET technical_snapshot = jsonb_set(qq.technical_snapshot, '{items}',
       (SELECT jsonb_agg(CASE WHEN e->>'repuesto_id' = '9353' THEN e || '{"codigo": "1208069"}'::jsonb ELSE e END ORDER BY x.ord)
          FROM jsonb_array_elements(qq.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE qq.id = 16110 AND jsonb_typeof(qq.technical_snapshot->'items') = 'array';
UPDATE catalogo_repuestos SET nro_parte = 'R12116', updated_at = NOW() WHERE id = 9259 AND COALESCE(BTRIM(nro_parte),'') = '';

DELETE FROM catalogo_repuestos WHERE id IN (9321, 8162);
DELETE FROM production_component_guards WHERE order_id IS NULL AND repuesto_id IN (9321, 8162);

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota) VALUES
  (9323, '1524003', 'recodificacion', 'Código actualizado de NX-2E4621037379 a 1524003 (un solo formato). Códigos con formato 24/11/2026'),
  (9322, '1502032', 'recodificacion', 'Código actualizado de NX-847A52240360 a 1502032 (un solo formato). Códigos con formato 24/11/2026'),
  (9353, '1208069', 'recodificacion', 'Código actualizado de U1208049 a 1208069 (un solo formato). Códigos con formato 24/11/2026'),
  (9259, 'BI001', 'renombre', 'Se borró la ficha duplicada R12116 (id 8162); su número de parte queda en esta ficha. Códigos con formato 24/11/2026');

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo !~ '^[0-9]{7}$' AND codigo !~ '^[A-Z]{2}-[0-9]{3}$'
              AND NOT (bejerman_codigo IS NOT NULL AND UPPER(codigo) = UPPER(bejerman_codigo)))
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_codigo IN ('NX-2E4621037379','NX-847A52240360','U1208049')) THEN
    RAISE EXCEPTION 'Postcheck: quedan códigos con otro formato.'; END IF;
END $$;
SELECT id, codigo, nombre, tipo_articulo FROM catalogo_repuestos WHERE id IN (9323, 9322, 9353) ORDER BY id;
