-- Cancela las órdenes de entrega importadas del portal viejo que seguían abiertas (16/11/2026).
-- Pedido del jefe: el portal no se usa para nada y sus órdenes no tienen que aparecer en Órdenes de entrega.
--
-- Son 29 liberaciones de reparación (OES-…) que el portal registró entre el 15/04/2025 y el 26/05/2026 y que se
-- importaron a NEXORA el 01/06 y el 09/06/2026. Ninguna está enlazada a su OS (la OS sólo figura en el texto
-- del pedido) y todas esas OS siguen «liberado»: las OS no se tocan y siguen a la vista en Liberados. Si un
-- equipo se entrega, NEXORA arma su propia orden de entrega, como con cualquier liberación.
-- No toca Bejerman. Las órdenes del portal ya cerradas (historial) quedan como están.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cancelar_ordenes_portal_20261116_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: cancelar_ordenes_portal_20261116_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE portal_abiertas ON COMMIT DROP AS
SELECT o.id, o.order_number
  FROM delivery_orders o
 WHERE o.source_system = 'portal'
   AND o.status NOT IN ('cancelado', 'entregado_no_facturable', 'facturado');

DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM portal_abiertas;
  IF v <> 29 THEN RAISE EXCEPTION 'Se esperaban 29 órdenes del portal abiertas y hay %', v; END IF;

  SELECT COUNT(*) INTO v FROM delivery_orders o JOIN portal_abiertas p ON p.id = o.id
   WHERE o.delivery_type = 'service_release' AND o.status = 'armado_pendiente_entrega'
     AND COALESCE(o.remito_number, '') = '' AND o.bejerman_remito_group_id IS NULL
     AND o.cancelled_at IS NULL AND o.cancelled_by_user_id IS NULL;
  IF v <> 29 THEN RAISE EXCEPTION 'No todas las órdenes del portal están como en el relevamiento (% de 29)', v; END IF;
END $$;

\echo == Órdenes del portal -> cancelado (esperado: UPDATE 29, INSERT 0 29) ==
UPDATE delivery_orders o
   SET status = 'cancelado', cancelled_by_user_id = 2, cancelled_at = CURRENT_TIMESTAMP
  FROM portal_abiertas p
 WHERE o.id = p.id;
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT p.id, 2, 'delivery_order_cancelled',
       'Cancelada el 16/11/2026: orden importada del portal viejo, que no se usa. La OS sigue liberada; si el '
       || 'equipo se entrega, NEXORA arma su propia orden de entrega.',
       jsonb_build_object('regularizationId', 'portal-cancelado-20261116')
  FROM portal_abiertas p;

\echo == Control: órdenes del portal abiertas (esperado: 0) ==
SELECT COUNT(*) FROM delivery_orders
 WHERE source_system = 'portal' AND status NOT IN ('cancelado', 'entregado_no_facturable', 'facturado');
\echo == Control: mojibake (esperado: 0) ==
SELECT COUNT(*) FROM delivery_order_events
 WHERE metadata->>'regularizationId' = 'portal-cancelado-20261116' AND note ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
