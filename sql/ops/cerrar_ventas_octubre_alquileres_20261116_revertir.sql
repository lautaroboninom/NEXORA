-- Deshace cerrar_ventas_octubre_alquileres_20261116_aplicar.sql: vuelve las órdenes a la foto del 16/11/2026 y
-- borra los eventos que agregó ese script. Si Cobranzas ya facturó alguna de las ventas, no se revierte nada.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cerrar_ventas_octubre_alquileres_20261116_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(DISTINCT order_id) INTO v FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ventas-octubre-alquileres-20261116';
  IF v <> 7 THEN RAISE EXCEPTION 'Se esperaban 7 órdenes regularizadas y hay %', v; END IF;
  SELECT COUNT(*) INTO v FROM delivery_orders
   WHERE id IN (SELECT order_id FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ventas-octubre-alquileres-20261116')
     AND status NOT IN ('entregado_pendiente_facturacion', 'entregado_no_facturable');
  IF v <> 0 THEN RAISE EXCEPTION '% órdenes cambiaron de estado después del cierre (¿facturadas?)', v; END IF;
END $$;

UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = 'RT R 00007-00000834', remito_location = 'recepcion', remito_location_updated_by = 1152, remito_location_updated_at = TIMESTAMPTZ '2026-11-06 10:48:03.272325-03', prepared_by_user_id = 1152, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-11-06 10:48:03.272325-03', delivered_at = NULL WHERE id = 'do-2dbea867-0cbf-4ec8-baf3-a98840fa5032';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = 'RT R 00004-00005620 / RT R 00004-00005621 / RT R 00004-00005623 / RT R 00004-00005624 / RT R 00004-00005625 / RT R 00004-00005626 / RT R 00004-00005627 / RT R 00004-00005628', remito_location = 'recepcion', remito_location_updated_by = 1002, remito_location_updated_at = TIMESTAMPTZ '2026-11-04 15:24:51.371313-03', prepared_by_user_id = 1002, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-11-04 15:24:51.371313-03', delivered_at = NULL WHERE id = 'do-2d54cdcb-de14-40e3-92e6-050fd6d95fcc';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = 'RT R 00004-00005586', remito_location = 'recepcion', remito_location_updated_by = 1003, remito_location_updated_at = TIMESTAMPTZ '2026-10-30 12:20:19.968719-03', prepared_by_user_id = 1003, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-10-30 12:20:19.968719-03', delivered_at = NULL WHERE id = 'do-3d15947c-ce55-4c56-b725-060766100170';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = 'RTA R 00004-00005676', remito_location = 'recepcion', remito_location_updated_by = 1003, remito_location_updated_at = TIMESTAMPTZ '2026-11-16 10:15:07.338788-03', prepared_by_user_id = 1003, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-11-16 10:15:07.338788-03', delivered_at = NULL WHERE id = 'do-21d6f568-98e1-453e-8764-468193ec63c2';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL WHERE id = 'do-727ff10f-f5ec-493a-857d-a5618b2d3b5a';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL WHERE id = 'do-deccdb65-5c76-4ec4-9d8f-1987fe5b8138';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL WHERE id = 'do-0c0f90d5-256b-4f42-92a4-1d41bf032d57';
DELETE FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ventas-octubre-alquileres-20261116';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
