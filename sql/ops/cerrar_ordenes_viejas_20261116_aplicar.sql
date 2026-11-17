-- Cierre de órdenes de entrega viejas, ventas que salieron con RTN y duplicadas (16/11/2026).
-- Pedido del jefe: «las que salieron con RTN también marcalas entregadas, las probables duplicadas y si las
-- órdenes son viejas también; cualquiera que tenga más de 2 meses seguro que ya fue resuelta».
--
-- 16 órdenes se entregan, como con el botón «Entregar», con el remito que se encontró en Bejerman o con la
--    aclaración «Sin remito en Bejerman» (1 de ellas ya estaba facturada y queda «facturado»).
-- 2 se cancelan por duplicadas.
-- 8 OS de las órdenes de reparación pasan de «liberado» a «entregado». Las reparaciones se tomaron por OS:
--    quedan afuera las órdenes con algún equipo liberado hace menos de dos meses (OS-29313, OS-29365, OS-29570,
--    OS-29662 y OES-20260619-101325-B3F4).
-- No toca Bejerman: el stock que quedó en STC de equipos sin remito se revisa aparte.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cerrar_ordenes_viejas_20261116_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: cerrar_ordenes_viejas_20261116_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE cierre (
  order_number TEXT PRIMARY KEY, order_id TEXT NOT NULL, accion TEXT NOT NULL, remito TEXT NULL, fecha TIMESTAMPTZ NULL,
  factura TEXT NULL, nota TEXT NOT NULL, estado_actual TEXT NOT NULL, remito_actual TEXT NULL, factura_actual TEXT NULL
) ON COMMIT DROP;
INSERT INTO cierre VALUES
  ('OE-00098', 'do-07dda240-f1f4-435c-8d28-298591185d85', 'entregar', 'RTN R 00001-00023961', TIMESTAMPTZ '2026-07-14 12:00-03', NULL, 'Venta que salió con un RTN (no facturable) de MG BIO.', 'pendiente_armado', NULL, NULL),
  ('OE-00600', 'do-c9023b43-8924-4a5c-90f2-4d7f1a22518c', 'entregar', 'RTN R 00007-00000791', TIMESTAMPTZ '2026-10-06 12:00-03', NULL, 'Venta que salió con un RTN (no facturable) de MG BIO.', 'pendiente_armado', NULL, NULL),
  ('OE-00608', 'do-6fdad1a0-d53b-48bf-a5b0-a5a5fcb7e6d9', 'entregar', 'RTN R 00007-00000798', TIMESTAMPTZ '2026-10-06 12:00-03', NULL, 'Venta que salió con un RTN (no facturable) de MG BIO.', 'pendiente_armado', NULL, NULL),
  ('OE-00427', 'do-995315ac-995d-4436-87c6-bd2265deedd4', 'entregar', 'RTN R 00004-00005198', TIMESTAMPTZ '2026-09-04 12:00-03', NULL, 'La orden decía RT, pero en Bejerman la salida es el RTN R 00004-00005198, que no se factura.', 'entregado_pendiente_facturacion', 'RT R 00004-00005198', NULL),
  ('OE-00485', 'do-85971db6-6d03-450e-8074-edc4cb5b299a', 'entregar', 'RT R 00001-00024067', TIMESTAMPTZ '2026-09-17 12:00-03', 'FC 18557', 'Orden de más de dos meses: salió con el RT R 00001-00024067 de MG BIO, ya facturado con la FC A 00002-00018557.', 'pendiente_armado', NULL, NULL),
  ('OE-00404', 'do-f0bc6691-3ade-40a7-8c60-0f144c81a7f3', 'entregar', 'RTA R 00001-00026504', TIMESTAMPTZ '2026-09-24 12:00-03', NULL, 'Orden de más de dos meses, resuelta según el jefe; el alquiler salió con el RTA R 00001-00026504.', 'pendiente_armado', NULL, NULL),
  ('OE-00450', 'do-493710a7-f6bf-4f9e-921e-e6af652241e4', 'entregar', 'RTA R 00004-00005232', TIMESTAMPTZ '2026-09-08 12:00-03', NULL, 'Orden de más de dos meses, resuelta según el jefe; el alquiler salió con el RTA R 00004-00005232.', 'pendiente_armado', NULL, NULL),
  ('OE-00466', 'do-a1966f88-b780-4154-aa18-e6a8032c3766', 'entregar', 'RTA R 00004-00005257 / RTA R 00004-00005286', TIMESTAMPTZ '2026-09-14 12:00-03', NULL, 'Orden de más de dos meses, resuelta según el jefe; el alquiler salió con los RTA R 00004-00005257 y 00004-00005286.', 'pendiente_armado', NULL, NULL),
  ('OE-00337', 'do-4e19c082-d7b1-4b94-9184-5f4536ef3b7e', 'entregar', 'Sin remito en Bejerman', TIMESTAMPTZ '2026-08-19 12:00-03', NULL, 'Orden de más de dos meses, resuelta según el jefe; no hay remito en Bejerman (la fecha es la de la orden).', 'pendiente_stock', NULL, NULL),
  ('OE-00496', 'do-96f129b3-ce95-4dc9-96b7-61a3ce2459aa', 'entregar', 'Sin remito en Bejerman', TIMESTAMPTZ '2026-09-15 12:00-03', NULL, 'Orden de más de dos meses, resuelta según el jefe; no hay remito en Bejerman (la fecha es la de la orden).', 'pendiente_armado', NULL, NULL),
  ('OE-00501', 'do-dc28c714-ae4f-40a2-bdb3-70557c4b218e', 'entregar', 'Sin remito en Bejerman', TIMESTAMPTZ '2026-09-15 12:00-03', NULL, 'Orden de más de dos meses, resuelta según el jefe; no hay un remito que coincida en Bejerman (la fecha es la de la orden).', 'pendiente_armado', NULL, NULL),
  ('OS-29470', 'do-63533655-30fb-42dc-b818-409b6980780b', 'entregar', 'Sin remito en Bejerman', TIMESTAMPTZ '2026-07-13 12:00-03', NULL, 'Reparación liberada el 13/07/2026, resuelta según el jefe; no hay RSS en Bejerman (la fecha es la de la liberación).', 'armado_pendiente_entrega', NULL, NULL),
  ('OS-29560', 'do-c6633889-f8d5-4289-82b8-589f030c3765', 'entregar', 'Sin remito en Bejerman', TIMESTAMPTZ '2026-09-03 12:00-03', NULL, 'Reparaciones liberadas el 27/08 y el 03/09/2026, resueltas según el jefe; no hay RSS en Bejerman (la fecha es la de la liberación).', 'armado_pendiente_entrega', NULL, NULL),
  ('OS-29646', 'do-df3aa638-1030-4fe1-8ffe-55d1a4d776d0', 'entregar', 'RSS R 00004-00005351', TIMESTAMPTZ '2026-09-24 12:00-03', NULL, 'Humidificadores de los CPAP que salieron con el RSS R 00004-00005351 de la OS-26681 (misma serie).', 'armado_pendiente_entrega', NULL, NULL),
  ('OS-29625', 'do-71be30fa-46bb-468c-bb03-aa9ea7e9ba8f', 'entregar', 'RSS R 00004-00005124', TIMESTAMPTZ '2026-08-27 12:00-03', NULL, 'El equipo salió con el RSS R 00004-00005124, registrado en la orden de su OS anterior (OS-28919).', 'armado_pendiente_entrega', NULL, NULL),
  ('OS-27904', 'do-d57c78d3-bde5-413b-b252-98e20d701b55', 'entregar', 'RSS R 00004-00005389', TIMESTAMPTZ '2026-10-01 12:00-03', NULL, 'Las cinco OS ya figuran entregadas el 01/10/2026; ese RSS no existe en Bejerman y el stock se revisa aparte.', 'armado_pendiente_entrega', 'RSS R 00004-00005389', NULL),
  ('OE-00705', 'do-2227310a-ba40-4722-95f5-4fca95b020e4', 'cancelar', NULL, NULL, NULL, 'Duplicada: la máscara salió con la OE-00735 (RT R 00001-00024109), ya facturada.', 'pendiente_armado', NULL, NULL),
  ('OE-00753', 'do-471293dd-5f6f-44cc-9228-58a79d9f787b', 'cancelar', NULL, NULL, NULL, 'Duplicada: la reemplaza la OE-00778, con las mismas máscaras en más cantidad.', 'pendiente_armado', NULL, NULL);

CREATE TEMP TABLE cierre_os (id INTEGER PRIMARY KEY, remito TEXT NOT NULL, fecha TIMESTAMPTZ NULL, nota TEXT NOT NULL) ON COMMIT DROP;
INSERT INTO cierre_os VALUES
  (29470, 'Sin remito en Bejerman', NULL, 'Entrega regularizada el 16/11/2026: liberada el 13/07/2026; según el jefe, toda orden de más de dos meses ya se resolvió. No hay RSS en Bejerman.'),
  (29558, 'Sin remito en Bejerman', NULL, 'Entrega regularizada el 16/11/2026: liberada el 03/09/2026; según el jefe, toda orden de más de dos meses ya se resolvió. No hay RSS en Bejerman.'),
  (29560, 'Sin remito en Bejerman', NULL, 'Entrega regularizada el 16/11/2026: liberada el 27/08/2026; según el jefe, toda orden de más de dos meses ya se resolvió. No hay RSS en Bejerman.'),
  (29625, 'RSS R 00004-00005124', TIMESTAMPTZ '2026-08-27 12:00-03', 'Entrega regularizada el 16/11/2026: el equipo salió con el RSS R 00004-00005124 del 27/08/2026, registrado en la OS 28919.'),
  (29645, 'RSS R 00004-00005351', TIMESTAMPTZ '2026-09-24 12:00-03', 'Entrega regularizada el 16/11/2026: salió junto con su CPAP (misma serie) con el RSS R 00004-00005351 del 24/09/2026.'),
  (29646, 'RSS R 00004-00005351', TIMESTAMPTZ '2026-09-24 12:00-03', 'Entrega regularizada el 16/11/2026: salió junto con su CPAP (misma serie) con el RSS R 00004-00005351 del 24/09/2026.'),
  (29647, 'RSS R 00004-00005351', TIMESTAMPTZ '2026-09-24 12:00-03', 'Entrega regularizada el 16/11/2026: salió junto con su CPAP (misma serie) con el RSS R 00004-00005351 del 24/09/2026.'),
  (29649, 'RSS R 00004-00005351', TIMESTAMPTZ '2026-09-24 12:00-03', 'Entrega regularizada el 16/11/2026: salió junto con su CPAP (misma serie) con el RSS R 00004-00005351 del 24/09/2026.');

-- ============================================================================
-- Guardas: si algo cambió desde la foto del 16/11/2026, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM cierre c JOIN delivery_orders o ON o.id = c.order_id AND o.order_number = c.order_number
   WHERE o.status = c.estado_actual AND o.remito_number IS NOT DISTINCT FROM c.remito_actual
     AND o.invoice_number IS NOT DISTINCT FROM c.factura_actual;
  IF v <> 18 THEN RAISE EXCEPTION 'De las 18 órdenes, % siguen como en la foto', v; END IF;

  SELECT COUNT(*) INTO v FROM cierre_os c JOIN ingresos t ON t.id = c.id
   WHERE t.estado = 'liberado' AND COALESCE(t.remito_salida, '') = '' AND t.fecha_entrega IS NULL;
  IF v <> 8 THEN RAISE EXCEPTION 'De las 8 OS, % siguen liberadas como en la foto', v; END IF;

  -- Las OS que se cierran son exactamente las de las órdenes de reparación de esta tanda (salvo la OS-27904,
  -- cuyas OS ya están entregadas).
  SELECT COUNT(*) INTO v
    FROM cierre c
    JOIN LATERAL (SELECT o2.ingreso_id FROM delivery_orders o2 WHERE o2.id = c.order_id AND o2.ingreso_id IS NOT NULL
                  UNION SELECT i.ingreso_id FROM delivery_order_items i WHERE i.order_id = c.order_id AND i.ingreso_id IS NOT NULL) x ON TRUE
    JOIN ingresos t ON t.id = x.ingreso_id
   WHERE t.estado = 'liberado' AND x.ingreso_id NOT IN (SELECT id FROM cierre_os);
  IF v <> 0 THEN RAISE EXCEPTION 'Hay % OS liberadas en estas órdenes que no están en la lista', v; END IF;
END $$;

-- ============================================================================
-- 1) OS de las órdenes de reparación
-- ============================================================================
\echo == 1) OS -> entregado (esperado: INSERT 0 8, UPDATE 8) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
SELECT c.id, 'liberado', 'entregado', 2, c.nota FROM cierre_os c;
UPDATE ingresos t
   SET estado = 'entregado', remito_salida = c.remito, fecha_entrega = c.fecha,
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
  FROM cierre_os c
 WHERE t.id = c.id;

-- ============================================================================
-- 2) Órdenes entregadas
-- ============================================================================
\echo == 2) Órdenes entregadas (esperado: UPDATE 16, INSERT 0 16) ==
UPDATE delivery_orders o
   SET status = CASE WHEN COALESCE(c.factura, o.invoice_number, '') <> '' THEN 'facturado' ELSE 'entregado_no_facturable' END,
       invoice_number = COALESCE(NULLIF(c.factura, ''), o.invoice_number),
       invoiced_by_user_id = CASE WHEN COALESCE(c.factura, '') <> '' THEN 2 ELSE o.invoiced_by_user_id END,
       invoiced_at = CASE WHEN COALESCE(c.factura, '') <> '' THEN CURRENT_TIMESTAMP ELSE o.invoiced_at END,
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
SELECT c.order_id, 2, 'delivery_order_delivered', 'Entrega regularizada el 16/11/2026. ' || c.nota,
       jsonb_build_object('remitoNumber', c.remito, 'regularizationId', 'ordenes-viejas-20261116')
  FROM cierre c WHERE c.accion = 'entregar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT c.order_id, 2, 'delivery_order_invoiced', 'Factura registrada el 16/11/2026: ' || c.factura || '.',
       jsonb_build_object('invoiceNumber', c.factura, 'regularizationId', 'ordenes-viejas-20261116')
  FROM cierre c WHERE c.accion = 'entregar' AND COALESCE(c.factura, '') <> '';

-- ============================================================================
-- 3) Duplicadas
-- ============================================================================
\echo == 3) Cancelaciones (esperado: UPDATE 2, INSERT 0 2) ==
UPDATE delivery_orders o
   SET status = 'cancelado', cancelled_by_user_id = 2, cancelled_at = COALESCE(o.cancelled_at, CURRENT_TIMESTAMP)
  FROM cierre c
 WHERE o.id = c.order_id AND c.accion = 'cancelar';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT c.order_id, 2, 'delivery_order_cancelled', 'Cancelada el 16/11/2026. ' || c.nota,
       jsonb_build_object('regularizationId', 'ordenes-viejas-20261116')
  FROM cierre c WHERE c.accion = 'cancelar';

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: órdenes por acción y estado ==
SELECT c.accion, o.status, COUNT(*) FROM cierre c JOIN delivery_orders o ON o.id = c.order_id GROUP BY 1, 2 ORDER BY 1, 2;
\echo == Control: OS ==
SELECT t.id, t.estado::text, t.remito_salida, to_char(t.fecha_entrega AT TIME ZONE 'America/Argentina/Buenos_Aires', 'YYYY-MM-DD') f_ent, t.ubicacion_id
  FROM ingresos t WHERE t.id IN (29470, 29558, 29560, 29625, 29645, 29646, 29647, 29649) ORDER BY t.id;
\echo == Control: órdenes abiertas por tipo y estado ==
SELECT delivery_type, status, COUNT(*), MIN(order_date) FROM delivery_orders
 WHERE status NOT IN ('cancelado','entregado_no_facturable','facturado') GROUP BY 1, 2 ORDER BY 1, 2;
\echo == Control: mojibake (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT note AS txt FROM delivery_order_events WHERE metadata->>'regularizationId' = 'ordenes-viejas-20261116'
  UNION ALL SELECT comentario FROM ingreso_events WHERE ts >= now() - INTERVAL '5 minutes' AND ticket_id IN (29470, 29558, 29560, 29625, 29645, 29646, 29647, 29649)
  UNION ALL SELECT remito_salida FROM ingresos WHERE id IN (29470, 29558, 29560, 29625, 29645, 29646, 29647, 29649)
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
