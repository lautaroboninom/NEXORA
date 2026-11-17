-- Regularización de la hoja manuscrita del 20/10/2026: "equipos que ya salieron entregados o alquilados".
-- Pedido del usuario 20/10/2026: "aplicá las cosas como está propuesto. Si lo encontrás vendido en algún
-- lado indicá eso en NEXORA también; toda la información de cualquier lado que puedas recuperar aplicala
-- en NEXORA. Los equipos que salieron a NOVAMED en su mayoría son ventas, sobre todo los concentradores."
--
-- Fuentes cruzadas: Bejerman (SBDASEP, SBDAMGBI, SBDANOVA), el sistema anterior
-- (Tablas2025 MG-SEPID 2.0.accdb), MADRE e HISTÓRICO DE BAJAS de MG BIO.
--
-- 1) Cinco OS de cliente entregadas en 2025 sin RSS. Prueba: la FC de la reparación cita la OS y el N/S,
--    el sistema anterior imprimió el remito de salida y las otras OS de la misma factura están entregadas.
--    Pasan a 'entregado' con la fecha del remito impreso, la factura y el remito; el presupuesto queda
--    aprobado (así figura en el sistema anterior; no se había migrado). El stock fantasma de STC se saca
--    aparte en Bejerman (scripts/ops/regularizar_hoja_entregados_bejerman_20261020.py).
-- 2) MG 4536 (MZJ5S121938): vendido el 08/07/2024 a ARIEL YACOBONE según el HISTÓRICO DE BAJAS (sin
--    comprobante en Bejerman). La OS 22970, entregada ese día, pasa de 'baja' a 'vendido_entregado'. La
--    OS 27420 (reparación de 03/2025 que mandó NOVAMED) estaba en un equipo duplicado sin serie (27420):
--    se pasa al equipo real y se borra el duplicado. La OS 28490 (reparación posterior) no se toca.
-- 3) MG 0884 (AirSep 5132438): vendido a NOVAMED (criterio del usuario). Sin comprobante en Bejerman de
--    SEPID ni de MG BIO; NOVAMED lo tiene en su stock desde el ENT 00000122 del 29/08/2025 (depósito
--    SOLUCIONES DOMICILIARIAS). La OS 27692 pasa a 'vendido_entregado' con presupuesto no_aplica.
-- 4) Konsung KSOC-5 de URBANI: la serie real es MC22040040014 (RT R 00004-00000864 y FC A 00002-00004983
--    del 15/06/2023, de SEPID a GUILLERMO URBANI); en NEXORA y en el sistema anterior faltaba un dígito.
-- 5) Job 1631 (traslado SAR -> STR de la OS 28200, bloqueado): queda sin efecto con la OS entregada.
--
-- Los eventos se registran con la hora de la corrida; la fecha real va en fecha_entrega, en la venta del
-- equipo y en el comentario. No dispara movimientos en Bejerman (los jobs sólo los encolan las vistas).
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_hoja_entregados_20261020_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: regularizar_hoja_entregados_20261020_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE entrega (
  ingreso_id integer PRIMARY KEY,
  device_id  integer NOT NULL,
  serie      text NOT NULL,
  quote_id   integer NOT NULL,
  fecha      date NOT NULL,
  remito     text NOT NULL,
  factura    text NOT NULL,
  comentario text NOT NULL
) ON COMMIT DROP;
INSERT INTO entrega VALUES
  (28075, 28075, 'MZJ5S121242', 4147, DATE '2025-07-22', 'RT 25226', 'FC A 00002-00007821',
   'Entrega regularizada el 20/10/2026: el equipo se entregó el 22/07/2025 con el RT 25226 del sistema anterior '
   || '(remito impreso ese día), citado en la FC A 00002-00007821 del 24/07/2025 por la reparación de esta OS. '
   || 'La OS 28074 de la misma factura se entregó el mismo día. No se emitió RSS.'),
  (28229, 28229, 'N5136762', 4155, DATE '2025-08-08', '28229', 'FC A 00002-00007944',
   'Entrega regularizada el 20/10/2026: remito de salida impreso en el sistema anterior el 08/08/2025; '
   || 'reparación facturada con la FC A 00002-00007944 del 11/08/2025, junto con la OS 28228 (entregada). '
   || 'No se emitió RSS.'),
  (28200, 18466, 'N5136761', 4152, DATE '2025-09-16', 'Remito sistema anterior 16/09/2025', 'FC A 00002-00008126',
   'Entrega regularizada el 20/10/2026: remito de salida impreso en el sistema anterior el 16/09/2025 (sin número '
   || 'registrado); reparación facturada con la FC A 00002-00008126 de esa fecha, junto con las OS 27069 '
   || '(entregada), 28399 y 28400. No se emitió RSS.'),
  (28399, 28399, 'N5136792', 4182, DATE '2025-09-16', 'Remito sistema anterior 16/09/2025', 'FC A 00002-00008126',
   'Entrega regularizada el 20/10/2026: remito de salida impreso en el sistema anterior el 16/09/2025 (sin número '
   || 'registrado); reparación facturada con la FC A 00002-00008126 de esa fecha, junto con las OS 27069 '
   || '(entregada), 28200 y 28400. No se emitió RSS.'),
  (28400, 28400, 'BUB0115490288', 4183, DATE '2025-09-16', 'Remito sistema anterior 16/09/2025', 'FC A 00002-00008126',
   'Entrega regularizada el 20/10/2026: remito de salida impreso en el sistema anterior el 16/09/2025 (sin número '
   || 'registrado); reparación facturada con la FC A 00002-00008126 de esa fecha, junto con las OS 27069 '
   || '(entregada), 28200 y 28399. No se emitió RSS.');

-- ============================================================================
-- Guardas: si algo cambió desde el relevamiento, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v
    FROM entrega e
    JOIN ingresos t ON t.id = e.ingreso_id AND t.device_id = e.device_id
    JOIN devices d ON d.id = t.device_id
    JOIN quotes q ON q.id = e.quote_id AND q.ingreso_id = e.ingreso_id
   WHERE t.estado = 'reparado'
     AND t.presupuesto_estado = 'presupuestado'
     AND COALESCE(t.remito_salida, '') = ''
     AND COALESCE(t.factura_numero, '') = ''
     AND t.fecha_entrega IS NULL
     AND t.device_cambio_id IS NULL
     AND UPPER(REPLACE(d.numero_serie, ' ', '')) = e.serie
     AND q.estado = 'presupuestado'
     AND (SELECT COUNT(*) FROM quotes q2 WHERE q2.ingreso_id = e.ingreso_id) = 1;
  IF v <> 5 THEN RAISE EXCEPTION 'Entregas: se esperaban 5 OS en condiciones y hay %', v; END IF;

  SELECT COUNT(*) INTO v FROM devices
   WHERE id = 20667 AND numero_interno = 'MG 4536' AND COALESCE(mg_estado, 'activo') = 'activo'
     AND numero_serie = 'MZJ5S121938';
  IF v <> 1 THEN RAISE EXCEPTION 'MG 4536: el equipo 20667 cambió'; END IF;
  SELECT COUNT(*) INTO v FROM ingresos
   WHERE id = 22970 AND device_id = 20667 AND estado = 'baja' AND fecha_entrega::date = DATE '2024-07-08';
  IF v <> 1 THEN RAISE EXCEPTION 'MG 4536: la OS 22970 cambió'; END IF;
  SELECT COUNT(*) INTO v FROM ingresos WHERE id = 27420 AND device_id = 27420 AND estado = 'entregado';
  IF v <> 1 THEN RAISE EXCEPTION 'MG 4536: la OS 27420 cambió'; END IF;
  SELECT COUNT(*) INTO v FROM devices
   WHERE id = 27420 AND COALESCE(TRIM(numero_serie), '') = '' AND COALESCE(TRIM(numero_interno), '') = '';
  IF v <> 1 THEN RAISE EXCEPTION 'MG 4536: el equipo duplicado 27420 cambió'; END IF;
  SELECT (SELECT COUNT(*) FROM ingresos WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM ingresos WHERE device_cambio_id = 27420)
       + (SELECT COUNT(*) FROM bejerman_sync_jobs WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM delivery_orders WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM delivery_order_items WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM delivery_order_item_partidas WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM device_mg_events WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM preventivo_planes WHERE device_id = 27420)
       + (SELECT COUNT(*) FROM preventivo_revision_items WHERE device_id = 27420)
    INTO v;
  IF v <> 1 THEN RAISE EXCEPTION 'MG 4536: el equipo 27420 tiene % referencias (se esperaba sólo la OS 27420)', v; END IF;

  SELECT COUNT(*) INTO v FROM devices
   WHERE id = 15587 AND numero_interno = 'MG 0884' AND COALESCE(mg_estado, 'activo') = 'activo'
     AND numero_serie = '5132438';
  IF v <> 1 THEN RAISE EXCEPTION 'MG 0884: el equipo 15587 cambió'; END IF;
  SELECT COUNT(*) INTO v FROM ingresos
   WHERE id = 27692 AND device_id = 15587 AND estado = 'ingresado' AND fecha_entrega IS NULL
     AND COALESCE(remito_salida, '') = ''
     AND id = (SELECT MAX(t.id) FROM ingresos t WHERE t.device_id = 15587)
     AND NOT EXISTS (SELECT 1 FROM quotes q WHERE q.ingreso_id = 27692);
  IF v <> 1 THEN RAISE EXCEPTION 'MG 0884: la OS 27692 cambió'; END IF;

  SELECT COUNT(*) INTO v FROM devices WHERE id = 28127 AND numero_serie = 'MC2200040014';
  IF v <> 1 THEN RAISE EXCEPTION 'Konsung: el equipo 28127 cambió'; END IF;
  SELECT COUNT(*) INTO v FROM devices WHERE UPPER(REPLACE(REPLACE(numero_serie, ' ', ''), '-', '')) = 'MC22040040014';
  IF v <> 0 THEN RAISE EXCEPTION 'Konsung: ya hay un equipo con la serie MC22040040014'; END IF;

  SELECT COUNT(*) INTO v FROM bejerman_sync_jobs WHERE id = 1631 AND ingreso_id = 28200 AND status = 'blocked';
  IF v <> 1 THEN RAISE EXCEPTION 'El job 1631 cambió'; END IF;
END $$;

\echo == Respaldo del equipo duplicado 27420 (para la reversión) ==
SELECT row_to_json(d) FROM devices d WHERE d.id = 27420;

-- ============================================================================
-- 1) Entregas de clientes
-- ============================================================================
\echo == 1a) OS -> entregado (esperado: UPDATE 5) ==
UPDATE ingresos t
   SET estado = 'entregado',
       fecha_entrega = (e.fecha + TIME '12:00') AT TIME ZONE 'America/Argentina/Buenos_Aires',
       remito_salida = e.remito,
       factura_numero = e.factura,
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
  FROM entrega e
 WHERE t.id = e.ingreso_id;

\echo == 1b) Historial (esperado: INSERT 0 5) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
SELECT e.ingreso_id, 'reparado', 'entregado', 2, e.comentario FROM entrega e;

\echo == 1c) Presupuesto aprobado, como en el sistema anterior (esperado: UPDATE 5) ==
UPDATE quotes q
   SET estado = 'aprobado',
       autorizado_por = COALESCE(NULLIF(q.autorizado_por, ''), 'Aprobado en el sistema anterior')
  FROM entrega e
 WHERE q.id = e.quote_id;

-- ============================================================================
-- 2) MG 4536 vendido a ARIEL YACOBONE
-- ============================================================================
\echo == 2a) OS 27420 al equipo real y baja del duplicado (esperado: UPDATE 1 y DELETE 1) ==
UPDATE ingresos SET device_id = 20667 WHERE id = 27420 AND device_id = 27420;
DELETE FROM devices WHERE id = 27420;

\echo == 2b) Venta del equipo (esperado: UPDATE 1) ==
UPDATE devices
   SET mg_estado = 'inactivo_venta',
       mg_inactivo_desde = TIMESTAMPTZ '2024-07-08 12:00-03',
       mg_venta_fecha = TIMESTAMPTZ '2024-07-08 12:00-03',
       mg_venta_factura_numero = NULL,
       mg_venta_remito_numero = NULL,
       mg_venta_observaciones = 'Regularización 20/10/2026: HISTÓRICO DE BAJAS de MG BIO, venta del 08/07/2024 a ARIEL, '
         || 'sin remito ni factura en Bejerman. Después lo mandó a reparar NOVAMED (OS 27420 y 28490), que lo tiene '
         || 'en su stock (depósito CLIDOMINT).',
       mg_venta_usuario_id = 2,
       mg_venta_customer_id = 18,
       alquilado = FALSE,
       alquiler_a = NULL
 WHERE id = 20667;

\echo == 2c) Evento de venta (esperado: INSERT 0 1) ==
INSERT INTO device_mg_events (device_id, accion, numero_interno_snapshot, fecha_evento, factura_numero, remito_numero,
                              observaciones, usuario_id, ingreso_id, venta_customer_id, source)
SELECT 20667, 'venta', 'MG 4536', TIMESTAMPTZ '2024-07-08 12:00-03', NULL, NULL, d.mg_venta_observaciones, 2, 22970, 18, 'equipos'
  FROM devices d WHERE d.id = 20667;

\echo == 2d) OS 22970 baja -> vendido_entregado (esperado: INSERT 0 1 y UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (22970, 'baja', 'vendido_entregado', 2,
        'Venta regularizada el 20/10/2026: según el HISTÓRICO DE BAJAS de MG BIO el MG 4536 se vendió el 08/07/2024 '
        || 'a ARIEL (cliente ARIEL YACOBONE), la fecha de entrega de esta OS. Figuraba como baja.');
UPDATE ingresos
   SET estado = 'vendido_entregado',
       alquilado = FALSE, alquiler_a = NULL, alquiler_remito = NULL, alquiler_fecha = NULL
 WHERE id = 22970;

-- ============================================================================
-- 3) MG 0884 vendido a NOVAMED
-- ============================================================================
\echo == 3a) OS 27692 -> vendido_entregado (esperado: INSERT 0 1 y UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (27692, 'ingresado', 'vendido_entregado', 2,
        'Venta regularizada el 20/10/2026: el equipo salió vendido a NOVAMED, que lo tiene en su stock desde el '
        || '29/08/2025 (depósito SOLUCIONES DOMICILIARIAS, ENT 00000122 de su Bejerman). Sin remito ni factura de '
        || 'venta en Bejerman de SEPID ni de MG BIO.');
UPDATE ingresos
   SET estado = 'vendido_entregado',
       fecha_entrega = TIMESTAMPTZ '2025-08-29 12:00-03',
       alquilado = FALSE, alquiler_a = NULL, alquiler_remito = NULL, alquiler_fecha = NULL,
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 27692;

\echo == 3b) Presupuesto no_aplica por quotes (esperado: INSERT 0 1) ==
INSERT INTO quotes (ingreso_id, version_num, estado) VALUES (27692, 1, 'no_aplica');

\echo == 3c) Venta del equipo (esperado: UPDATE 1) ==
UPDATE devices
   SET mg_estado = 'inactivo_venta',
       mg_inactivo_desde = TIMESTAMPTZ '2025-08-29 12:00-03',
       mg_venta_fecha = TIMESTAMPTZ '2025-08-29 12:00-03',
       mg_venta_factura_numero = NULL,
       mg_venta_remito_numero = NULL,
       mg_venta_observaciones = 'Regularización 20/10/2026: venta a NOVAMED sin comprobante en Bejerman (ni SEPID ni '
         || 'MG BIO). NOVAMED lo mandó a reparar el 19/05/2025 (OS 27692) y lo tiene en su stock desde el 29/08/2025 '
         || '(depósito SOLUCIONES DOMICILIARIAS, ENT 00000122).',
       mg_venta_usuario_id = 2,
       mg_venta_customer_id = 12,
       alquilado = FALSE,
       alquiler_a = NULL,
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 15587;

\echo == 3d) Evento de venta (esperado: INSERT 0 1) ==
INSERT INTO device_mg_events (device_id, accion, numero_interno_snapshot, fecha_evento, factura_numero, remito_numero,
                              observaciones, usuario_id, ingreso_id, venta_customer_id, source)
SELECT 15587, 'venta', 'MG 0884', TIMESTAMPTZ '2025-08-29 12:00-03', NULL, NULL, d.mg_venta_observaciones, 2, 27692, 12, 'equipos'
  FROM devices d WHERE d.id = 15587;

-- ============================================================================
-- 4) Serie real del Konsung de URBANI
-- ============================================================================
\echo == 4) MC2200040014 -> MC22040040014 (esperado: UPDATE 1) ==
UPDATE devices SET numero_serie = 'MC22040040014' WHERE id = 28127 AND numero_serie = 'MC2200040014';

-- ============================================================================
-- 5) Job 1631 sin efecto
-- ============================================================================
\echo == 5) Job 1631 -> cancelled (esperado: UPDATE 1) ==
UPDATE bejerman_sync_jobs
   SET status = 'cancelled',
       last_error = COALESCE(last_error, '') || ' | Cancelado el 20/10/2026: la OS 28200 se cerró como entregada '
                    || '(FC A 00002-00008126); el traslado ya no corresponde.'
 WHERE id = 1631 AND status = 'blocked';

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: OS ==
SELECT t.id, t.device_id, t.estado::text, t.presupuesto_estado::text AS presu, to_char(t.fecha_entrega, 'YYYY-MM-DD') AS f_ent,
       COALESCE(t.remito_salida, '') AS remito, COALESCE(t.factura_numero, '') AS factura, t.ubicacion_id
  FROM ingresos t WHERE t.id IN (28075, 28229, 28200, 28399, 28400, 22970, 27420, 28490, 27692) ORDER BY t.id;
\echo == Control: equipos ==
SELECT d.id, d.numero_serie, COALESCE(d.numero_interno, '') AS mg, d.mg_estado, to_char(d.mg_venta_fecha, 'YYYY-MM-DD') AS venta,
       COALESCE(d.mg_venta_customer_id::text, '') AS comprador, d.alquilado, d.ubicacion_id
  FROM devices d WHERE d.id IN (18466, 28229, 28399, 28400, 28075, 20667, 15587, 28127, 27420) ORDER BY d.id;
\echo == Control: eventos nuevos ==
SELECT ticket_id, de_estado::text, a_estado::text, usuario_id FROM ingreso_events
 WHERE ts >= now() - INTERVAL '1 minute' AND ticket_id IN (28075, 28229, 28200, 28399, 28400, 22970, 27692) ORDER BY ticket_id;
SELECT device_id, accion, numero_interno_snapshot, to_char(fecha_evento, 'YYYY-MM-DD') AS f, ingreso_id, venta_customer_id
  FROM device_mg_events WHERE device_id IN (20667, 15587) ORDER BY device_id;
\echo == Control: job 1631 ==
SELECT id, status FROM bejerman_sync_jobs WHERE id = 1631;
\echo == Control: mojibake en lo escrito (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT comentario AS txt FROM ingreso_events WHERE ts >= now() - INTERVAL '1 minute' AND ticket_id IN (28075, 28229, 28200, 28399, 28400, 22970, 27692)
  UNION ALL SELECT mg_venta_observaciones FROM devices WHERE id IN (20667, 15587)
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
