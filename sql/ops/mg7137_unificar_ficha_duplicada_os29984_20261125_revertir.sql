-- Reversión de mg7137_unificar_ficha_duplicada_os29984_20261125_aplicar.sql.
--
-- Repone la ficha 29745 con los valores que tenía el 25/11/2026 y le devuelve la OS 29984. El
-- trigger sync_device_snapshot sólo recalcula la ficha que recibe la OS, así que el alquiler de
-- la 24531 (GRIFFO DAMIAN, ubicación 10, como lo da su OS 24531) se repone a mano.
--
-- Ensayo (termina en ROLLBACK): psql -U sepid -d servicio_tecnico < este_archivo
-- Aplicar:                       psql -U sepid -d servicio_tecnico -v confirmar=1 < este_archivo

\set ON_ERROR_STOP on
\if :{?confirmar}
\else
  \set confirmar 0
\endif

BEGIN;
SET LOCAL statement_timeout = '30s';

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM devices WHERE id = 29745) THEN
    RAISE EXCEPTION 'La ficha 29745 ya existe: no hay nada que revertir.';
  END IF;
  IF (SELECT array_agg(id ORDER BY id) FROM ingresos WHERE device_id = 24531) IS DISTINCT FROM ARRAY[24531, 29984] THEN
    RAISE EXCEPTION 'La ficha 24531 no tiene exactamente las OS 24531 y 29984: revisar antes de revertir.';
  END IF;
END $$;

-- devices.id es GENERATED ALWAYS: reponer la ficha con su número exige OVERRIDING SYSTEM VALUE.
INSERT INTO devices (id, customer_id, marca_id, model_id, numero_serie, propietario, n_de_control, alquilado,
                     alquiler_a, numero_interno, tipo_equipo, variante, garantia_vence, ubicacion_id,
                     propietario_nombre, propietario_contacto, propietario_doc, mg_estado, mg_inactivo_desde,
                     mg_venta_fecha, mg_venta_factura_numero, mg_venta_remito_numero, mg_venta_observaciones,
                     mg_venta_usuario_id, mg_venta_customer_id, mg_venta_numero_alternativo)
OVERRIDING SYSTEM VALUE
VALUES (29745, 54, 44, 58, 'CSX1881K184', NULL, NULL, false,
        NULL, NULL, 'Calentador humidificador', NULL, NULL, 1,
        NULL, NULL, NULL, 'activo', NULL,
        NULL, NULL, NULL, NULL,
        NULL, NULL, NULL);

UPDATE ingresos SET device_id = 29745 WHERE id = 29984 AND device_id = 24531;

UPDATE devices SET alquilado = true, alquiler_a = 'GRIFFO DAMIAN', ubicacion_id = 10 WHERE id = 24531;

\echo '=== Fichas después de revertir'
SELECT d.id, d.numero_interno, d.tipo_equipo, d.alquilado, d.alquiler_a, d.ubicacion_id,
       (SELECT string_agg(i.id::text || ':' || i.estado::text, ' ' ORDER BY i.id)
          FROM ingresos i WHERE i.device_id = d.id) AS os
  FROM devices d
 WHERE d.id IN (24531, 29745)
 ORDER BY d.id;

\if :confirmar
COMMIT;
\echo 'REVERTIDO'
\else
ROLLBACK;
\echo 'ENSAYO: no quedó nada revertido (ROLLBACK)'
\endif
