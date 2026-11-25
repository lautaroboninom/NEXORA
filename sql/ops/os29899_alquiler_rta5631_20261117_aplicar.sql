-- OS 29899 (MG 3012, Meditech G3G, partida G3GL70095): salió alquilada a SIED y NEXORA no se enteró.
--
-- Qué pasó, según Bejerman (SBDASEP):
--   14/10/2026  RDA R 00001-00026498 de ALCLA          -> STR  (ingreso de esta OS)
--   20/10/2026  SAL/ENT 00129899 STR -> STL             (reparada y liberada a la estantería)
--   05/11/2026  RTA R 00004-00005631 a SIED             STL -1  (alquiler: el RTA se hizo directo en Bejerman,
--                                                         sin orden de entrega en NEXORA)
--   17/11/2026  RDA R 00004-00005691 de SIED            -> STR  (vuelve: OS 29959)
-- La OS quedó en «reparado», en Estantería de Alquiler y sin datos de alquiler.
--
-- Este script hace lo mismo que `_sync_rental_ingresos_delivery` (delivery_orders.py) al
-- registrar un RTA, igual que quedó la OS 29821 del mismo equipo con el RTA 00004-00005430:
-- estado «alquilado», cliente, remito y fecha del comprobante, ubicación «-» y el evento.
-- No toca la ficha del equipo: su último ingreso es la OS 29959 y el trigger de snapshot
-- la sigue tomando de ahí.
--
-- Aplicado en producción el 18/11/2026 a las 09:08 (evento 100203). La ficha del equipo siguió
-- tomando los datos de la OS 29959: no alquilado, en Taller.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Para deshacerlo: os29899_alquiler_rta5631_20261117_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

DO $$
DECLARE
  n integer;
  dash_id integer;
BEGIN
  SELECT id INTO dash_id FROM locations WHERE nombre = '-' ORDER BY id LIMIT 1;
  IF dash_id IS NULL THEN
    RAISE EXCEPTION 'No existe la ubicación «-».';
  END IF;
  IF (SELECT razon_social FROM customers WHERE id = 194) IS DISTINCT FROM 'SIED SERVICIO INTEGRAL DOMICILIARIO SRL' THEN
    RAISE EXCEPTION 'El cliente 194 no es SIED.';
  END IF;
  IF EXISTS (SELECT 1 FROM ingresos WHERE alquiler_remito = 'RTA R 00004-00005631' OR remito_salida = 'RTA R 00004-00005631') THEN
    RAISE EXCEPTION 'El RTA R 00004-00005631 ya está cargado en alguna OS.';
  END IF;

  UPDATE ingresos
     SET estado = 'alquilado',
         alquilado = TRUE,
         alquiler_a = 'SIED SERVICIO INTEGRAL DOMICILIARIO SRL',
         alquiler_remito = 'RTA R 00004-00005631',
         remito_salida = 'RTA R 00004-00005631',
         alquiler_fecha = DATE '2026-11-05',
         ubicacion_id = dash_id
   WHERE id = 29899
     AND device_id = 15324
     AND estado = 'reparado'
     AND COALESCE(alquilado, FALSE) = FALSE
     AND COALESCE(alquiler_remito, '') = ''
     AND COALESCE(remito_salida, '') = '';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 1 THEN
    RAISE EXCEPTION 'La OS 29899 cambió desde la auditoría (filas actualizadas: %).', n;
  END IF;

  -- Sólo `ticket_id`: en producción `ingreso_events.ingreso_id` es una columna generada.
  INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
  VALUES (
    29899, 'reparado', 'alquilado', NULL,
    'Alquiler registrado por RTA Bejerman RTA R 00004-00005631 (05/11/2026). '
    || 'Regularización 17/11: el RTA se hizo directo en Bejerman.'
  );
END
$$;

\echo '=== Resultado ==='
SELECT t.id, t.estado, t.alquilado, t.alquiler_a, t.alquiler_remito, t.alquiler_fecha, t.remito_salida, l.nombre AS ubicacion
  FROM ingresos t LEFT JOIN locations l ON l.id = t.ubicacion_id
 WHERE t.id IN (29821, 29899, 29959) ORDER BY t.id;
SELECT d.id, d.numero_interno, d.alquilado, d.alquiler_a, l.nombre AS ubicacion_ficha
  FROM devices d LEFT JOIN locations l ON l.id = d.ubicacion_id WHERE d.id = 15324;
SELECT id, ts, de_estado, a_estado, comentario FROM ingreso_events WHERE ticket_id = 29899 ORDER BY ts, id;
