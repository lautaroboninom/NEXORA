-- Reversión de maestro_codigos_20261119_aplicar.sql.
-- Restaura desde ops_bkp_20261119_maestro las fichas, los renglones de presupuestos y cargas, los movimientos, los proveedores, las fotos
-- técnicas, los consumos, la solicitud 81, el stock, las partidas y las compras de Bejerman; borra las fichas nuevas y los
-- registros de repuestos_cambios; no baja «revision» (la vuelve a subir).
-- Se niega si alguna ficha nueva ya se usa, o si un consumo reasignado ya mandó un movimiento a Bejerman.
-- No toca Bejerman: los artículos 1514022 y 1514023 creados el 19/11/2026 (alta_bomba_vacio_prod.py) quedan allá; si se
-- revierte, las fichas 8701 y 2183 vuelven a 1421001/1420001 sin vínculo y esos artículos hay que resolverlos a mano.
-- También restaura el consumo 22 si se corrió maestro_codigos_20261119_consumo22.sql.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  r record;
  n integer;
  nuevas integer[];
BEGIN
  IF to_regclass('public.ops_bkp_20261119_maestro') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_maestro: no hay nada que revertir.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Maestro de códigos 19/11/2026%') <> 104 THEN
    RAISE EXCEPTION 'No están los 104 registros de la corrección en repuestos_cambios.';
  END IF;
  SELECT array_agg(id) INTO nuevas FROM catalogo_repuestos WHERE codigo IN ('1218009','1502010','1208042','1208056','MP-013','MP-015','MP-016','MP-042','PS-021','PS-050','PS-051','PM-003','SC-104');
  IF COALESCE(array_length(nuevas, 1), 0) <> 13 THEN
    RAISE EXCEPTION 'No están las 13 fichas nuevas: revertir a mano.';
  END IF;
  FOR r IN
    SELECT tc.relname AS tabla, a.attname AS columna
      FROM pg_constraint k
      JOIN pg_class tc ON tc.oid = k.conrelid
      JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY (k.conkey)
     WHERE k.contype = 'f' AND k.confrelid = 'catalogo_repuestos'::regclass AND array_length(k.conkey, 1) = 1
       AND tc.relname NOT IN ('repuestos_cambios', 'repuestos_stock_bejerman', 'repuestos_compras_historial', 'repuestos_partidas_bejerman',
                              'technical_intervention_items', 'repuestos_proveedores')
  LOOP
    EXECUTE format('SELECT COUNT(*) FROM %I WHERE %I = ANY($1)', r.tabla, r.columna) INTO n USING nuevas;
    IF n > 0 THEN
      RAISE EXCEPTION 'Una ficha nueva ya se usa en %.% (% filas): revertir a mano.', r.tabla, r.columna, n;
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = ANY (nuevas))
     OR EXISTS (SELECT 1 FROM technical_intervention_items t WHERE t.repuesto_id = ANY (nuevas)
                 AND t.id NOT IN (SELECT fila_id FROM ops_bkp_20261119_maestro WHERE tabla = 'technical_intervention_items'))
     OR EXISTS (SELECT 1 FROM repuestos_proveedores p WHERE p.repuesto_id = ANY (nuevas)
                 AND p.id NOT IN (SELECT fila_id FROM ops_bkp_20261119_maestro WHERE tabla = 'repuestos_proveedores')) THEN
    RAISE EXCEPTION 'Una ficha nueva ya tiene presupuestos, cargas o proveedores propios: revertir a mano.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o, jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d
              WHERE o.id IN (SELECT fila_id FROM ops_bkp_20261119_maestro WHERE tabla = 'repuestos_presupuesto_operaciones')
                AND d.value->>'status' IN ('sending','uncertain','confirmed')) THEN
    RAISE EXCEPTION 'Un consumo reasignado ya tiene un movimiento en Bejerman: revertir a mano.';
  END IF;
  -- Renglones movidos: siguen donde los dejó la corrección (si alguien los cambió después, no hay vuelta exacta).
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro b LEFT JOIN quote_items x ON x.id = b.fila_id
              WHERE b.tabla = 'quote_items' AND x.id IS NULL)
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro b LEFT JOIN technical_intervention_items x ON x.id = b.fila_id
              WHERE b.tabla = 'technical_intervention_items' AND x.id IS NULL)
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro b LEFT JOIN repuestos_movimientos x ON x.id = b.fila_id
              WHERE b.tabla = 'repuestos_movimientos' AND x.id IS NULL) THEN
    RAISE EXCEPTION 'Algún renglón movido ya no existe: revertir a mano.';
  END IF;
END
$$;

-- Renglones, movimientos, proveedores, solicitud, fotos técnicas y consumos.
UPDATE quote_items x SET repuesto_id = (b.datos->>'repuesto_id')::int, repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'quote_items' AND x.id = b.fila_id;
UPDATE technical_intervention_items x SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'technical_intervention_items' AND x.id = b.fila_id;
UPDATE repuestos_movimientos x SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'repuestos_movimientos' AND x.id = b.fila_id;
UPDATE repuestos_proveedores x SET repuesto_id = (b.datos->>'repuesto_id')::int, updated_at = (b.datos->>'updated_at')::timestamptz
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'repuestos_proveedores' AND x.id = b.fila_id;
UPDATE technical_catalog_requests x SET resolved_catalog_id = (b.datos->>'resolved_catalog_id')::int
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'technical_catalog_requests' AND x.id = b.fila_id;
UPDATE quotes x SET technical_snapshot = b.datos->'technical_snapshot'
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'quotes' AND x.id = b.fila_id;
UPDATE repuestos_presupuesto_operaciones x
   SET request_payload = b.datos->'request_payload', estado = b.datos->>'estado', last_error = b.datos->>'last_error',
       response_payload = b.datos->'response_payload', updated_at = NOW()
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'repuestos_presupuesto_operaciones' AND x.id = b.fila_id;
DELETE FROM repuestos_conciliaciones WHERE tipo = 'asignacion_operacion' AND detalle->>'nota' = 'Maestro de códigos 19/11/2026';
UPDATE technical_interventions SET revision = revision + 1
 WHERE ingreso_id IN (SELECT fila_id FROM ops_bkp_20261119_maestro WHERE tabla = 'technical_interventions');

-- Stock, partidas y compras de Bejerman: vuelven a las fichas de origen tal como estaban.
DELETE FROM repuestos_stock_bejerman WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1218009','1502010','1208042','1208056') AND bejerman_codigo = codigo);
DELETE FROM repuestos_partidas_bejerman WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1218009','1502010','1208042','1208056') AND bejerman_codigo = codigo);
INSERT INTO repuestos_stock_bejerman SELECT (jsonb_populate_record(NULL::repuestos_stock_bejerman, b.datos)).*
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'repuestos_stock_bejerman'
ON CONFLICT (repuesto_id, company_key, deposito, partida) DO UPDATE
   SET stock_real = EXCLUDED.stock_real, stock_comprometido = EXCLUDED.stock_comprometido, stock_disponible = EXCLUDED.stock_disponible,
       sincronizado_at = EXCLUDED.sincronizado_at, evidencia = EXCLUDED.evidencia;
INSERT INTO repuestos_partidas_bejerman SELECT (jsonb_populate_record(NULL::repuestos_partidas_bejerman, b.datos)).*
  FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'repuestos_partidas_bejerman'
ON CONFLICT (repuesto_id, deposito, partida) DO NOTHING;
UPDATE repuestos_compras_historial h SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_maestro b
 WHERE b.tabla = 'repuestos_compras_historial' AND h.company_key = b.datos->>'company_key' AND h.remote_company = b.datos->>'remote_company'
   AND h.remote_branch = b.datos->>'remote_branch' AND h.remote_document_id = (b.datos->>'remote_document_id')::bigint
   AND h.remote_line_id = (b.datos->>'remote_line_id')::bigint;

-- Las fichas nuevas se borran antes de restaurar los códigos viejos (el código es único).
CREATE TEMP TABLE maestro_nuevas ON COMMIT DROP AS SELECT id FROM catalogo_repuestos WHERE codigo IN ('1218009','1502010','1208042','1208056','MP-013','MP-015','MP-016','MP-042','PS-021','PS-050','PS-051','PM-003','SC-104');
DELETE FROM repuestos_cambios WHERE nota LIKE '%Maestro de códigos 19/11/2026%';
DELETE FROM catalogo_repuestos WHERE id IN (SELECT id FROM maestro_nuevas);
-- La barrera de producción de cada ficha la crea un disparador y no se borra con la ficha (no puede borrarse antes).
DELETE FROM production_component_guards WHERE order_id IS NULL AND repuesto_id IN (SELECT id FROM maestro_nuevas);

-- Fichas: valores anteriores.
UPDATE catalogo_repuestos c
   SET codigo = r.codigo, nombre = r.nombre, estado = r.estado, notas = r.notas, activo = r.activo, marca_fabricante = r.marca_fabricante,
       bejerman_codigo = r.bejerman_codigo, bejerman_descripcion = r.bejerman_descripcion,
       bejerman_controla_stock = r.bejerman_controla_stock, bejerman_controla_partida = r.bejerman_controla_partida,
       bejerman_factor_conversion = r.bejerman_factor_conversion, subrubro_codigo = r.subrubro_codigo,
       stock_on_hand = r.stock_on_hand, stock_min = r.stock_min, costo_moneda = r.costo_moneda, costo_usd = r.costo_usd, costo_neto = r.costo_neto,
       multiplicador = r.multiplicador, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).*
          FROM ops_bkp_20261119_maestro b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro b JOIN catalogo_repuestos c ON c.id = b.fila_id
              WHERE b.tabla = 'catalogo_repuestos' AND (c.codigo <> b.datos->>'codigo' OR c.nombre <> b.datos->>'nombre'
                    OR c.activo <> (b.datos->>'activo')::boolean OR c.bejerman_codigo IS DISTINCT FROM b.datos->>'bejerman_codigo'))
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro b JOIN quote_items x ON x.id = b.fila_id
              WHERE b.tabla = 'quote_items' AND x.repuesto_id <> (b.datos->>'repuesto_id')::int)
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro b JOIN technical_intervention_items x ON x.id = b.fila_id
              WHERE b.tabla = 'technical_intervention_items' AND x.repuesto_id <> (b.datos->>'repuesto_id')::int)
     OR (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id = 7899) <> 32
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 7899) <> 31
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo IN ('1218012','1502027','1208065','1514022','1517016')) THEN
    RAISE EXCEPTION 'Postcheck de la reversión: algo no volvió como estaba.';
  END IF;
END
$$;

DROP TABLE ops_bkp_20261119_maestro;

\echo '=== Fichas después de revertir ==='
SELECT id, codigo, LEFT(nombre, 55) AS nombre, bejerman_codigo AS bej, activo, costo_usd, multiplicador, stock_on_hand FROM catalogo_repuestos
 WHERE id IN (7,8,33,64,68,82,83,87,122,124,135,136,149,157,158,190,193,194,204,205,210,212,495,517,554,567,593,641,2113,2183,2193,2198,2200,2202,2217,3345,3579,3825,4177,4185,4306,7861,7863,7872,7892,7899,8210,8262,8380,8405,8698,8701,8913,8914,8915,8916,8920,9141,9250,9264,9267,9269,9271,9272,9275,9279,9280,9282,9288,9289,9290,9291,9294,9312,9320) ORDER BY codigo;
