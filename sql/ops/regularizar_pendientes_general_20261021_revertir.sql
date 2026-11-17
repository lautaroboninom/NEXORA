-- Reversión de regularizar_pendientes_general_20261021_aplicar.sql.
-- Deja NEXORA como estaba. Los movimientos de Bejerman de las OS 29600 y 28727 se revierten aparte.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_pendientes_general_20261021_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

\echo == 1) OS 28273 vuelve a reparado ==
UPDATE ingresos SET estado = 'reparado', fecha_entrega = NULL, remito_salida = NULL, factura_numero = NULL, ubicacion_id = 1
 WHERE id = 28273 AND estado = 'entregado';
DELETE FROM ingreso_events WHERE ticket_id = 28273 AND a_estado = 'entregado' AND comentario LIKE 'Entrega regularizada el 21/10/2026%';
UPDATE quotes SET estado = 'presupuestado', autorizado_por = NULL
 WHERE id = 4163 AND estado = 'aprobado' AND autorizado_por = 'Aprobado en el sistema anterior';

\echo == 2) OS 29600 vuelve a ingresado ==
DELETE FROM quotes WHERE ingreso_id = 29600 AND version_num = 1 AND estado = 'no_aplica';
UPDATE ingresos
   SET estado = 'ingresado', alquilado = FALSE, alquiler_a = NULL, alquiler_remito = NULL, alquiler_fecha = NULL,
       remito_salida = NULL, ubicacion_id = 1, presupuesto_estado = 'pendiente'
 WHERE id = 29600 AND estado = 'alquilado';
DELETE FROM ingreso_events WHERE ticket_id = 29600 AND a_estado = 'alquilado' AND comentario LIKE 'Alquiler regularizado el 21/10/2026%';

\echo == 3-4) Bajas vuelven a ingresado ==
DELETE FROM quotes WHERE ingreso_id IN (28727, 29490, 29491, 29492, 29493, 29494, 29495) AND version_num = 1 AND estado = 'no_aplica';
UPDATE ingresos SET estado = 'ingresado', ubicacion_id = 1, presupuesto_estado = 'pendiente'
 WHERE id IN (28727, 29490, 29491, 29492, 29493, 29494, 29495) AND estado = 'baja';
DELETE FROM ingreso_events
 WHERE ticket_id IN (28727, 29490, 29491, 29492, 29493, 29494, 29495) AND a_estado = 'baja'
   AND comentario LIKE 'Baja regularizada el 21/10/2026%';
UPDATE devices SET numero_interno = 'MG 0160' WHERE id = 28732 AND numero_interno = 'MG 1620';

\echo == 5) Ventas: los equipos vuelven a activos ==
UPDATE devices
   SET mg_estado = 'activo', mg_inactivo_desde = NULL, mg_venta_fecha = NULL, mg_venta_factura_numero = NULL,
       mg_venta_remito_numero = NULL, mg_venta_observaciones = NULL, mg_venta_usuario_id = NULL, mg_venta_customer_id = NULL
 WHERE id IN (22987, 28957, 21289, 23936, 29340) AND mg_estado = 'inactivo_venta'
   AND mg_venta_observaciones LIKE 'Regularización 21/10/2026%';
UPDATE devices SET numero_interno = NULL WHERE id = 29340 AND numero_interno = 'MG 4797';
DELETE FROM device_mg_events
 WHERE device_id IN (22987, 28957, 21289, 23936, 29340) AND accion = 'venta' AND observaciones LIKE 'Regularización 21/10/2026%';
UPDATE ingresos SET estado = 'vendido_pendiente_entrega', fecha_entrega = NULL, ubicacion_id = 1
 WHERE id = 26053 AND estado = 'vendido_entregado';
DELETE FROM ingreso_events WHERE ticket_id = 26053 AND a_estado = 'vendido_entregado' AND comentario LIKE 'Venta regularizada el 21/10/2026%';

\echo == 6) OS 28951: vuelve la fecha anterior ==
UPDATE ingresos SET fecha_ingreso = fecha_ingreso - INTERVAL '1 year'
 WHERE id = 28951 AND fecha_ingreso::date = DATE '2026-01-08';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
