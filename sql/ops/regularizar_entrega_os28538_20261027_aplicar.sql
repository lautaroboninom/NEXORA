-- Regularización de la entrega de la OS 28538 (Covidien PB 560, N/S 40966F0527, AVIL SALUD S.R.L).
-- Pedido del usuario 27/10/2026: "Buscá este RSS y completalo".
--
-- No hay RSS en Bejerman (SBDASEP ni SBDAMGBI): la entrega es de 2025, antes de que NEXORA emitiera RSS.
-- Prueba de la salida:
--   - La OS 28537 (N/S 40966F0001, mismo cliente, mismo ingreso del 26/09/2025) se entregó el 21/10/2025
--     con el remito 28537.
--   - Las dos reparaciones se facturaron juntas con la FC A 00002-00008260 del 09/10/2025, que cita las dos
--     OS y los dos N/S.
--   - El equipo volvió a ingresar el 27/10/2026 con la OS 29909 (RIS R 00001-00026534).
-- La OS pasa a 'entregado' con la fecha de la OS 28537 y la factura. El stock fantasma de STC (ENT 00028538
-- del backfill de liberados del 08/06/2026, job 537) se saca aparte en Bejerman con
-- scripts/ops/regularizar_entrega_os28538_bejerman_20261027.py.
--
-- El trigger sync_device_snapshot toma la última OS del equipo (la 29909), así que la ficha del equipo no
-- cambia. No dispara movimientos en Bejerman (los jobs sólo los encolan las vistas).
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_entrega_os28538_20261027_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: regularizar_entrega_os28538_20261027_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

-- ============================================================================
-- Guardas: si algo cambió desde el relevamiento, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v
    FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 28538 AND t.device_id = 28584
     AND t.estado = 'liberado'
     AND t.presupuesto_estado = 'aprobado'
     AND t.resolucion = 'no_se_encontro_falla'
     AND t.device_cambio_id IS NULL
     AND t.fecha_entrega IS NULL
     AND COALESCE(t.remito_salida, '') = ''
     AND COALESCE(t.factura_numero, '') = ''
     AND d.numero_serie = '40966F0527';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 28538 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos
   WHERE id = 28537 AND estado = 'entregado' AND factura_numero = 'A2-8260'
     AND (fecha_entrega AT TIME ZONE 'America/Argentina/Buenos_Aires')::date = DATE '2025-10-21';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 28537 cambió desde el relevamiento'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos WHERE id = 29909 AND device_id = 28584 AND estado = 'ingresado';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 29909 (reingreso del equipo) cambió desde el relevamiento'; END IF;

  SELECT (SELECT COUNT(*) FROM delivery_orders WHERE ingreso_id = 28538)
       + (SELECT COUNT(*) FROM delivery_order_items WHERE ingreso_id = 28538)
    INTO v;
  IF v <> 0 THEN RAISE EXCEPTION 'La OS 28538 tiene una orden de entrega (% filas): resolverla por ahí', v; END IF;

  SELECT COUNT(*) INTO v FROM bejerman_sync_jobs
   WHERE ingreso_id = 28538 AND status NOT IN ('succeeded', 'cancelled');
  IF v <> 0 THEN RAISE EXCEPTION 'La OS 28538 tiene % jobs de Bejerman abiertos', v; END IF;
END $$;

\echo == 1) OS 28538 -> entregado (esperado: UPDATE 1) ==
UPDATE ingresos
   SET estado = 'entregado',
       fecha_entrega = (DATE '2025-10-21' + TIME '12:00') AT TIME ZONE 'America/Argentina/Buenos_Aires',
       remito_salida = 'Sin RSS: salió con la OS 28537',
       factura_numero = 'A2-8260',
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28538;

\echo == 2) Historial (esperado: INSERT 0 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (28538, 'liberado', 'entregado', 2,
        'Entrega regularizada el 27/10/2026: no hay RSS en Bejerman. El equipo salió junto con la OS 28537 '
        || '(N/S 40966F0001, mismo cliente), entregada el 21/10/2025 con el remito 28537; las dos reparaciones '
        || 'se facturaron juntas con la FC A 00002-00008260 del 09/10/2025. El equipo volvió a ingresar el '
        || '27/10/2026 con la OS 29909 (RIS R 00001-00026534). La unidad que figuraba en STC la había cargado '
        || 'el backfill de liberados del 08/06/2026 (ENT 00028538) y se saca aparte en Bejerman.');

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: OS ==
SELECT t.id, t.device_id, t.estado::text, t.presupuesto_estado::text AS presu,
       to_char(t.fecha_entrega AT TIME ZONE 'America/Argentina/Buenos_Aires', 'YYYY-MM-DD HH24:MI') AS f_ent,
       COALESCE(t.remito_salida, '') AS remito, COALESCE(t.factura_numero, '') AS factura, t.ubicacion_id
  FROM ingresos t WHERE t.id IN (28537, 28538, 29909) ORDER BY t.id;
\echo == Control: equipo 28584 (esperado: ubicación 1, sin alquiler) ==
SELECT d.id, d.numero_serie, d.ubicacion_id, d.alquilado FROM devices d WHERE d.id = 28584;
\echo == Control: evento nuevo ==
SELECT ticket_id, de_estado::text, a_estado::text, usuario_id FROM ingreso_events
 WHERE ts >= now() - INTERVAL '1 minute' AND ticket_id = 28538;
\echo == Control: mojibake en lo escrito (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT comentario AS txt FROM ingreso_events WHERE ts >= now() - INTERVAL '1 minute' AND ticket_id = 28538
  UNION ALL SELECT remito_salida FROM ingresos WHERE id = 28538
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
