-- Compresores de Fabricación de vuelta al subrubro 1409 en NEXORA. 26/11/2026 (tarde).
-- La recodificación de la mañana (compresores_subrubros_20261126_aplicar.sql) pasó al 1510 «Compresores» tres
-- artículos del rubro 14 Fabricación. Son componentes de producción aunque se usen como repuesto, y el catálogo de
-- producción del Movi-Vac (api/service/data/movivac_catalog.json) busca el 1409059 y el 1409040 por su código de
-- Bejerman: vuelven al código y al subrubro que tenían.
--   ficha 9312: 1510019 → 1409059  Compresor MOVIVAC - Mod. WA70DCB12V (chino)
--   ficha 2182: 1510020 → 1409040  MINI COMPRESOR 12 V CONTROLS COMPANY
--   ficha 8475: 1510021 → 1409049  MINI COMPRESOR 220V CONTROLS COMPANY
-- Va DESPUÉS de devolver los mismos artículos en Bejerman (outputs/compresores_subrubros_20261126/
-- devolver_1409_aplicar_SBDASEP.sql y devolver_1409_aplicar_SBDAMGBI.sql), en el mismo rato.
--   1) La ficha vuelve a como estaba antes de la mañana (código, vínculo con Bejerman, subrubro, N° de parte y nota)
--      y suma una nota que explica por qué no va en «Compresores».
--   2) Sus renglones de presupuesto, fotos técnicas, historial de compras, ingresos de compra y componentes de órdenes
--      de producción vuelven al código anterior. Lo que se guarda por ficha (cargas, movimientos, stock) ya la sigue.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: compresores_fabricacion_1409_20261126_revertir.sql. Para deshacer también la recodificación de la
-- mañana, correr primero esa reversión y después compresores_subrubros_20261126_revertir.sql.
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

CREATE TEMP TABLE mvc_mapa (id bigint PRIMARY KEY, actual text NOT NULL UNIQUE, anterior text NOT NULL UNIQUE) ON COMMIT DROP;
INSERT INTO mvc_mapa (id, actual, anterior) VALUES
  (9312, '1510019', '1409059'),
  (2182, '1510020', '1409040'),
  (8475, '1510021', '1409049');

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261126_compresores_1409') IS NOT NULL THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó (existe ops_bkp_20261126_compresores_1409).';
  END IF;
  IF to_regclass('public.ops_bkp_20261126_compresores') IS NULL THEN
    RAISE EXCEPTION 'Falta el respaldo de la recodificación de la mañana (ops_bkp_20261126_compresores).';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261126_compresores WHERE tabla = 'revertido') THEN
    RAISE EXCEPTION 'La recodificación de la mañana ya se revirtió: no hay nada que devolver.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN mvc_mapa m ON m.id = c.id
       WHERE c.codigo = m.actual AND c.bejerman_codigo = m.actual AND c.subrubro_codigo = '1510') <> 3 THEN
    RAISE EXCEPTION 'Alguna ficha ya no tiene el código esperado: revisarla.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos c JOIN mvc_mapa m
               ON c.id <> m.id AND (UPPER(BTRIM(c.codigo)) = m.anterior OR UPPER(BTRIM(c.bejerman_codigo)) = m.anterior)) THEN
    RAISE EXCEPTION 'Algún código anterior ya lo usa otra ficha.';
  END IF;
  IF (SELECT COUNT(*) FROM ops_bkp_20261126_compresores k JOIN mvc_mapa m
        ON k.tabla = 'catalogo_repuestos' AND k.fila_id = m.id::text
       AND k.datos->>'codigo' = m.anterior AND k.datos->>'bejerman_codigo' = m.anterior
       AND COALESCE(k.datos->>'subrubro_codigo', '1409') = '1409') <> 3 THEN
    RAISE EXCEPTION 'El respaldo de la mañana no tiene las tres fichas como se esperaba.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_subrubros WHERE codigo = '1409') THEN
    RAISE EXCEPTION 'Falta el subrubro 1409.';
  END IF;
END
$$;

-- Respaldo
CREATE TABLE ops_bkp_20261126_compresores_1409 (tabla text NOT NULL, fila_id text NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261126_compresores_1409
SELECT 'catalogo_repuestos', c.id::text, to_jsonb(c) FROM catalogo_repuestos c WHERE c.id IN (SELECT id FROM mvc_mapa)
UNION ALL SELECT 'quote_items', t.id::text, to_jsonb(t) FROM quote_items t
           WHERE UPPER(BTRIM(t.repuesto_codigo)) IN (SELECT actual FROM mvc_mapa)
UNION ALL SELECT 'quotes', q.id::text, jsonb_build_object('id', q.id, 'technical_snapshot', q.technical_snapshot) FROM quotes q
           WHERE jsonb_typeof(q.technical_snapshot->'items') = 'array'
             AND EXISTS (SELECT 1 FROM jsonb_array_elements(q.technical_snapshot->'items') e
                          WHERE UPPER(BTRIM(e->>'codigo')) IN (SELECT actual FROM mvc_mapa))
UNION ALL SELECT 'repuestos_compras_historial', concat_ws('|', t.company_key, t.remote_company, t.remote_branch, t.remote_document_id, t.remote_line_id),
                 jsonb_build_object('article_code', t.article_code, 'repuesto_id', t.repuesto_id)
            FROM repuestos_compras_historial t JOIN mvc_mapa m ON UPPER(TRIM(t.article_code)) = m.actual
UNION ALL SELECT 'bejerman_purchase_entry_lines', t.id::text, to_jsonb(t) FROM bejerman_purchase_entry_lines t
            JOIN mvc_mapa m ON UPPER(TRIM(t.article_code)) = m.actual
UNION ALL SELECT 'production_order_components', t.id::text, to_jsonb(t) FROM production_order_components t
            JOIN mvc_mapa m ON UPPER(BTRIM(t.codigo)) = m.actual;

-- 1) Fichas: como estaban antes de la mañana
UPDATE catalogo_repuestos c
   SET codigo = m.anterior, bejerman_codigo = m.anterior, subrubro_codigo = '1409',
       nro_parte = CASE WHEN c.nro_parte = m.anterior AND COALESCE(BTRIM(b.nro_parte), '') = '' THEN b.nro_parte ELSE c.nro_parte END,
       notas = CASE WHEN c.notas = (CASE WHEN COALESCE(BTRIM(b.notas), '') = '' THEN '' ELSE b.notas || ' ' END)
                                   || 'Código cambiado de ' || m.anterior || ' a ' || m.actual || ' el 26/11/2026: el subrubro 1510 es «Compresores» '
                                   || '(compresores enteros) y el 1514, «Partes de compresor».'
                    THEN b.notas ELSE c.notas END,
       updated_at = NOW()
  FROM mvc_mapa m
  JOIN ops_bkp_20261126_compresores k ON k.tabla = 'catalogo_repuestos' AND k.fila_id = m.id::text
 CROSS JOIN LATERAL jsonb_populate_record(NULL::catalogo_repuestos, k.datos) b
 WHERE c.id = m.id;
UPDATE catalogo_repuestos c
   SET notas = CASE WHEN COALESCE(BTRIM(c.notas), '') = '' THEN '' ELSE c.notas || ' ' END
               || 'Componente de producción (rubro 14 Fabricación): queda en el subrubro 1409 aunque se use como '
               || 'repuesto. El 26/11/2026 pasó unas horas como ' || m.actual || ' y volvió a este código con su historia.',
       updated_at = NOW()
  FROM mvc_mapa m
 WHERE c.id = m.id;

-- 2) Renglones y fotos con el código
UPDATE quote_items qi SET repuesto_codigo = m.anterior
  FROM mvc_mapa m WHERE UPPER(BTRIM(qi.repuesto_codigo)) = m.actual;
UPDATE quotes q SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
       (SELECT jsonb_agg(CASE WHEN m.id IS NOT NULL THEN x.e || jsonb_build_object('codigo', m.anterior) ELSE x.e END ORDER BY x.ord)
          FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, ord)
          LEFT JOIN mvc_mapa m ON UPPER(BTRIM(x.e->>'codigo')) = m.actual))
 WHERE q.id IN (SELECT fila_id::bigint FROM ops_bkp_20261126_compresores_1409 WHERE tabla = 'quotes');
UPDATE repuestos_compras_historial t SET article_code = m.anterior, repuesto_id = m.id
  FROM mvc_mapa m WHERE UPPER(TRIM(t.article_code)) = m.actual;
UPDATE bejerman_purchase_entry_lines t SET article_code = m.anterior, updated_at = NOW()
  FROM mvc_mapa m WHERE UPPER(TRIM(t.article_code)) = m.actual;
UPDATE production_order_components t SET codigo = m.anterior
  FROM mvc_mapa m WHERE UPPER(BTRIM(t.codigo)) = m.actual;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota)
SELECT m.id, m.anterior, 'recodificacion',
       'Código devuelto de ' || m.actual || ' a ' || m.anterior || ' (subrubro 1409, rubro 14 Fabricación), con su historia en Bejerman: '
       || 'es un componente de producción. Fabricación 1409 26/11/2026'
  FROM mvc_mapa m;

-- Postcontrol
DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN mvc_mapa m ON m.id = c.id
       WHERE c.codigo = m.anterior AND c.bejerman_codigo = m.anterior AND c.subrubro_codigo = '1409') <> 3 THEN
    RAISE EXCEPTION 'Postcontrol: alguna ficha no volvió a su código.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items qi JOIN mvc_mapa m ON UPPER(BTRIM(qi.repuesto_codigo)) = m.actual)
     OR EXISTS (SELECT 1 FROM repuestos_compras_historial t JOIN mvc_mapa m ON UPPER(TRIM(t.article_code)) = m.actual)
     OR EXISTS (SELECT 1 FROM bejerman_purchase_entry_lines t JOIN mvc_mapa m ON UPPER(TRIM(t.article_code)) = m.actual)
     OR EXISTS (SELECT 1 FROM production_order_components t JOIN mvc_mapa m ON UPPER(BTRIM(t.codigo)) = m.actual)
     OR EXISTS (SELECT 1 FROM quotes q JOIN ops_bkp_20261126_compresores_1409 k ON k.tabla = 'quotes' AND q.id = k.fila_id::bigint
                 CROSS JOIN LATERAL jsonb_array_elements(q.technical_snapshot->'items') e
                 JOIN mvc_mapa m ON UPPER(BTRIM(e->>'codigo')) = m.actual) THEN
    RAISE EXCEPTION 'Postcontrol: quedaron referencias a los códigos de la mañana.';
  END IF;
END
$$;

SELECT c.id, m.actual AS codigo_de_la_manana, c.codigo, c.bejerman_codigo, c.subrubro_codigo, c.activo, c.nro_parte, c.nombre
  FROM catalogo_repuestos c JOIN mvc_mapa m ON m.id = c.id ORDER BY c.codigo;
SELECT tabla, COUNT(*) AS filas_respaldadas FROM ops_bkp_20261126_compresores_1409 GROUP BY tabla ORDER BY tabla;
