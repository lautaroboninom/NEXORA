-- Entrega de las ventas de octubre con RT emitido y de los alquileres que quedaron sin «Entregar» (16/11/2026).
-- Pedido del jefe: «las ventas con RT emitido lo más probable es que se hayan entregado: las de octubre sacalas,
-- las de noviembre dejalas. Los alquileres también se entregaron».
--
-- 3 ventas (OE-00701, OE-00715, OE-00725) quedan «entregado_pendiente_facturacion», igual que con el botón «Entregar»:
--    ningún RT está facturado en Bejerman y pasan a la cola de Cobranzas.
-- 4 alquileres (OE-00781, OE-00512, OE-00616, OE-00691) quedan «entregado_no_facturable».
-- La fecha de entrega es la del remito (o la de la orden, si no hay remito). No toca Bejerman.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cerrar_ventas_octubre_alquileres_20261116_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: cerrar_ventas_octubre_alquileres_20261116_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE cierre (
  order_number TEXT PRIMARY KEY, order_id TEXT NOT NULL, remito TEXT NOT NULL, fecha TIMESTAMPTZ NOT NULL,
  facturable BOOLEAN NOT NULL, nota TEXT NOT NULL, estado_actual TEXT NOT NULL, remito_actual TEXT NULL, factura_actual TEXT NULL
) ON COMMIT DROP;
INSERT INTO cierre VALUES
  ('OE-00701', 'do-2dbea867-0cbf-4ec8-baf3-a98840fa5032', 'RT R 00007-00000834', TIMESTAMPTZ '2026-11-06 12:00-03', TRUE, 'Venta de octubre que salió con el RT R 00007-00000834 de MG BIO del 06/11/2026; según el jefe ya se entregó. Queda pendiente de facturación para Cobranzas.', 'armado_pendiente_entrega', 'RT R 00007-00000834', NULL),
  ('OE-00715', 'do-2d54cdcb-de14-40e3-92e6-050fd6d95fcc', 'RT R 00004-00005620 / RT R 00004-00005621 / RT R 00004-00005623 / RT R 00004-00005624 / RT R 00004-00005625 / RT R 00004-00005626 / RT R 00004-00005627 / RT R 00004-00005628', TIMESTAMPTZ '2026-11-04 12:00-03', TRUE, 'Venta de octubre que salió con los ocho RT del 04/11/2026 (00004-00005620 a 00004-00005628); según el jefe ya se entregó. Queda pendiente de facturación para Cobranzas.', 'armado_pendiente_entrega', 'RT R 00004-00005620 / RT R 00004-00005621 / RT R 00004-00005623 / RT R 00004-00005624 / RT R 00004-00005625 / RT R 00004-00005626 / RT R 00004-00005627 / RT R 00004-00005628', NULL),
  ('OE-00725', 'do-3d15947c-ce55-4c56-b725-060766100170', 'RT R 00004-00005586', TIMESTAMPTZ '2026-10-30 12:00-03', TRUE, 'Venta de octubre que salió con el RT R 00004-00005586 del 30/10/2026; según el jefe ya se entregó. Queda pendiente de facturación para Cobranzas.', 'armado_pendiente_entrega', 'RT R 00004-00005586', NULL),
  ('OE-00781', 'do-21d6f568-98e1-453e-8764-468193ec63c2', 'RTA R 00004-00005676', TIMESTAMPTZ '2026-11-16 12:00-03', FALSE, 'Alquiler que salió con el RTA R 00004-00005676 del 16/11/2026; según el jefe ya se entregó.', 'armado_pendiente_entrega', 'RTA R 00004-00005676', NULL),
  ('OE-00512', 'do-727ff10f-f5ec-493a-857d-a5618b2d3b5a', 'RTA R 00001-00026483', TIMESTAMPTZ '2026-09-17 12:00-03', FALSE, 'Alquiler que salió con el RTA R 00001-00026483 del 17/09/2026, con el concentrador MZJ2P01265; la batería no figura en el remito. Según el jefe ya se entregó.', 'pendiente_armado', NULL, NULL),
  ('OE-00616', 'do-deccdb65-5c76-4ec4-9d8f-1987fe5b8138', 'RTA R 00004-00005430', TIMESTAMPTZ '2026-10-07 12:00-03', FALSE, 'Alquiler: los dos monitores salieron con el RTA R 00004-00005430 del 07/10/2026; el BPAP BMC G3 B30VT no figura en ningún remito. Según el jefe ya se entregó.', 'pendiente_armado', NULL, NULL),
  ('OE-00691', 'do-0c0f90d5-256b-4f42-92a4-1d41bf032d57', 'Sin remito en Bejerman', TIMESTAMPTZ '2026-10-26 12:00-03', FALSE, 'Alquiler que, según el jefe, ya se entregó; no hay RTA en Bejerman (la fecha es la de la orden).', 'pendiente_armado', NULL, NULL);

-- ============================================================================
-- Guardas: si algo cambió desde la foto del 16/11/2026, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM cierre c JOIN delivery_orders o ON o.id = c.order_id AND o.order_number = c.order_number
   WHERE o.status = c.estado_actual AND o.remito_number IS NOT DISTINCT FROM c.remito_actual
     AND o.invoice_number IS NOT DISTINCT FROM c.factura_actual;
  IF v <> 7 THEN RAISE EXCEPTION 'De las 7 órdenes, % siguen como en la foto', v; END IF;

  -- Las que tienen remito emitido desde NEXORA no pueden cambiar de número.
  SELECT COUNT(*) INTO v FROM cierre c
   WHERE c.remito_actual IS NOT NULL AND c.remito_actual <> c.remito;
  IF v <> 0 THEN RAISE EXCEPTION 'Hay % órdenes cuyo remito no coincide con el emitido', v; END IF;

  -- Ninguna tiene que estar marcada como no facturable si se manda a Cobranzas.
  SELECT COUNT(*) INTO v FROM cierre c JOIN delivery_order_events e ON e.order_id = c.order_id
   WHERE c.facturable AND e.event_type = 'delivery_order_not_billable';
  IF v <> 0 THEN RAISE EXCEPTION 'Hay % ventas marcadas como no facturables', v; END IF;
END $$;

-- ============================================================================
-- Órdenes entregadas
-- ============================================================================
\echo == Órdenes entregadas (esperado: UPDATE 7, INSERT 0 7) ==
UPDATE delivery_orders o
   SET status = CASE WHEN c.facturable THEN 'entregado_pendiente_facturacion' ELSE 'entregado_no_facturable' END,
       remito_number = c.remito,
       remito_location = COALESCE(o.remito_location, 'recepcion'),
       remito_location_updated_by = COALESCE(o.remito_location_updated_by, 2),
       remito_location_updated_at = COALESCE(o.remito_location_updated_at, c.fecha),
       prepared_by_user_id = COALESCE(o.prepared_by_user_id, 2),
       delivered_by_user_id = COALESCE(o.delivered_by_user_id, 2),
       prepared_at = COALESCE(o.prepared_at, c.fecha),
       delivered_at = LEAST(GREATEST(c.fecha, COALESCE(o.prepared_at, c.fecha)), CURRENT_TIMESTAMP)
  FROM cierre c
 WHERE o.id = c.order_id;
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT c.order_id, 2, 'delivery_order_delivered', 'Entrega regularizada el 16/11/2026. ' || c.nota,
       jsonb_build_object('remitoNumber', c.remito, 'regularizationId', 'ventas-octubre-alquileres-20261116')
  FROM cierre c;

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: órdenes y estado ==
SELECT c.order_number, o.delivery_type, o.status, o.remito_number,
       to_char(o.delivered_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'YYYY-MM-DD HH24:MI') entregada
  FROM cierre c JOIN delivery_orders o ON o.id = c.order_id ORDER BY 1;
\echo == Control: órdenes abiertas por tipo y estado ==
SELECT delivery_type, status, COUNT(*), MIN(order_date) FROM delivery_orders
 WHERE status NOT IN ('cancelado','entregado_no_facturable','facturado') GROUP BY 1, 2 ORDER BY 1, 2;
\echo == Control: mojibake (esperado: 0) ==
SELECT COUNT(*) FROM delivery_order_events
 WHERE metadata->>'regularizationId' = 'ventas-octubre-alquileres-20261116' AND note ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
