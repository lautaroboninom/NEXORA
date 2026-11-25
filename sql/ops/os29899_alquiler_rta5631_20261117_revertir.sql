-- Deshace os29899_alquiler_rta5631_20261117_aplicar.sql: la OS 29899 vuelve a «reparado»,
-- en Estantería de Alquiler (id 5) y sin datos de alquiler, como estaba el 17/11/2026.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

DO $$
DECLARE
  n integer;
BEGIN
  UPDATE ingresos
     SET estado = 'reparado',
         alquilado = NULL,
         alquiler_a = NULL,
         alquiler_remito = NULL,
         remito_salida = NULL,
         alquiler_fecha = NULL,
         ubicacion_id = 5
   WHERE id = 29899
     AND estado = 'alquilado'
     AND alquiler_remito = 'RTA R 00004-00005631';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 1 THEN
    RAISE EXCEPTION 'La OS 29899 no está como la dejó el script de aplicar (filas: %).', n;
  END IF;

  DELETE FROM ingreso_events
   WHERE ticket_id = 29899
     AND a_estado = 'alquilado'
     AND comentario LIKE 'Alquiler registrado por RTA Bejerman RTA R 00004-00005631%';
END
$$;

\echo '=== Resultado ==='
SELECT t.id, t.estado, t.alquilado, t.alquiler_a, t.alquiler_remito, t.alquiler_fecha, t.remito_salida, l.nombre AS ubicacion
  FROM ingresos t LEFT JOIN locations l ON l.id = t.ubicacion_id
 WHERE t.id = 29899;
