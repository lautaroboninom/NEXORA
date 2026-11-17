-- Cierre de las órdenes de entrega de reparaciones que quedaron en «armado_pendiente_entrega» con todas
-- sus OS ya cerradas (entregadas, alquiladas, vendidas o de baja). Pedido del jefe del 13/11/2026: «las órdenes
-- de entrega que falta tildar, tildalas vos».
--
-- 44 órdenes pasan a «entregado_no_facturable», que es lo que hace el botón «Entregar» con un remito
-- que no es RT, con el remito con el que salió el equipo (RSS, RTA o RTN verificados en Bejerman el
-- 13/11/2026) y la fecha de ese comprobante. Donde no hay comprobante en Bejerman se deja dicho.
-- 1 se cancela: la OS 29587 se dio de baja (el equipo pasó a DES el 15/09/2026) y nunca se entregó.
-- Queda afuera la OS-27904: su RSS R 00004-00005389 no existe en Bejerman y los equipos siguen en STC.
--
-- No se llama a Bejerman. El botón «Entregar» además deshabilita la ficha del cliente particular en Bejerman
-- (OS-29737, 29786, 29807, 29844, 29845): eso no se hace acá.
--
-- Además, en las OS:
--   29362: el remito decía «4730» -> RSS R 00004-00004730.
--   28019: salió alquilada a 1170 COCUZZA con el RTA R 00004-00004718 del 30/06/2026; se completan el remito y
--          el alquiler, que estaban vacíos.
--   24920, 28527 y 28763: tenían cargado el realquiler pero seguían abiertas -> alquilado
--          (RTN R 00001-00023927 del 10/05/2024, RTA R 00004-00004154 del 22/04/2026 y RTN R 00001-00025927
--          del 21/01/2026, verificados en Bejerman).
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cerrar_ordenes_reparacion_20261113_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: cerrar_ordenes_reparacion_20261113_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE cierre (
  order_number TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  accion TEXT NOT NULL,
  remito TEXT NULL,
  fecha TIMESTAMPTZ NULL,
  remito_actual TEXT NULL
) ON COMMIT DROP;

INSERT INTO cierre (order_number, order_id, accion, remito, fecha, remito_actual) VALUES
  ('OS-26681', 'do-2ca0fa88-18b1-4556-a16f-f659a6975f22', 'entregar', 'RSS R 00004-00005351', TIMESTAMPTZ '2026-09-24 12:00-03', 'RSS R 00004-00005351'),
  ('OS-28019', 'do-1eadf58f-995c-4622-a122-ac88c95b7daa', 'entregar', 'RTA R 00004-00004718', TIMESTAMPTZ '2026-06-30 12:00-03', NULL),
  ('OS-28473', 'do-dd87daed-6680-4595-ad10-4f3c7e53851b', 'entregar', 'RSS R 00001-00028473', TIMESTAMPTZ '2026-09-15 12:00-03', 'RSS R 00001-00028473'),
  ('OS-28932', 'do-67d48a26-5b77-466b-b72a-7fb6998907ba', 'entregar', 'Sin remito en Bejerman: alquilado según la OS', TIMESTAMPTZ '2026-06-08 12:00-03', NULL),
  ('OS-29170', 'do-c37acdac-0fd1-48d1-8f4f-ca8e03b9dd18', 'entregar', 'RSS R 00004-00005619', TIMESTAMPTZ '2026-11-04 12:00-03', 'RSS R 00004-00005619'),
  ('OS-29297', 'do-aadea2b4-84ac-4eb8-955b-8bad8b766e50', 'entregar', 'Sin remito en Bejerman: entregado según la OS', TIMESTAMPTZ '2026-08-14 12:00-03', NULL),
  ('OS-29362', 'do-efb461b5-8531-4a68-9353-9d65636c7a15', 'entregar', 'RSS R 00004-00004730', TIMESTAMPTZ '2026-06-30 12:00-03', '4730'),
  ('OS-29399', 'do-7abcecd4-17a4-4ea3-891f-3e5d94ce1a37', 'entregar', 'RSS R 00004-00004741', TIMESTAMPTZ '2026-07-01 12:00-03', 'RSS R 00004-00004741'),
  ('OS-29498', 'do-2671b929-a2b8-4065-b3f4-1d04e3f2076e', 'entregar', 'RSS R 00004-00004929', TIMESTAMPTZ '2026-07-30 12:00-03', 'RSS R 00004-00004929'),
  ('OS-29513', 'do-a114d8e6-bbbb-40f1-9dda-d3ccb8c84371', 'entregar', 'RSS R 00004-00005283', TIMESTAMPTZ '2026-09-11 12:00-03', 'RSS R 00004-00005283'),
  ('OS-29528', 'do-11569b1e-4a9d-4de2-a7b0-07ffbae6e22c', 'entregar', 'RSS R 00004-00005344', TIMESTAMPTZ '2026-09-21 12:00-03', 'RSS R 00004-00005344'),
  ('OS-29530', 'do-6d160709-a77a-4e1e-86b8-47f0b55b6da1', 'entregar', 'RSS R 00004-00005005', TIMESTAMPTZ '2026-08-10 12:00-03', 'RSS R 00004-00005005'),
  ('OS-29544', 'do-9f61017d-cd78-4749-94ec-11f80c78e631', 'entregar', 'RSS R 00004-00005175', TIMESTAMPTZ '2026-09-02 12:00-03', 'RSS R 00004-00005175'),
  ('OS-29563', 'do-8bda67a1-9c01-430e-bf3b-c2755777ee97', 'entregar', 'RSS R 00004-00004965', TIMESTAMPTZ '2026-08-04 12:00-03', 'RSS R 00004-00004965'),
  ('OS-29567', 'do-43ddf61a-bf30-481b-8c6d-f5477f6c968f', 'entregar', 'Sin remito en Bejerman: entregado según la OS', TIMESTAMPTZ '2026-07-29 12:00-03', NULL),
  ('OS-29581', 'do-dbb2b61c-8b13-434e-9c94-f97972b6b9c7', 'entregar', 'RSS R 00004-00005199', TIMESTAMPTZ '2026-09-04 12:00-03', 'RSS R 00004-00005199'),
  ('OS-29587', 'do-6b78f0ed-fcf6-41f2-985c-e0e529137a05', 'cancelar', NULL, NULL, NULL),
  ('OS-29614', 'do-fc1f34c0-9549-4c2c-a6d8-baef63dd4e03', 'entregar', 'RSS R 00004-00005259', TIMESTAMPTZ '2026-09-10 12:00-03', 'RSS R 00004-00005259'),
  ('OS-29617', 'do-1252d142-7988-4662-b675-f00d8a5744c8', 'entregar', 'RSS R 00004-00005201', TIMESTAMPTZ '2026-09-04 12:00-03', 'RSS R 00004-00005201'),
  ('OS-29630', 'do-7ec48670-f014-41ae-ad08-19a149a211a8', 'entregar', 'RTN R 00001-00026460', TIMESTAMPTZ '2026-09-04 12:00-03', NULL),
  ('OS-29637', 'do-03787b44-78b1-42b0-a54c-1a6016e76386', 'entregar', 'RSS R 00004-00005283', TIMESTAMPTZ '2026-09-11 12:00-03', 'RSS R 00004-00005283'),
  ('OS-29638', 'do-e415fb42-750b-4fa7-9a9f-99bb61c893d7', 'entregar', 'RSS R 00004-00005532', TIMESTAMPTZ '2026-10-23 12:00-03', 'RSS R 00004-00005532'),
  ('OS-29657', 'do-b38adba9-2e98-464f-b5eb-204919a5d3f9', 'entregar', 'RSS R 00004-00005242', TIMESTAMPTZ '2026-09-08 12:00-03', 'RSS R 00004-00005242'),
  ('OS-29663', 'do-9fe2d060-5a80-4516-ac5e-19d0e9b0403c', 'entregar', 'RSS R 00004-00005243', TIMESTAMPTZ '2026-09-08 12:00-03', 'RSS R 00004-00005243'),
  ('OS-29681', 'do-05167b71-3c3c-43df-bd09-dfb826082ec8', 'entregar', 'RSS R 00004-00005474 / RSS R 00004-00005475', TIMESTAMPTZ '2026-10-14 12:00-03', NULL),
  ('OS-29700', 'do-68dcad53-fc21-4252-901c-ae2d0f9aa24b', 'entregar', 'RSS R 00004-00005474 / RSS R 00004-00005475', TIMESTAMPTZ '2026-10-14 12:00-03', NULL),
  ('OS-29702', 'do-f8102d43-5014-4e43-9a52-e09a4eaa8ae5', 'entregar', 'RSS R 00004-00005474 / RSS R 00004-00005475', TIMESTAMPTZ '2026-10-14 12:00-03', NULL),
  ('OS-29737', 'do-7589dea1-49f6-4a3c-82ea-790e6a59423c', 'entregar', 'R 00001-00026476 (manual)', TIMESTAMPTZ '2026-09-10 12:00-03', NULL),
  ('OS-29759', 'do-807ed5ef-bf0e-432a-94ea-e1b243b0409f', 'entregar', 'RSS R 00004-00005311', TIMESTAMPTZ '2026-09-16 12:00-03', 'RSS R 00004-00005311'),
  ('OS-29766', 'do-273887c7-c48c-4fc7-ba7c-5c6e68e00c8f', 'entregar', 'RSS R 00004-00005547', TIMESTAMPTZ '2026-10-27 12:00-03', 'RSS R 00004-00005547'),
  ('OS-29773', 'so-e05551b7-d636-4318-973f-78daa39fddc1', 'entregar', 'RSS R 00004-00005474 / RSS R 00004-00005475', TIMESTAMPTZ '2026-10-14 12:00-03', NULL),
  ('OS-29786', 'do-7325324b-d9ea-48b0-b577-daa6f8472736', 'entregar', 'RSS R 00004-00005362', TIMESTAMPTZ '2026-09-25 12:00-03', 'RSS R 00004-00005362'),
  ('OS-29800', 'do-3a0ddd98-1826-4bec-9b8e-ee1e5268924a', 'entregar', 'RSS R 00004-00005571', TIMESTAMPTZ '2026-10-29 12:00-03', 'RSS R 00004-00005571'),
  ('OS-29803', 'do-6f5b904f-41a3-4f9e-bb87-5747fb9fc64a', 'entregar', 'RSS R 00004-00005630', TIMESTAMPTZ '2026-11-04 12:00-03', 'RSS R 00004-00005630'),
  ('OS-29807', 'do-a6200525-5dc7-48a4-b764-8fcb9f7e68e5', 'entregar', 'RSS R 00004-00005412', TIMESTAMPTZ '2026-10-06 12:00-03', 'RSS R 00004-00005412'),
  ('OS-29815', 'do-a3cb8871-e76d-4508-b485-2b8b92b44629', 'entregar', 'RSS R 00004-00005502', TIMESTAMPTZ '2026-10-19 12:00-03', 'RSS R 00004-00005502'),
  ('OS-29844', 'do-34fbcead-1819-47f5-b5cd-9f1b1d067cbb', 'entregar', 'RSS R 00004-00005636', TIMESTAMPTZ '2026-11-05 12:00-03', 'RSS R 00004-00005636'),
  ('OS-29845', 'do-9a520658-2fd2-432c-b47b-c7e1aa059c2a', 'entregar', 'RSS R 00004-00005513', TIMESTAMPTZ '2026-10-20 12:00-03', 'RSS R 00004-00005513'),
  ('OS-29846', 'do-f95eccfc-c4a2-43f4-ac18-f3e0fc2e6b73', 'entregar', 'RSS R 00004-00005608', TIMESTAMPTZ '2026-11-04 12:00-03', 'RSS R 00004-00005608'),
  ('OS-29855', 'do-5fd9f342-652e-4141-aee9-0fe49afa033e', 'entregar', 'RSS R 00004-00005622', TIMESTAMPTZ '2026-11-04 12:00-03', 'RSS R 00004-00005622'),
  ('OS-29862', 'do-55009e28-e7e1-44d1-acac-ffda31494b0e', 'entregar', 'RSS R 00004-00005607', TIMESTAMPTZ '2026-11-04 12:00-03', 'RSS R 00004-00005607'),
  ('OS-29865', 'do-4a886617-cdec-4b62-952a-a8e0d13784d3', 'entregar', 'RSS R 00004-00005635', TIMESTAMPTZ '2026-11-05 12:00-03', 'RSS R 00004-00005635'),
  ('OS-29890', 'do-cebf132a-68cc-49ef-a778-5b3d860dde0b', 'entregar', 'RSS R 00004-00005546', TIMESTAMPTZ '2026-10-27 12:00-03', 'RSS R 00004-00005546'),
  ('OS-29894', 'do-14bfe710-65e9-47df-9957-bbdc37642d59', 'entregar', 'RSS R 00004-00005575', TIMESTAMPTZ '2026-10-29 12:00-03', 'RSS R 00004-00005575'),
  ('OS-29897', 'do-1efa0b4f-ba27-4492-8f85-d36f637dfe55', 'entregar', 'RSS R 00004-00005629', TIMESTAMPTZ '2026-11-04 12:00-03', 'RSS R 00004-00005629');

-- ============================================================================
-- Guardas: si algo cambió desde la foto de las 13:00 del 13/11/2026, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM cierre c JOIN delivery_orders o ON o.id = c.order_id AND o.order_number = c.order_number
   WHERE o.delivery_type = 'service_release' AND o.status = 'armado_pendiente_entrega'
     AND COALESCE(o.remito_number, '') = COALESCE(c.remito_actual, '') AND COALESCE(o.invoice_number, '') = '';
  IF v <> 45 THEN RAISE EXCEPTION 'De las 45 órdenes, % siguen como en la foto', v; END IF;

  SELECT COUNT(*) INTO v
    FROM cierre c
    JOIN LATERAL (
          SELECT o2.ingreso_id FROM delivery_orders o2 WHERE o2.id = c.order_id AND o2.ingreso_id IS NOT NULL
          UNION SELECT doi.ingreso_id FROM delivery_order_items doi WHERE doi.order_id = c.order_id AND doi.ingreso_id IS NOT NULL
          UNION SELECT doip.ingreso_id FROM delivery_order_item_partidas doip
                  JOIN delivery_order_items doi2 ON doi2.id = doip.order_item_id
                 WHERE doi2.order_id = c.order_id AND doip.ingreso_id IS NOT NULL
         ) enlazadas ON TRUE
    JOIN ingresos i ON i.id = enlazadas.ingreso_id
   WHERE i.estado::text NOT IN ('entregado', 'alquilado', 'vendido_entregado', 'baja');
  IF v <> 0 THEN RAISE EXCEPTION 'Hay % OS abiertas en estas órdenes', v; END IF;

  SELECT COUNT(*) INTO v FROM ingresos WHERE id = 29587 AND estado = 'baja';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 29587 ya no está de baja'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE (t.id = 29362 AND t.remito_salida = '4730' AND d.numero_serie = 'S221D908049')
      OR (t.id = 28019 AND t.estado = 'alquilado' AND t.remito_salida IS NULL AND t.alquiler_remito IS NULL
          AND d.numero_serie = 'CSX1722K196')
      OR (t.id = 24920 AND t.estado = 'reparado' AND t.alquiler_remito = '23927' AND d.numero_serie = 'ES122A01265')
      OR (t.id = 28527 AND t.estado = 'reparado' AND t.alquiler_remito = '4154' AND d.numero_serie = 'S9916424'
          AND (SELECT max(t2.id) FROM ingresos t2 WHERE t2.device_id = t.device_id) = 28527)
      OR (t.id = 28763 AND t.estado = 'controlado_sin_defecto' AND t.alquiler_remito = '25927'
          AND d.numero_serie = 'H2123405080');
  IF v <> 5 THEN RAISE EXCEPTION 'Las OS 29362, 28019, 24920, 28527 o 28763 cambiaron (% de 5)', v; END IF;
END $$;

-- ============================================================================
-- 1) Órdenes entregadas
-- ============================================================================
\echo == 1) Órdenes -> entregado_no_facturable (esperado: UPDATE 44, INSERT 0 44) ==
UPDATE delivery_orders o
   SET status = 'entregado_no_facturable',
       remito_number = c.remito,
       remito_location = COALESCE(o.remito_location, 'recepcion'),
       remito_location_updated_by = COALESCE(o.remito_location_updated_by, 2),
       remito_location_updated_at = COALESCE(o.remito_location_updated_at, c.fecha),
       prepared_by_user_id = COALESCE(o.prepared_by_user_id, 2),
       delivered_by_user_id = COALESCE(o.delivered_by_user_id, 2),
       prepared_at = COALESCE(o.prepared_at, c.fecha),
       delivered_at = c.fecha
  FROM cierre c
 WHERE o.id = c.order_id AND c.accion = 'entregar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT c.order_id, 2, 'delivery_order_delivered',
       'Entrega regularizada el 13/11/2026: la orden esperaba el botón «Entregar» con sus OS ya cerradas. '
       || CASE WHEN c.remito LIKE 'Sin remito%'
               THEN 'El equipo salió sin remito en Bejerman, según la hoja de servicio.'
               ELSE 'Salió con ' || c.remito || ' el ' || to_char(c.fecha AT TIME ZONE 'America/Argentina/Buenos_Aires', 'DD/MM/YYYY') || '.'
          END,
       jsonb_build_object('remitoNumber', c.remito, 'regularizationId', 'ordenes-reparacion-20261113')
  FROM cierre c WHERE c.accion = 'entregar';

-- ============================================================================
-- 2) Orden de la OS dada de baja
-- ============================================================================
\echo == 2) OS-29587 -> cancelado (esperado: UPDATE 1, INSERT 0 1) ==
UPDATE delivery_orders o
   SET status = 'cancelado', cancelled_by_user_id = 2, cancelled_at = COALESCE(o.cancelled_at, CURRENT_TIMESTAMP)
  FROM cierre c
 WHERE o.id = c.order_id AND c.accion = 'cancelar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT c.order_id, 2, 'delivery_order_cancelled',
       'Cancelada el 13/11/2026: la OS 29587 se dio de baja (el equipo pasó a DES el 15/09/2026) y no hubo entrega.',
       jsonb_build_object('regularizationId', 'ordenes-reparacion-20261113')
  FROM cierre c WHERE c.accion = 'cancelar';

-- ============================================================================
-- 3) OS
-- ============================================================================
\echo == 3) OS 29362 y 28019 (esperado: UPDATE 1, UPDATE 1) ==
UPDATE ingresos SET remito_salida = 'RSS R 00004-00004730' WHERE id = 29362;
UPDATE ingresos
   SET remito_salida = 'RTA R 00004-00004718', alquilado = TRUE, alquiler_a = '1170 COCUZZA S.R.L.',
       alquiler_remito = 'RTA R 00004-00004718', alquiler_fecha = DATE '2026-06-30'
 WHERE id = 28019;

\echo == 4) OS 24920, 28527 y 28763 -> alquilado (esperado: INSERT 0 3, UPDATE 1, UPDATE 1, UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario) VALUES
  (24920, 'reparado', 'alquilado', 2,
   'Alquiler regularizado el 13/11/2026: después de la reparación, el equipo salió alquilado a OXIGENOTERAPIA LOMAS '
   || 'con el RTN R 00001-00023927 del 10/05/2024. Volvió el 30/07/2026 con el RDA R 00004-00004778 (OS 29488).'),
  (28527, 'reparado', 'alquilado', 2,
   'Alquiler regularizado el 13/11/2026: NOVOCARE devolvió el equipo con el RDN R 00001-00025499 del 23/09/2025 y '
   || 'salió alquilado a ESCALANTE HUGO OMAR con el RTA R 00004-00004154 del 22/04/2026.'),
  (28763, 'controlado_sin_defecto', 'alquilado', 2,
   'Alquiler regularizado el 13/11/2026: AVIL SALUD devolvió el equipo con el RDN R 00001-00025519 del 25/11/2025 y '
   || 'salió alquilado a QUALIMED con el RTN R 00001-00025927 del 21/01/2026. QUALIMED lo devolvió el 13/08/2026 '
   || '(RDA R 00001-00026374, OS 29630).');
UPDATE ingresos
   SET estado = 'alquilado', alquilado = TRUE, alquiler_remito = 'RTN R 00001-00023927',
       remito_salida = COALESCE(NULLIF(remito_salida, ''), 'RTN R 00001-00023927'),
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 24920;
UPDATE ingresos
   SET estado = 'alquilado', alquilado = TRUE, alquiler_remito = 'RTA R 00004-00004154',
       remito_salida = COALESCE(NULLIF(remito_salida, ''), 'RTA R 00004-00004154'),
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28527;
UPDATE ingresos
   SET estado = 'alquilado', alquilado = TRUE, alquiler_remito = 'RTN R 00001-00025927',
       remito_salida = COALESCE(NULLIF(remito_salida, ''), 'RTN R 00001-00025927'),
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28763;

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: órdenes por estado (esperado: entregado_no_facturable 44, cancelado 1) ==
SELECT o.status, COUNT(*) FROM cierre c JOIN delivery_orders o ON o.id = c.order_id GROUP BY o.status ORDER BY 1;
\echo == Control: órdenes de reparación abiertas con todas sus OS cerradas (esperado: sólo OS-27904) ==
WITH enlaces AS (
  SELECT o.id AS order_id, o.order_number, x.ingreso_id
    FROM delivery_orders o
    JOIN LATERAL (
          SELECT o2.ingreso_id FROM delivery_orders o2 WHERE o2.id = o.id AND o2.ingreso_id IS NOT NULL
          UNION SELECT doi.ingreso_id FROM delivery_order_items doi WHERE doi.order_id = o.id AND doi.ingreso_id IS NOT NULL
         ) x ON TRUE
   WHERE o.delivery_type = 'service_release'
     AND o.status NOT IN ('cancelado','entregado_no_facturable','entregado_pendiente_facturacion','facturado')
)
SELECT DISTINCT e.order_number FROM enlaces e
 WHERE e.order_id IN (SELECT order_id FROM enlaces e2 GROUP BY order_id
                       HAVING BOOL_AND(EXISTS (SELECT 1 FROM ingresos i2 WHERE i2.id = e2.ingreso_id
                                                 AND i2.estado::text IN ('entregado','alquilado','vendido_entregado','baja'))))
 ORDER BY 1;
\echo == Control: OS ==
SELECT t.id, t.estado::text, COALESCE(t.remito_salida, '') AS remito, COALESCE(t.alquiler_remito, '') AS alq_rem,
       t.alquilado, COALESCE(t.alquiler_a, '') AS alq_a, t.ubicacion_id
  FROM ingresos t WHERE t.id IN (29362, 28019, 24920, 28527, 28763) ORDER BY t.id;
\echo == Control: mojibake en lo escrito (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT note AS txt FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ordenes-reparacion-20261113'
  UNION ALL SELECT comentario FROM ingreso_events
   WHERE ts >= now() - INTERVAL '5 minutes' AND ticket_id IN (24920, 28527, 28763)
  UNION ALL SELECT remito_number FROM delivery_orders o JOIN cierre c ON c.order_id = o.id
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
