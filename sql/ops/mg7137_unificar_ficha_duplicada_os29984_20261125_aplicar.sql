-- Unificación de la ficha duplicada del MG 7137 (25/11/2026).
--
-- Qué pasó: el 25/11 a las 14:03, recepción ingresó el CPAP BMC «CPAP G1» N/S CSX1881K184,
-- MG 7137, que devolvía GRIFFO DAMIAN EZEQUIEL (baja de alquiler, RDA 00004-00005746). La
-- validación del remito lo rechazaba porque comparaba el tipo que el catálogo le da al modelo
-- («Calentador humidificador»: el modelo «CPAP G1» es el humidificador de esa línea) con el de la
-- ficha (CPAP). Para poder emitir, recepción sacó el MG. Sin él, el alta buscó sólo por serie y
-- creó la ficha 29745, cargada como humidificador, con la OS 29984.
--
-- Qué hace: la OS 29984 pasa a la ficha original 24531 y la 29745 se borra. Al mover la OS, el
-- trigger sync_device_snapshot deja la 24531 como la habría dejado el alta: sin alquiler y en la
-- ubicación de la OS nueva, igual que a las dos bombas del mismo RDA. La OS de alquiler 24531 no
-- se toca. El RDA tampoco: Bejerman tomó el artículo de la partida (1103004).
--
-- Ensayo (termina en ROLLBACK): psql -U sepid -d servicio_tecnico < este_archivo
-- Aplicar:                       psql -U sepid -d servicio_tecnico -v confirmar=1 < este_archivo
-- Reversión: mg7137_unificar_ficha_duplicada_os29984_20261125_revertir.sql

\set ON_ERROR_STOP on
\if :{?confirmar}
\else
  \set confirmar 0
\endif

BEGIN;
SET LOCAL statement_timeout = '30s';

-- 0. Guardas: todo tiene que estar como se vio el 25/11/2026; si algo cambió, no se toca nada.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM devices
                  WHERE id = 24531 AND numero_serie = 'CSX1881K184' AND numero_interno = 'MG 7137'
                    AND model_id = 58 AND tipo_equipo = 'CPAP') THEN
    RAISE EXCEPTION 'La ficha 24531 no está como se vio el 25/11: no se aplica nada.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM devices
                  WHERE id = 29745 AND numero_serie = 'CSX1881K184'
                    AND NULLIF(BTRIM(numero_interno), '') IS NULL AND model_id = 58) THEN
    RAISE EXCEPTION 'La ficha 29745 no está como se vio el 25/11: no se aplica nada.';
  END IF;
  IF (SELECT array_agg(id ORDER BY id) FROM ingresos WHERE device_id = 29745) IS DISTINCT FROM ARRAY[29984] THEN
    RAISE EXCEPTION 'La ficha 29745 tiene otras OS además de la 29984: no se aplica nada.';
  END IF;
  IF (SELECT array_agg(id ORDER BY id) FROM ingresos WHERE device_id = 24531) IS DISTINCT FROM ARRAY[24531] THEN
    RAISE EXCEPTION 'La ficha 24531 tiene OS que no se vieron el 25/11: no se aplica nada.';
  END IF;
  IF EXISTS (SELECT 1 FROM bejerman_sync_jobs WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM device_mg_events WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM preventivo_planes WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM preventivo_revision_items WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM delivery_orders WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM delivery_order_items WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM delivery_order_item_partidas WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM delivery_order_received_devices WHERE device_id = 29745)
     OR EXISTS (SELECT 1 FROM ingresos WHERE device_cambio_id = 29745) THEN
    RAISE EXCEPTION 'Hay datos colgando de la ficha 29745: no se aplica nada.';
  END IF;
END $$;

-- 1. La OS pasa a la ficha original.
UPDATE ingresos SET device_id = 24531 WHERE id = 29984 AND device_id = 29745;

-- 2. La ficha duplicada, que ya no tiene nada colgado.
DELETE FROM devices WHERE id = 29745;

-- 3. Verificación.
\echo '=== Ficha que queda'
SELECT d.id, d.numero_interno, d.numero_serie, d.tipo_equipo, mo.nombre AS modelo, c.razon_social AS cliente,
       d.alquilado, d.alquiler_a, d.ubicacion_id,
       (SELECT string_agg(i.id::text || ':' || i.estado::text, ' ' ORDER BY i.id)
          FROM ingresos i WHERE i.device_id = d.id) AS os
  FROM devices d
  LEFT JOIN models mo ON mo.id = d.model_id
  LEFT JOIN customers c ON c.id = d.customer_id
 WHERE d.id = 24531;
\echo '=== Fichas con la serie CSX1881K184 (tiene que quedar una sola)'
SELECT id, numero_interno, tipo_equipo
  FROM devices
 WHERE REPLACE(REPLACE(UPPER(COALESCE(numero_serie, '')), ' ', ''), '-', '') = 'CSX1881K184'
 ORDER BY id;

\if :confirmar
COMMIT;
\echo 'APLICADO'
\else
ROLLBACK;
\echo 'ENSAYO: no quedó nada aplicado (ROLLBACK)'
\endif
