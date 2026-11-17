-- Reversión de regularizar_hoja_entregados_20261020_aplicar.sql (hoja manuscrita del 20/10/2026).
-- Deja NEXORA como estaba antes de la corrida. Los movimientos de Bejerman se revierten aparte con
-- scripts/ops/regularizar_hoja_entregados_bejerman_20261020.py (REVERTIR=1).
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_hoja_entregados_20261020_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

\echo == 1) Entregas de clientes: vuelven a reparado con el presupuesto presupuestado ==
UPDATE ingresos
   SET estado = 'reparado', fecha_entrega = NULL, remito_salida = NULL, factura_numero = NULL, ubicacion_id = 1
 WHERE id IN (28075, 28229, 28200, 28399, 28400) AND estado = 'entregado';
DELETE FROM ingreso_events
 WHERE ticket_id IN (28075, 28229, 28200, 28399, 28400) AND a_estado = 'entregado'
   AND comentario LIKE 'Entrega regularizada el 20/10/2026%';
UPDATE quotes
   SET estado = 'presupuestado', autorizado_por = NULL
 WHERE id IN (4147, 4152, 4155, 4182, 4183) AND estado = 'aprobado' AND autorizado_por = 'Aprobado en el sistema anterior';

\echo == 2) MG 4536: sin venta, OS 22970 en baja y OS 27420 de vuelta en su equipo duplicado ==
INSERT INTO devices OVERRIDING SYSTEM VALUE
SELECT * FROM json_populate_record(NULL::devices,
  '{"id":27420,"customer_id":12,"marca_id":194,"model_id":1081,"numero_serie":null,"propietario":null,"n_de_control":null,"alquilado":false,"alquiler_a":null,"numero_interno":null,"tipo_equipo":"Concentrador de oxígeno","variante":null,"garantia_vence":null,"ubicacion_id":1,"propietario_nombre":null,"propietario_contacto":null,"propietario_doc":null,"mg_estado":"activo","mg_inactivo_desde":null,"mg_venta_fecha":null,"mg_venta_factura_numero":null,"mg_venta_remito_numero":null,"mg_venta_observaciones":null,"mg_venta_usuario_id":null,"mg_venta_customer_id":null,"mg_venta_numero_alternativo":null}');
UPDATE ingresos SET device_id = 27420 WHERE id = 27420 AND device_id = 20667;
UPDATE devices
   SET mg_estado = 'activo', mg_inactivo_desde = NULL, mg_venta_fecha = NULL, mg_venta_factura_numero = NULL,
       mg_venta_remito_numero = NULL, mg_venta_observaciones = NULL, mg_venta_usuario_id = NULL, mg_venta_customer_id = NULL
 WHERE id = 20667 AND mg_estado = 'inactivo_venta';
DELETE FROM device_mg_events
 WHERE device_id = 20667 AND accion = 'venta' AND observaciones LIKE 'Regularización 20/10/2026%';
DELETE FROM ingreso_events
 WHERE ticket_id = 22970 AND a_estado = 'vendido_entregado' AND comentario LIKE 'Venta regularizada el 20/10/2026%';
UPDATE ingresos SET estado = 'baja' WHERE id = 22970 AND estado = 'vendido_entregado';

\echo == 3) MG 0884: sin venta y OS 27692 en ingresado ==
DELETE FROM quotes WHERE ingreso_id = 27692 AND version_num = 1 AND estado = 'no_aplica';
UPDATE ingresos
   SET estado = 'ingresado', fecha_entrega = NULL, ubicacion_id = 1, presupuesto_estado = 'pendiente'
 WHERE id = 27692 AND estado = 'vendido_entregado';
DELETE FROM ingreso_events
 WHERE ticket_id = 27692 AND a_estado = 'vendido_entregado' AND comentario LIKE 'Venta regularizada el 20/10/2026%';
UPDATE devices
   SET mg_estado = 'activo', mg_inactivo_desde = NULL, mg_venta_fecha = NULL, mg_venta_factura_numero = NULL,
       mg_venta_remito_numero = NULL, mg_venta_observaciones = NULL, mg_venta_usuario_id = NULL, mg_venta_customer_id = NULL,
       ubicacion_id = 1
 WHERE id = 15587 AND mg_estado = 'inactivo_venta';
DELETE FROM device_mg_events
 WHERE device_id = 15587 AND accion = 'venta' AND observaciones LIKE 'Regularización 20/10/2026%';

\echo == 4) Konsung: vuelve la serie anterior ==
UPDATE devices SET numero_serie = 'MC2200040014' WHERE id = 28127 AND numero_serie = 'MC22040040014';

\echo == 5) Job 1631 vuelve a bloqueado ==
UPDATE bejerman_sync_jobs
   SET status = 'blocked', last_error = split_part(last_error, ' | Cancelado el 20/10/2026', 1)
 WHERE id = 1631 AND status = 'cancelled';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
