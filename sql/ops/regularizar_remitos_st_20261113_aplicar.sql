-- Regularización de NEXORA con los remitos de ST transcriptos el 12-13/11/2026
-- (E:\Documentos\Fotos remitos ST\Remitos ST - transcripcion revisada.md).
--
-- Cada cambio se apoya en el papel y en Bejerman (consultas de sólo lectura en SBDASEP y SBDAMGBI del 13/11/2026):
--
-- 1) OS 29724 (CPAP ResMed AirSense 10, N/S 22161568457, Rodolfo Silva): salió el 10/09/2026 con el
--    RSS R 00004-00005264 (firmado, ya emitido en Bejerman: sacó la partida de STC) y se facturó con la
--    FC B 00002-00000509 del 09/09/2026. La OS seguía en «liberado» y su orden OS-29724 sin remito.
-- 2) OS 28929 (cardiodesfibrilador 220-7037, MG 6878, ALCLA): volvió con el RDN R 00001-00025867 del 05/01/2026
--    (la fecha de ingreso decía 2025) y salió alquilado de nuevo con el RTN R 00001-00025879 del 07/01/2026. El
--    remito 0001-00026410 lo da en ALCLA el 04/09/2026. La OS tenía el alquiler cargado pero seguía «ingresado».
-- 3) OS 28714 (BPAP Prisma Vent 40, N/S 32094558, MG 7366): DIAGNOSTIC MEDIC lo devolvió con el RDN R
--    00001-00025742 del 11/11/2025 y MG BIO lo alquiló a PRAXAIR con el RTN R 00001-00023887 del 29/12/2025.
--    Después: RDA R 00001-00023970 (23/07/2026), remito manual 0001-00026329 a Respiflow «para reparar» ese día y
--    RTA R 00001-00023972 (11/08/2026) otra vez a PRAXAIR. La OS tenía el alquiler cargado pero seguía «ingresado».
-- 4) OS 28044 (oxímetro 011507040035, MG 2633): vendido a NOVAMED, salió con el RTN R 00001-00023778 de MG BIO
--    del 18/09/2025 (figura en la planilla de aportes a NOVAMED). NOVAMED lo mandó a reparar el 03/06/2026
--    (OS 29349). La OS seguía «vendido_pendiente_entrega».
-- 5) OS 29597 (EverFlo 0012014, Oxicast): salió el 01/09/2026 con el remito manual 0001-00026456 (firmado,
--    registrado en Bejerman como RSS R 00001-00026456), el día de la FC A 00002-00010047. La OS decía el
--    RSS R 00004-00005354 del 24/09/2026, que duplica esa salida.
-- 6) OS 28956 y 29023 (NOVAMED): salieron el 09/06/2026 con el RSS R 00001-00026274; la OS tenía su propio
--    número o «29274» y la fecha corrida al 08/06 por el huso horario.
-- 7) OS 29399 (polígrafo de MARK): el número del remito estaba mal armado («RSS R 00004-0000400004741»).
-- 8) Sicomed: los remitos manuales de devolución después de la reparación (0001-00025967 del MG 3514,
--    0001-00026118 del MG 7471 y 0001-00026119 del MG 7358). La OS 29118 tenía el 26118, que es del MG 7471.
-- 9) OS 29436 (Inogen One Rove 6, N/S 24504875, SIED): el 01/10/2026 SIED recibió en cambio por garantía un
--    equipo nuevo (N/S 25394373) con el RTN R 00004-00005386, emitido en Bejerman fuera de NEXORA. Decisión del
--    13/11/2026: el equipo viejo quedó en SEPID, en el taller (sigue en STR). La OS queda entregada como cambio,
--    con destino «pendiente» para el equipo viejo, igual que los cambios registrados antes del circuito de órdenes.
--
-- No dispara movimientos en Bejerman (los jobs sólo los encolan las vistas). El stock se corrige aparte con
-- scripts/ops/regularizar_remitos_st_bejerman_20261113.py.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_remitos_st_20261113_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: regularizar_remitos_st_20261113_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

-- ============================================================================
-- Guardas: si algo cambió desde el relevamiento (dump del 13/11/2026 01:30), no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 29724 AND d.numero_serie = '22161568457' AND t.estado = 'liberado'
     AND t.fecha_entrega IS NULL AND COALESCE(t.remito_salida, '') = '' AND COALESCE(t.factura_numero, '') = '';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 29724 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM delivery_orders
   WHERE order_number = 'OS-29724' AND ingreso_id = 29724 AND delivery_type = 'service_release'
     AND status = 'armado_pendiente_entrega' AND COALESCE(remito_number, '') = ''
     AND bejerman_remito_group_id IS NULL AND COALESCE(invoice_number, '') = '';
  IF v <> 1 THEN RAISE EXCEPTION 'La orden OS-29724 cambió desde el relevamiento'; END IF;
  SELECT COUNT(*) INTO v FROM delivery_order_items i JOIN delivery_orders o ON o.id = i.order_id
   WHERE i.ingreso_id = 29724 AND o.order_number <> 'OS-29724' AND o.status <> 'cancelado';
  IF v <> 0 THEN RAISE EXCEPTION 'La OS 29724 está en otra orden de entrega'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 28929 AND d.numero_serie = '220-7037' AND t.estado = 'ingresado'
     AND t.fecha_ingreso::date = DATE '2025-01-05' AND t.alquiler_remito = '25879'
     AND t.alquiler_fecha = DATE '2026-01-07'
     AND (SELECT max(t2.id) FROM ingresos t2 WHERE t2.device_id = t.device_id) = 28929;
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 28929 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 28714 AND d.numero_serie = '32094558' AND t.estado = 'ingresado'
     AND t.alquiler_remito = '23887' AND t.alquiler_fecha = DATE '2025-12-29'
     AND (SELECT max(t2.id) FROM ingresos t2 WHERE t2.device_id = t.device_id) = 28714;
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 28714 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM quotes WHERE id IN (8499, 8514) AND ingreso_id IN (28714, 28929) AND estado = 'pendiente';
  IF v <> 2 THEN RAISE EXCEPTION 'Los presupuestos de las OS 28714 y 28929 cambiaron'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 28044 AND d.numero_serie = '011507040035' AND t.estado = 'vendido_pendiente_entrega'
     AND COALESCE(t.remito_salida, '') = '' AND d.mg_estado = 'inactivo_venta';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 28044 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 29597 AND d.numero_serie = '0012014' AND t.estado = 'entregado'
     AND t.remito_salida = 'RSS R 00004-00005354';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 29597 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE (t.id = 28956 AND d.numero_serie = 'F8810' AND t.estado = 'entregado' AND t.remito_salida = '28956')
      OR (t.id = 29023 AND d.numero_serie = 'MZJ5S121773' AND t.estado = 'alquilado' AND t.remito_salida = '29274');
  IF v <> 2 THEN RAISE EXCEPTION 'Las OS 28956 o 29023 cambiaron desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos WHERE id = 29399 AND remito_salida = 'RSS R 00004-0000400004741';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 29399 cambió desde el relevamiento'; END IF;
  SELECT COUNT(*) INTO v FROM delivery_orders
   WHERE order_number = 'OS-29399' AND remito_number = 'RSS R 00004-0000400004741';
  IF v <> 1 THEN RAISE EXCEPTION 'La orden OS-29399 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE (t.id = 29040 AND d.numero_interno = 'MG 3514' AND t.estado = 'alquilado' AND t.remito_salida = '29040')
      OR (t.id = 29117 AND d.numero_interno = 'MG 7471' AND t.estado = 'alquilado' AND COALESCE(t.remito_salida, '') = '' AND t.alquiler_remito = '26118')
      OR (t.id = 29118 AND d.numero_interno = 'MG 7358' AND t.estado = 'alquilado' AND COALESCE(t.remito_salida, '') = '' AND t.alquiler_remito = '26118');
  IF v <> 3 THEN RAISE EXCEPTION 'Las OS de Sicomed (29040, 29117, 29118) cambiaron desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 29436 AND d.numero_serie = '24504875' AND t.estado = 'diagnosticado'
     AND t.remito_ingreso = 'RIS R 00004-00004611' AND t.fecha_entrega IS NULL AND COALESCE(t.remito_salida, '') = ''
     AND COALESCE(t.resolucion, '') = '' AND t.serial_cambio IS NULL AND t.device_cambio_id IS NULL
     AND t.cambio_destino_viejo IS NULL AND NOT t.cambio_sin_entrega;
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 29436 cambió desde el relevamiento'; END IF;
  SELECT COUNT(*) INTO v FROM delivery_orders o LEFT JOIN delivery_order_items i ON i.order_id = o.id
   WHERE (o.ingreso_id = 29436 OR i.ingreso_id = 29436) AND o.status <> 'cancelado';
  IF v <> 0 THEN RAISE EXCEPTION 'La OS 29436 tiene una orden de entrega: resolverla por ahí'; END IF;
  SELECT COUNT(*) INTO v FROM devices WHERE UPPER(REGEXP_REPLACE(COALESCE(numero_serie, ''), '[^A-Za-z0-9]', '', 'g')) = '25394373';
  IF v <> 0 THEN RAISE EXCEPTION 'El Inogen 25394373 ya tiene ficha en NEXORA: revisar antes de registrar el cambio'; END IF;
END $$;

-- ============================================================================
-- 1) OS 29724: entregada el 10/09/2026 con el RSS R 00004-00005264
-- ============================================================================
\echo == 1) OS 29724 -> entregado y orden OS-29724 cerrada (esperado: UPDATE 1, INSERT 0 1, UPDATE 1, INSERT 0 1) ==
UPDATE ingresos
   SET estado = 'entregado',
       fecha_entrega = TIMESTAMPTZ '2026-09-10 12:00-03',
       remito_salida = 'RSS R 00004-00005264',
       factura_numero = 'B2-509',
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 29724;
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (29724, 'liberado', 'entregado', 2,
        'Entrega regularizada el 13/11/2026 con los remitos de ST: el CPAP salió el 10/09/2026 con el '
        || 'RSS R 00004-00005264 (firmado por el cliente y ya emitido en Bejerman) y la reparación se facturó '
        || 'con la FC B 00002-00000509 del 09/09/2026.');
UPDATE delivery_orders
   SET status = 'entregado_no_facturable',
       remito_number = 'RSS R 00004-00005264',
       remito_location = COALESCE(remito_location, 'recepcion'),
       remito_location_updated_by = COALESCE(remito_location_updated_by, 2),
       remito_location_updated_at = COALESCE(remito_location_updated_at, TIMESTAMPTZ '2026-09-10 12:00-03'),
       prepared_by_user_id = COALESCE(prepared_by_user_id, 2),
       delivered_by_user_id = COALESCE(delivered_by_user_id, 2),
       delivered_at = TIMESTAMPTZ '2026-09-10 12:00-03'
 WHERE order_number = 'OS-29724';
INSERT INTO delivery_order_events (order_id, actor_user_id, event_type, note, metadata)
SELECT id, 2, 'delivery_order_delivered',
       'Entrega regularizada el 13/11/2026: el equipo salió el 10/09/2026 con el RSS R 00004-00005264, '
       || 'emitido en Bejerman fuera de esta orden.',
       jsonb_build_object('remitoNumber', 'RSS R 00004-00005264', 'regularizationId', 'remitos-st-20261113')
  FROM delivery_orders WHERE order_number = 'OS-29724';

-- ============================================================================
-- 2) OS 28929: alquilada otra vez a ALCLA el 07/01/2026
-- ============================================================================
\echo == 2) OS 28929 -> alquilado (esperado: INSERT 0 1, UPDATE 1, UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (28929, 'ingresado', 'alquilado', 2,
        'Alquiler regularizado el 13/11/2026: ALCLA devolvió el cardiodesfibrilador con el RDN R 00001-00025867 '
        || 'del 05/01/2026 y volvió a salir alquilado con el RTN R 00001-00025879 del 07/01/2026. La fecha de ingreso '
        || 'decía 05/01/2025. El 04/09/2026 figura en ALCLA en el mantenimiento preventivo del remito 0001-00026410.');
UPDATE ingresos
   SET estado = 'alquilado',
       fecha_ingreso = fecha_ingreso + INTERVAL '1 year',
       alquilado = TRUE,
       alquiler_remito = 'RTN R 00001-00025879',
       remito_salida = COALESCE(NULLIF(remito_salida, ''), 'RTN R 00001-00025879'),
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28929;
UPDATE quotes SET estado = 'no_aplica' WHERE id = 8514 AND ingreso_id = 28929 AND estado = 'pendiente';

-- ============================================================================
-- 3) OS 28714: alquilada a PRAXAIR por MG BIO el 29/12/2025
-- ============================================================================
\echo == 3) OS 28714 -> alquilado (esperado: INSERT 0 1, UPDATE 1, UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (28714, 'ingresado', 'alquilado', 2,
        'Alquiler regularizado el 13/11/2026: DIAGNOSTIC MEDIC devolvió el equipo con el RDN R 00001-00025742 del '
        || '11/11/2025 y MG BIO lo alquiló a PRAXAIR con el RTN R 00001-00023887 del 29/12/2025. Después PRAXAIR lo '
        || 'devolvió con el RDA R 00001-00023970 del 23/07/2026; ese día se mandó a Respiflow para reparar con el '
        || 'remito manual 0001-00026329, junto con el Prisma Vent 32105721, y el 11/08/2026 volvió a PRAXAIR con el '
        || 'RTA R 00001-00023972 de MG BIO.');
UPDATE ingresos
   SET estado = 'alquilado',
       alquilado = TRUE,
       alquiler_remito = 'RTN R 00001-00023887',
       remito_salida = COALESCE(NULLIF(remito_salida, ''), 'RTN R 00001-00023887'),
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28714;
UPDATE quotes SET estado = 'no_aplica' WHERE id = 8499 AND ingreso_id = 28714 AND estado = 'pendiente';

-- ============================================================================
-- 4) OS 28044: venta a NOVAMED entregada con el RTN R 00001-00023778 de MG BIO
-- ============================================================================
\echo == 4) OS 28044 -> vendido_entregado (esperado: INSERT 0 1, UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (28044, 'vendido_pendiente_entrega', 'vendido_entregado', 2,
        'Entrega regularizada el 13/11/2026: el oxímetro se le vendió a NOVAMED y salió con el RTN R 00001-00023778 '
        || 'de MG BIO del 18/09/2025, como figura en la planilla de aportes a NOVAMED. El 03/06/2026 NOVAMED lo mandó '
        || 'a reparar (OS 29349).');
UPDATE ingresos
   SET estado = 'vendido_entregado',
       remito_salida = 'RTN R 00001-00023778',
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28044;

-- ============================================================================
-- 5) a 8) Remitos y fechas de salida de OS ya cerradas (el historial de cambios queda en audit.change_log)
-- ============================================================================
\echo == 5) OS 29597 (esperado: UPDATE 1) ==
UPDATE ingresos
   SET remito_salida = 'RSS R 00001-00026456',
       fecha_entrega = TIMESTAMPTZ '2026-09-01 12:00-03'
 WHERE id = 29597;

\echo == 6) OS 28956 y 29023 (esperado: UPDATE 2) ==
UPDATE ingresos
   SET remito_salida = 'RSS R 00001-00026274',
       fecha_entrega = TIMESTAMPTZ '2026-06-09 12:00-03'
 WHERE id IN (28956, 29023);

\echo == 7) OS 29399 y su orden (esperado: UPDATE 1, UPDATE 1) ==
UPDATE ingresos SET remito_salida = 'RSS R 00004-00004741' WHERE id = 29399;
UPDATE delivery_orders SET remito_number = 'RSS R 00004-00004741' WHERE order_number = 'OS-29399';

\echo == 8) Sicomed (esperado: UPDATE 1, UPDATE 1, UPDATE 1) ==
UPDATE ingresos SET remito_salida = 'R 00001-00025967 (manual)' WHERE id = 29040;
UPDATE ingresos SET remito_salida = 'R 00001-00026118 (manual)' WHERE id = 29117;
UPDATE ingresos SET remito_salida = 'R 00001-00026119 (manual)', alquiler_remito = '26119' WHERE id = 29118;

-- ============================================================================
-- 9) OS 29436: cambio por garantía del Inogen de SIED; el equipo viejo queda en el taller
-- ============================================================================
\echo == 9) OS 29436 -> entregado como cambio (esperado: INSERT 0 1, UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (29436, 'diagnosticado', 'entregado', 2,
        'Cambio por garantía regularizado el 13/11/2026: SIED recibió el 01/10/2026 un Inogen One Rove 6 nuevo '
        || '(N/S 25394373) con el RTN R 00004-00005386, emitido en Bejerman fuera de NEXORA. El equipo que entró con '
        || 'el RIS R 00004-00004611 (N/S 24504875) quedó en SEPID, en el taller, a la espera de su destino.');
UPDATE ingresos
   SET estado = 'entregado',
       fecha_entrega = TIMESTAMPTZ '2026-10-01 12:00-03',
       remito_salida = 'RTN R 00004-00005386',
       resolucion = 'cambio',
       serial_cambio = '25394373',
       device_cambio_id = NULL,
       cambio_destino_viejo = 'pendiente',
       cambio_fecha = TIMESTAMPTZ '2026-10-01 12:00-03',
       cambio_registrado_por = 2,
       cambio_sin_entrega = FALSE
 WHERE id = 29436;

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: OS ==
SELECT t.id, t.estado::text, t.presupuesto_estado::text AS presu,
       to_char(t.fecha_ingreso AT TIME ZONE 'America/Argentina/Buenos_Aires', 'YYYY-MM-DD') AS f_ing,
       to_char(t.fecha_entrega AT TIME ZONE 'America/Argentina/Buenos_Aires', 'YYYY-MM-DD HH24:MI') AS f_ent,
       COALESCE(t.remito_salida, '') AS remito, COALESCE(t.factura_numero, '') AS fc,
       COALESCE(t.alquiler_remito, '') AS alq_rem, t.ubicacion_id
  FROM ingresos t
 WHERE t.id IN (29724, 28929, 28714, 28044, 29597, 28956, 29023, 29399, 29040, 29117, 29118, 29436) ORDER BY t.id;
\echo == Control: cambio de la OS 29436 ==
SELECT id, estado, resolucion, serial_cambio, cambio_destino_viejo, cambio_sin_entrega, ubicacion_id
  FROM ingresos WHERE id = 29436;
\echo == Control: órdenes ==
SELECT order_number, status, remito_number,
       to_char(delivered_at AT TIME ZONE 'America/Argentina/Buenos_Aires', 'YYYY-MM-DD HH24:MI') AS entregada
  FROM delivery_orders WHERE order_number IN ('OS-29724', 'OS-29399') ORDER BY 1;
\echo == Control: equipos (ubicación y alquiler que copia el trigger) ==
SELECT d.id, d.numero_serie, d.ubicacion_id, d.alquilado, COALESCE(d.alquiler_a, '') AS alquiler_a
  FROM devices d WHERE d.id IN (SELECT device_id FROM ingresos WHERE id IN (29724, 28929, 28714)) ORDER BY d.id;
\echo == Control: mojibake en lo escrito (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT comentario AS txt FROM ingreso_events
   WHERE ts >= now() - INTERVAL '5 minutes' AND ticket_id IN (29724, 28929, 28714, 28044, 29436)
  UNION ALL SELECT note FROM delivery_order_events
   WHERE created_at >= now() - INTERVAL '5 minutes' AND metadata->>'regularizationId' = 'remitos-st-20261113'
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
