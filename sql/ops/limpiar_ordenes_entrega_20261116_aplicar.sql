-- Limpieza de órdenes de entrega que quedaron abiertas aunque la mercadería ya salió (16/11/2026).
-- Pedido del jefe: «fijate si no hay más órdenes de entrega para limpiar».
--
-- Todo se cruzó contra Bejerman (SBDASEP y SBDAMGBI) por cliente, artículo, cantidad y fecha; sólo entran los
-- remitos que no usa ninguna otra orden. Ver la nota de cada orden.
--   39 se entregan, como con el botón «Entregar»: alquileres con su RTA, órdenes del portal
--      cuya OS ya está entregada y ventas que ya tenían la factura cargada (esas pasan a «facturado»).
--   1 se factura: la venta ya tenía la factura en Bejerman y faltaba cargarla.
--   3 se cancelan: dos ventas duplicadas y una orden del portal de un equipo propio.
-- No se llama a Bejerman ni se mandan correos.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f limpiar_ordenes_entrega_20261116_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: limpiar_ordenes_entrega_20261116_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE limpieza (
  order_number TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  accion TEXT NOT NULL,
  remito TEXT NULL,
  fecha TIMESTAMPTZ NULL,
  factura TEXT NULL,
  nota TEXT NOT NULL,
  estado_actual TEXT NOT NULL,
  remito_actual TEXT NULL,
  factura_actual TEXT NULL
) ON COMMIT DROP;

INSERT INTO limpieza VALUES
  ('OE-00227', 'do-8c621ff8-3208-425f-bb24-9b950ad6eaa8', 'entregar', 'RTA R 00004-00004955', TIMESTAMPTZ '2026-08-03 12:00-03', NULL, 'Alquiler: el RTA ya estaba emitido y faltaba «Entregar».', 'armado_pendiente_entrega', 'RTA R 00004-00004955', NULL),
  ('OE-00423', 'do-e34cd4dc-76cb-44a4-ac4e-86821f35433f', 'entregar', 'RTA R 00004-00005204', TIMESTAMPTZ '2026-09-04 12:00-03', NULL, 'Alquiler: el RTA ya estaba emitido y faltaba «Entregar».', 'armado_pendiente_entrega', 'RTA R 00004-00005204', NULL),
  ('OE-00476', 'do-55d0c0cb-eb90-497b-ab59-3d71fb823071', 'entregar', 'RTA R 00004-00005261', TIMESTAMPTZ '2026-09-10 12:00-03', NULL, 'Alquiler: el RTA ya estaba emitido y faltaba «Entregar».', 'armado_pendiente_entrega', 'RTA R 00004-00005261', NULL),
  ('OE-00680', 'do-08eb9058-256b-42e5-b827-33b5720b7e77', 'entregar', 'RTA R 00007-00000815 / RTA R 00007-00000816', TIMESTAMPTZ '2026-10-21 12:00-03', NULL, 'Alquiler: los RTA ya estaban emitidos y faltaba «Entregar».', 'armado_pendiente_entrega', 'RTA R 00007-00000815 / RTA R 00007-00000816', NULL),
  ('OE-00681', 'do-037e2a7a-22d0-4685-9358-7f26544e2e87', 'entregar', 'RTA R 00007-00000817 / RTA R 00007-00000818', TIMESTAMPTZ '2026-10-21 12:00-03', NULL, 'Alquiler: los RTA ya estaban emitidos y faltaba «Entregar».', 'armado_pendiente_entrega', 'RTA R 00007-00000817 / RTA R 00007-00000818', NULL),
  ('OE-00108', 'do-8784774f-0683-46c6-bf03-cdb7ede40d11', 'entregar', 'RTA R 00001-00026320', TIMESTAMPTZ '2026-07-08 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00161', 'do-a951c5b4-cf4b-44a8-9a36-a3a4e9daf58f', 'entregar', 'RTA R 00004-00004852', TIMESTAMPTZ '2026-07-20 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00245', 'do-96b53142-2c59-4210-9fd0-93eb36aa3c32', 'entregar', 'RTA R 00007-00000721 / RTA R 00007-00000722 / RTA R 00007-00000723', TIMESTAMPTZ '2026-08-06 12:00-03', NULL, 'Alquiler despachado con RTA emitidos fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00263', 'do-8740d8cd-a51b-43e8-8268-ca324ec5f106', 'entregar', 'RTA R 00001-00026355', TIMESTAMPTZ '2026-08-04 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00326', 'do-5892a2a0-3d03-4640-bff5-4973d2367fc4', 'entregar', 'RTA R 00001-00026380', TIMESTAMPTZ '2026-08-18 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00329', 'do-2214bb27-7bc6-4ea1-bbcc-44f1dcf191f0', 'entregar', 'RTA R 00004-00005062', TIMESTAMPTZ '2026-08-19 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00331', 'do-eccdb5d1-7a54-4ebe-a1dc-3ca63c3797f0', 'entregar', 'RTA R 00001-00026384', TIMESTAMPTZ '2026-08-19 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00368', 'do-336f6005-7045-4085-af17-de3aa7ecdd3d', 'entregar', 'RTA R 00001-00026390', TIMESTAMPTZ '2026-08-24 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00391', 'do-d204f95b-23b7-41fa-bcf0-e9104334e45a', 'entregar', 'RTA R 00004-00005125', TIMESTAMPTZ '2026-08-27 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00403', 'do-6ec57c2b-026f-4e85-960a-1167d3367002', 'entregar', 'RTA R 00004-00005161', TIMESTAMPTZ '2026-08-31 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00408', 'do-622fb553-21b8-42fa-bbf1-627aa5110b51', 'entregar', 'RTA R 00001-00026454', TIMESTAMPTZ '2026-09-01 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00413', 'do-07525cc3-6bd3-4436-a168-35c1d38f2764', 'entregar', 'RTA R 00001-00024057', TIMESTAMPTZ '2026-09-02 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00420', 'do-0dd33e8d-668c-45b0-8b2f-0c5d6b6a2001', 'entregar', 'RTA R 00004-00005184', TIMESTAMPTZ '2026-09-03 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00432', 'do-1db4d5fd-74c3-4bea-a2e6-94675ea5a60b', 'entregar', 'RTA R 00004-00005186', TIMESTAMPTZ '2026-09-03 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00455', 'do-9bf96f08-503f-4707-80e6-e8eebcfc5a04', 'entregar', 'RTA R 00001-00026472', TIMESTAMPTZ '2026-09-08 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00458', 'do-6eef4d22-8f7d-4726-99b6-716fa0f2c5a8', 'entregar', 'RTA R 00007-00000767 / RTA R 00007-00000768 / RTA R 00007-00000769 / RTA R 00007-00000770 / RTA R 00007-00000771 / RTA R 00007-00000772', TIMESTAMPTZ '2026-09-11 12:00-03', NULL, 'Alquiler despachado con RTA emitidos fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00516', 'do-07b767e6-44ad-46d9-80bc-e7eafba3327a', 'entregar', 'RTA R 00007-00000777', TIMESTAMPTZ '2026-09-21 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00524', 'do-bc640a71-8ad7-4364-a629-844787bcce10', 'entregar', 'RTA R 00004-00005348', TIMESTAMPTZ '2026-09-22 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00563', 'do-0d0b6789-fed0-44d1-bf29-16c34bae2397', 'entregar', 'RTA R 00001-00026442', TIMESTAMPTZ '2026-09-25 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00575', 'do-243e4042-4009-4cf8-b013-ea4580786f08', 'entregar', 'RTA R 00004-00005382', TIMESTAMPTZ '2026-09-30 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00580', 'do-a1ecfb50-0b7e-4159-a6ca-669d04eea6b5', 'entregar', 'RTA R 00004-00005387', TIMESTAMPTZ '2026-10-01 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00590', 'do-333aa5ec-865d-4790-bdc8-9f1c22958b10', 'entregar', 'RTA R 00004-00005411', TIMESTAMPTZ '2026-10-06 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00602', 'do-6afff576-f315-42c1-a48a-9ca08c58a3ac', 'entregar', 'RTA R 00004-00005416', TIMESTAMPTZ '2026-10-06 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00607', 'do-e8bd66e4-e961-4c2e-b201-d193c1fd485b', 'entregar', 'RTA R 00004-00005417', TIMESTAMPTZ '2026-10-06 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00741', 'do-cbfcdc19-5166-498c-b8cd-89daca63148e', 'entregar', 'RTA R 00001-00026570', TIMESTAMPTZ '2026-11-03 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OE-00745', 'do-0e844f64-f861-475c-bce2-2f6b21b913d7', 'entregar', 'RTA R 00004-00005618', TIMESTAMPTZ '2026-11-04 12:00-03', NULL, 'Alquiler despachado con un RTA emitido fuera de la orden.', 'pendiente_armado', NULL, NULL),
  ('OES-20260609-8FDCF1ED', 'so-c6cf9771-58c7-4ea2-a8e2-9f1202723b22', 'entregar', 'Sin RSS: salió con la OS 28537', TIMESTAMPTZ '2025-10-21 12:00-03', NULL, 'Orden importada del portal: la OS 28538 ya figura entregada.', 'armado_pendiente_entrega', NULL, NULL),
  ('OES-20260609-3A96FFDB', 'so-46a44aaf-086e-46b8-b5aa-9fa7d0c8282c', 'entregar', 'R 00001-00026300 (manual)', TIMESTAMPTZ '2026-09-22 12:00-03', NULL, 'Orden importada del portal: la OS 29352 ya figura entregada.', 'armado_pendiente_entrega', NULL, NULL),
  ('OES-20260610-082E7EC2', 'so-08b30a51-af1b-443f-8221-66ce9a85165e', 'entregar', 'RSS R 00004-00004613', TIMESTAMPTZ '2026-06-18 12:00-03', NULL, 'Orden importada del portal: la OS 29361 ya figura entregada.', 'armado_pendiente_entrega', NULL, NULL),
  ('OE-00694', 'do-47836cdc-148f-4618-b1eb-5ccc4d74e348', 'entregar', 'RT R 00004-00005541 / RT R 00004-00005542', TIMESTAMPTZ '2026-10-27 12:00-03', NULL, 'Venta ya facturada (la factura estaba cargada en NEXORA y en Bejerman) (FC A 00002-00010408).', 'armado_pendiente_entrega', 'RT R 00004-00005541 / RT R 00004-00005542', 'FC 10408'),
  ('OE-00706', 'do-fcc9db93-85e0-413b-96f6-e72e813da3e6', 'entregar', 'RT R 00001-00024108', TIMESTAMPTZ '2026-10-27 12:00-03', NULL, 'Venta ya facturada (la factura estaba cargada en NEXORA y en Bejerman) (FC A 00002-00018586, MG BIO).', 'armado_pendiente_entrega', 'RT R 00001-00024108', 'FC 18586'),
  ('OE-00750', 'do-ae3d2420-bfdd-4c70-9bb4-d821f427f17f', 'entregar', 'RT R 00004-00005671', TIMESTAMPTZ '2026-11-13 12:00-03', NULL, 'Venta ya facturada (la factura estaba cargada en NEXORA y en Bejerman) (FC A 00002-00010547).', 'armado_pendiente_entrega', 'RT R 00004-00005671', 'FC 10547'),
  ('OE-00763', 'do-94140af2-92dc-4dc7-9edc-b5bc9bac9e97', 'entregar', 'RT R 00004-00005662', TIMESTAMPTZ '2026-11-12 12:00-03', NULL, 'Venta ya facturada (la factura estaba cargada en NEXORA y en Bejerman) (FC A 00002-00010544).', 'armado_pendiente_entrega', 'RT R 00004-00005662', 'FC 10544'),
  ('OE-00771', 'do-d151ccb1-1be3-4c59-9f8f-9d45b8706254', 'entregar', 'RT R 00004-00005670', TIMESTAMPTZ '2026-11-13 12:00-03', NULL, 'Venta ya facturada (la factura estaba cargada en NEXORA y en Bejerman) (FC A 00002-00010546).', 'armado_pendiente_entrega', 'RT R 00004-00005670', 'FC 10546'),
  ('OE-00609', 'do-dbf5d706-b541-43c2-aec7-9b188f88b207', 'facturar', 'RT R 00001-00026516', TIMESTAMPTZ '2026-10-06 12:00-03', 'FC 10376', 'Venta ya facturada en Bejerman (FC A 00002-00010376).', 'entregado_pendiente_facturacion', 'RT R 00001-00026516', NULL),
  ('OE-00560', 'do-199e0a8c-4790-4506-9ac8-808aa4335bcc', 'cancelar', NULL, NULL, NULL, 'Duplicada: es la misma venta que la OE-00556 (mismo cliente y renglón, cargada media hora antes), ya entregada y facturada.', 'pendiente_armado', NULL, NULL),
  ('OE-00503', 'do-4f2eb30c-ef56-4f77-8b59-83bdc15dc9cb', 'cancelar', NULL, NULL, NULL, 'Duplicada: las 200 sondas salieron con la OE-00526 del 21/09 (RT R 00004-00005330), ya facturada.', 'pendiente_armado', NULL, NULL),
  ('OES-20260609-F6D3555B', 'so-eb21f447-4157-4fde-ae0d-53343785f045', 'cancelar', NULL, NULL, NULL, 'Orden importada del portal: el CPAP de la OS 28520 es de MG BIO y está en la estantería de alquiler; no hay entrega a cliente.', 'armado_pendiente_entrega', NULL, NULL);

-- ============================================================================
-- Guardas: si alguna orden cambió desde la foto del 16/11/2026, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM limpieza l JOIN delivery_orders o ON o.id = l.order_id AND o.order_number = l.order_number
   WHERE o.status = l.estado_actual
     AND o.remito_number IS NOT DISTINCT FROM l.remito_actual
     AND o.invoice_number IS NOT DISTINCT FROM l.factura_actual;
  IF v <> 43 THEN RAISE EXCEPTION 'De las 43 órdenes, % siguen como en la foto', v; END IF;

  SELECT COUNT(*) INTO v FROM ingresos
   WHERE (id = 28538 AND estado = 'entregado') OR (id = 29352 AND estado = 'entregado')
      OR (id = 29361 AND estado = 'entregado') OR (id = 28520 AND estado = 'liberado');
  IF v <> 4 THEN RAISE EXCEPTION 'Las OS de las órdenes del portal cambiaron (% de 4)', v; END IF;

  SELECT COUNT(*) INTO v FROM delivery_orders WHERE order_number IN ('OE-00556', 'OE-00526') AND status = 'facturado';
  IF v <> 2 THEN RAISE EXCEPTION 'Las órdenes OE-00556 y OE-00526 ya no están facturadas'; END IF;
END $$;

-- ============================================================================
-- 1) Entregas
-- ============================================================================
\echo == 1) Entregas (esperado: UPDATE 39, INSERT 0 39) ==
UPDATE delivery_orders o
   SET status = CASE WHEN COALESCE(o.invoice_number, '') <> '' THEN 'facturado' ELSE 'entregado_no_facturable' END,
       remito_number = l.remito,
       remito_location = COALESCE(o.remito_location, 'recepcion'),
       remito_location_updated_by = COALESCE(o.remito_location_updated_by, 2),
       remito_location_updated_at = COALESCE(o.remito_location_updated_at, l.fecha),
       prepared_by_user_id = COALESCE(o.prepared_by_user_id, 2),
       delivered_by_user_id = COALESCE(o.delivered_by_user_id, 2),
       prepared_at = COALESCE(o.prepared_at, l.fecha),
       delivered_at = l.fecha
  FROM limpieza l
 WHERE o.id = l.order_id AND l.accion = 'entregar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT l.order_id, 2, 'delivery_order_delivered',
       'Entrega regularizada el 16/11/2026. ' || l.nota || ' Salió con ' || l.remito || ' el '
       || to_char(l.fecha AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY') || '.',
       jsonb_build_object('remitoNumber', l.remito, 'regularizationId', 'limpieza-ordenes-20261116')
  FROM limpieza l WHERE l.accion = 'entregar';

-- ============================================================================
-- 2) Factura que faltaba cargar
-- ============================================================================
\echo == 2) Facturación (esperado: UPDATE 1, INSERT 0 1) ==
UPDATE delivery_orders o
   SET status = 'facturado', invoice_number = l.factura, invoiced_by_user_id = 2, invoiced_at = CURRENT_TIMESTAMP,
       billing_postponed_until = NULL, billing_postponed_by_user_id = NULL, billing_postponed_at = NULL,
       billing_postponement_notified_at = NULL
  FROM limpieza l
 WHERE o.id = l.order_id AND l.accion = 'facturar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT l.order_id, 2, 'delivery_order_invoiced', 'Facturación regularizada el 16/11/2026. ' || l.nota,
       jsonb_build_object('invoiceNumber', l.factura, 'regularizationId', 'limpieza-ordenes-20261116')
  FROM limpieza l WHERE l.accion = 'facturar';

-- ============================================================================
-- 3) Cancelaciones
-- ============================================================================
\echo == 3) Cancelaciones (esperado: UPDATE 3, INSERT 0 3) ==
UPDATE delivery_orders o
   SET status = 'cancelado', cancelled_by_user_id = 2, cancelled_at = COALESCE(o.cancelled_at, CURRENT_TIMESTAMP)
  FROM limpieza l
 WHERE o.id = l.order_id AND l.accion = 'cancelar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT l.order_id, 2, 'delivery_order_cancelled', 'Cancelada el 16/11/2026. ' || l.nota,
       jsonb_build_object('regularizationId', 'limpieza-ordenes-20261116')
  FROM limpieza l WHERE l.accion = 'cancelar';

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: estado final por acción ==
SELECT l.accion, o.status, COUNT(*) FROM limpieza l JOIN delivery_orders o ON o.id = l.order_id GROUP BY 1, 2 ORDER BY 1, 2;
\echo == Control: órdenes abiertas por tipo y estado después de la limpieza ==
SELECT delivery_type, status, COUNT(*) FROM delivery_orders
 WHERE status NOT IN ('cancelado','entregado_no_facturable','facturado') GROUP BY 1, 2 ORDER BY 1, 2;
\echo == Control: mojibake en lo escrito (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT note AS txt FROM delivery_order_events WHERE metadata->>'regularizationId' = 'limpieza-ordenes-20261116'
  UNION ALL SELECT remito_number FROM delivery_orders o JOIN limpieza l ON l.order_id = o.id
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
