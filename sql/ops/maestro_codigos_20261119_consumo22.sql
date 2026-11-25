-- Consumo bloqueado 22 (presupuesto 16094, OS 29915, MoviVac A-550): el renglón del labio de la bomba de vacío pasa al
-- artículo nuevo 1514022 de Bejerman (ficha 8701, antes 1421001), como lo haría «Resolver» en la pantalla. 19/11/2026.
-- El consumo sigue bloqueado por el SC-105 «CONJUNTO NEUMATICO MOVI VAC A-550», que no tiene artículo en Bejerman.
-- Sigue a maestro_codigos_20261119_aplicar.sql y al alta de 1514022 en Bejerman (alta_bomba_vacio_prod.py).
-- La fila original queda en ops_bkp_20261119_maestro: maestro_codigos_20261119_revertir.sql también la restaura.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261119_maestro') IS NULL THEN
    RAISE EXCEPTION 'Falta la corrección del maestro (maestro_codigos_20261119_aplicar.sql).';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_maestro WHERE tabla = 'repuestos_presupuesto_operaciones' AND fila_id = 22) THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8701 AND codigo = '1514022' AND bejerman_codigo = '1514022'
                   AND bejerman_controla_stock AND NOT bejerman_controla_partida) THEN
    RAISE EXCEPTION 'La ficha 8701 no está vinculada con el 1514022.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o
                  WHERE o.id = 22 AND o.quote_id = 16094 AND o.tipo = 'consumo' AND o.estado IN ('blocked','pending')
                    AND jsonb_array_length(o.request_payload->'items') = 4
                    AND o.request_payload->'items'->2->>'repuesto_id' = '8701' AND o.request_payload->'items'->2->>'codigo' = '1421001'
                    AND NOT EXISTS (SELECT 1 FROM jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d
                                     WHERE d.value->>'status' IN ('sending','uncertain','confirmed'))) THEN
    RAISE EXCEPTION 'El consumo 22 cambió.';
  END IF;
END
$$;

INSERT INTO ops_bkp_20261119_maestro
SELECT 'repuestos_presupuesto_operaciones', id, to_jsonb(o) FROM repuestos_presupuesto_operaciones o WHERE id = 22;

INSERT INTO repuestos_conciliaciones (tipo, detalle, created_by)
SELECT 'asignacion_operacion',
       jsonb_build_object('operacion_id', o.id, 'antes', o.request_payload,
                          'despues', jsonb_set(o.request_payload, '{items,2}', (o.request_payload->'items'->2) || jsonb_build_object(
                              'codigo', '1514022', 'vinculado', TRUE, 'controla_stock', TRUE, 'controla_partida', FALSE, 'partida', NULL)),
                          'nota', 'Maestro de códigos 19/11/2026'), NULL
  FROM repuestos_presupuesto_operaciones o WHERE o.id = 22;
UPDATE repuestos_presupuesto_operaciones o
   SET request_payload = jsonb_set(o.request_payload, '{items,2}', (o.request_payload->'items'->2) || jsonb_build_object(
           'codigo', '1514022', 'vinculado', TRUE, 'controla_stock', TRUE, 'controla_partida', FALSE, 'partida', NULL)),
       updated_at = NOW()
 WHERE o.id = 22;

SELECT id, estado, request_payload->'items'->2 AS renglon_labio FROM repuestos_presupuesto_operaciones WHERE id = 22;
