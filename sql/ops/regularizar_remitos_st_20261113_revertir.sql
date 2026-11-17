-- Deshace regularizar_remitos_st_20261113_aplicar.sql: vuelve cada campo al valor que tenía en el
-- relevamiento (dump del 13/11/2026 01:30) y borra los eventos que agregó ese script.
-- No toca Bejerman.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_remitos_st_20261113_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM ingresos
   WHERE (id = 29724 AND estado = 'entregado' AND remito_salida = 'RSS R 00004-00005264')
      OR (id = 28929 AND estado = 'alquilado' AND alquiler_remito = 'RTN R 00001-00025879')
      OR (id = 28714 AND estado = 'alquilado' AND alquiler_remito = 'RTN R 00001-00023887')
      OR (id = 28044 AND estado = 'vendido_entregado' AND remito_salida = 'RTN R 00001-00023778')
      OR (id = 29436 AND estado = 'entregado' AND remito_salida = 'RTN R 00004-00005386' AND resolucion = 'cambio');
  IF v <> 5 THEN RAISE EXCEPTION 'Las OS no están como las dejó el script de aplicar (% de 5)', v; END IF;
END $$;

\echo == OS 29724 y orden OS-29724 ==
UPDATE ingresos
   SET estado = 'liberado', fecha_entrega = NULL, remito_salida = NULL, factura_numero = NULL, ubicacion_id = 1
 WHERE id = 29724;
UPDATE delivery_orders
   SET status = 'armado_pendiente_entrega', remito_number = NULL, remito_location = NULL,
       remito_location_updated_by = NULL, remito_location_updated_at = NULL,
       prepared_by_user_id = NULL, delivered_by_user_id = NULL, delivered_at = NULL
 WHERE order_number = 'OS-29724';
DELETE FROM delivery_order_events
 WHERE metadata->>'regularizationId' = 'remitos-st-20261113'
   AND order_id = (SELECT id FROM delivery_orders WHERE order_number = 'OS-29724');

\echo == OS 28929 ==
UPDATE ingresos
   SET estado = 'ingresado', fecha_ingreso = TIMESTAMPTZ '2025-01-05 00:00-03', alquiler_remito = '25879',
       remito_salida = NULL, ubicacion_id = 10
 WHERE id = 28929;
UPDATE quotes SET estado = 'pendiente' WHERE id = 8514 AND ingreso_id = 28929 AND estado = 'no_aplica';

\echo == OS 28714 ==
UPDATE ingresos
   SET estado = 'ingresado', alquiler_remito = '23887', remito_salida = NULL, ubicacion_id = 10
 WHERE id = 28714;
UPDATE quotes SET estado = 'pendiente' WHERE id = 8499 AND ingreso_id = 28714 AND estado = 'no_aplica';

\echo == OS 28044 ==
UPDATE ingresos SET estado = 'vendido_pendiente_entrega', remito_salida = NULL, ubicacion_id = 10 WHERE id = 28044;

\echo == Remitos y fechas ==
UPDATE ingresos SET remito_salida = 'RSS R 00004-00005354', fecha_entrega = TIMESTAMPTZ '2026-09-10 21:00-03' WHERE id = 29597;
UPDATE ingresos SET remito_salida = '28956', fecha_entrega = TIMESTAMPTZ '2026-06-08 21:00-03' WHERE id = 28956;
UPDATE ingresos SET remito_salida = '29274', fecha_entrega = TIMESTAMPTZ '2026-06-08 21:00-03' WHERE id = 29023;
UPDATE ingresos SET remito_salida = 'RSS R 00004-0000400004741' WHERE id = 29399;
UPDATE delivery_orders SET remito_number = 'RSS R 00004-0000400004741' WHERE order_number = 'OS-29399';
UPDATE ingresos SET remito_salida = '29040' WHERE id = 29040;
UPDATE ingresos SET remito_salida = NULL WHERE id = 29117;
UPDATE ingresos SET remito_salida = NULL, alquiler_remito = '26118' WHERE id = 29118;

\echo == OS 29436 ==
UPDATE ingresos
   SET estado = 'diagnosticado', fecha_entrega = NULL, remito_salida = NULL, resolucion = NULL,
       serial_cambio = NULL, device_cambio_id = NULL, cambio_destino_viejo = NULL, cambio_fecha = NULL,
       cambio_registrado_por = NULL, cambio_sin_entrega = FALSE
 WHERE id = 29436;

\echo == Eventos agregados por el script de aplicar ==
DELETE FROM ingreso_events
 WHERE ticket_id IN (29724, 28929, 28714, 28044, 29436)
   AND usuario_id = 2
   AND comentario LIKE '% regularizad_ el 13/11/2026%';

\echo == Control ==
SELECT t.id, t.estado::text, t.presupuesto_estado::text AS presu, COALESCE(t.remito_salida, '') AS remito,
       COALESCE(t.alquiler_remito, '') AS alq_rem, t.ubicacion_id
  FROM ingresos t
 WHERE t.id IN (29724, 28929, 28714, 28044, 29597, 28956, 29023, 29399, 29040, 29117, 29118, 29436) ORDER BY t.id;

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
