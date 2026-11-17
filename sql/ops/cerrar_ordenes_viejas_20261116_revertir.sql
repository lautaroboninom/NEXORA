-- Deshace cerrar_ordenes_viejas_20261116_aplicar.sql: vuelve órdenes y OS a la foto del 16/11/2026 y borra
-- los eventos que agregó ese script. No toca Bejerman.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cerrar_ordenes_viejas_20261116_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(DISTINCT order_id) INTO v FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ordenes-viejas-20261116';
  IF v <> 18 THEN RAISE EXCEPTION 'Se esperaban 18 órdenes regularizadas y hay %', v; END IF;
END $$;

UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-07dda240-f1f4-435c-8d28-298591185d85';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-c9023b43-8924-4a5c-90f2-4d7f1a22518c';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-6fdad1a0-d53b-48bf-a5b0-a5a5fcb7e6d9';
UPDATE delivery_orders SET status = 'entregado_pendiente_facturacion', remito_number = 'RT R 00004-00005198', remito_location = 'recepcion', remito_location_updated_by = 1003, remito_location_updated_at = TIMESTAMPTZ '2026-09-04 10:53:04.532818-03', prepared_by_user_id = 1003, delivered_by_user_id = 1002, prepared_at = TIMESTAMPTZ '2026-09-04 10:53:04.532818-03', delivered_at = TIMESTAMPTZ '2026-09-21 16:44:08.352857-03', cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-995315ac-995d-4436-87c6-bd2265deedd4';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-85971db6-6d03-450e-8074-edc4cb5b299a';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-f0bc6691-3ade-40a7-8c60-0f144c81a7f3';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-493710a7-f6bf-4f9e-921e-e6af652241e4';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-a1966f88-b780-4154-aa18-e6a8032c3766';
UPDATE delivery_orders SET status = 'pendiente_stock', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-4e19c082-d7b1-4b94-9184-5f4536ef3b7e';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-96f129b3-ce95-4dc9-96b7-61a3ce2459aa';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-dc28c714-ae4f-40a2-bdb3-70557c4b218e';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-07-13 15:42:13.251343-03', delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-63533655-30fb-42dc-b818-409b6980780b';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-08-27 10:27:19.242366-03', delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-c6633889-f8d5-4289-82b8-589f030c3765';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-08-26 16:35:41.330597-03', delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-df3aa638-1030-4fe1-8ffe-55d1a4d776d0';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-09-03 17:36:51.342962-03', delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-71be30fa-46bb-468c-bb03-aa9ea7e9ba8f';
UPDATE delivery_orders SET status = 'armado_pendiente_entrega', remito_number = 'RSS R 00004-00005389', remito_location = 'recepcion', remito_location_updated_by = 1002, remito_location_updated_at = TIMESTAMPTZ '2026-10-01 14:33:54.534059-03', prepared_by_user_id = 1002, delivered_by_user_id = NULL, prepared_at = TIMESTAMPTZ '2026-09-14 17:10:15.769992-03', delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-d57c78d3-bde5-413b-b252-98e20d701b55';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-2227310a-ba40-4722-95f5-4fca95b020e4';
UPDATE delivery_orders SET status = 'pendiente_armado', remito_number = NULL, remito_location = NULL, remito_location_updated_by = NULL, remito_location_updated_at = NULL, prepared_by_user_id = NULL, delivered_by_user_id = NULL, prepared_at = NULL, delivered_at = NULL, cancelled_by_user_id = NULL, cancelled_at = NULL, invoice_number = NULL, invoiced_by_user_id = NULL, invoiced_at = NULL WHERE id = 'do-471293dd-5f6f-44cc-9228-58a79d9f787b';
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29470;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29558;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29560;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29625;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29645;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29646;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29647;
UPDATE ingresos SET estado = 'liberado', remito_salida = NULL, fecha_entrega = NULL, ubicacion_id = 1 WHERE id = 29649;
DELETE FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ordenes-viejas-20261116';
DELETE FROM ingreso_events
 WHERE ticket_id IN (29470, 29558, 29560, 29625, 29645, 29646, 29647, 29649) AND usuario_id = 2 AND a_estado = 'entregado'
   AND comentario LIKE 'Entrega regularizada el 16/11/2026%';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
