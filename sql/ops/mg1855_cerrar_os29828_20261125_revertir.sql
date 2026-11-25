-- Reversión de mg1855_cerrar_os29828_20261125_aplicar.sql: la OS 29828 vuelve a la Estantería de Alquiler.
\set ON_ERROR_STOP on
BEGIN;
UPDATE ingresos
   SET estado = 'controlado_sin_defecto',
       ubicacion_id = (SELECT id FROM locations WHERE nombre = 'Estantería de Alquiler')
 WHERE id = 29828 AND estado = 'baja';
DELETE FROM ingreso_events
 WHERE ticket_id = 29828 AND a_estado = 'baja' AND comentario LIKE 'Regularización 25/11/2026:%';
COMMIT;
