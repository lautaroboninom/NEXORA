-- OS 29957 (MG 1490) y OS 29958 (S 1403 / NM 0026): devolución de alquiler de SIMPLE SALUD
-- que salió a nombre de SIED.
--
-- Qué pasó: el 16/11/2026, en el alta en lote, la pantalla de ingreso reemplazó el cliente del
-- remito (SIMPLE SALUD, id 1598) por el de la ficha del segundo equipo (SIED, id 194). NEXORA
-- emitió el RDA R 00004-00005685 a SIED con los dos equipos y pasó la ficha del MG 1490 a SIED.
-- Ese RDA después se borró en Bejerman. Recepción hizo el RDA de papel R 00001-00026770 a
-- SIMPLE SALUD.
--
-- Este script deja NEXORA listo para registrar ese papel:
--   1. La ficha del MG 1490 vuelve a SIMPLE SALUD (la del S 1403 ya se corrigió el 17/11 a las 09:40).
--   2. Los procesos 905 y 906 dejan de apuntar al RDA borrado y quedan como registro fallido
--      del RDA R 00001-00026770, que es lo que `register_ris_batch` sabe retomar.
--   3. Las dos OS anotan el RDA R 00001-00026770.
-- Después se registra el papel en Bejerman con os29957_rda_simple_20261117_registrar.py
-- (python manage.py shell < archivo). `register_ris_batch` solo no alcanza: su ENT previo usa el
-- origen NEXORA-ING-<OS>, que ya había consumido la emisión del 16/11, y el importador de stock
-- de Bejerman lo rechaza («ya existe en la empresa debido a una importación anterior»). El
-- script da de alta el stock con un origen nuevo, como «Forzar ingreso de stock», y registra.
--
-- Aplicado en producción el 17/11/2026; el RDA se registró a las 10:57. Resultado: RDA R 00001-00026770 del
-- 16/11/2026 a SIMPLE SALUD SA con 5136295 (MG 1490) y S 1403 (NM 0026); ENT 95153995 y
-- 96068279 en STR; las dos partidas quedaron con stock 1 en STR.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Para deshacerlo (sólo antes de registrar en Bejerman): os29957_rda_simple_20261117_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

DO $$
DECLARE
  r record;
BEGIN
  IF (SELECT customer_id FROM devices WHERE id = 15622) IS DISTINCT FROM 194 THEN
    RAISE EXCEPTION 'La ficha 15622 (MG 1490) ya no está a nombre de SIED (194): revisar antes de aplicar.';
  END IF;
  IF (SELECT customer_id FROM devices WHERE id = 16718) IS DISTINCT FROM 1598 THEN
    RAISE EXCEPTION 'La ficha 16718 (S 1403) no está a nombre de SIMPLE SALUD (1598): revisar antes de aplicar.';
  END IF;
  IF (SELECT razon_social FROM customers WHERE id = 1598) IS DISTINCT FROM 'SIMPLE SALUD SA' THEN
    RAISE EXCEPTION 'El cliente 1598 no es SIMPLE SALUD SA.';
  END IF;
  FOR r IN SELECT * FROM bejerman_ingreso_remitos WHERE id IN (905, 906) LOOP
    IF r.status <> 'generated' OR r.remito_number IS DISTINCT FROM 'RDA R 00004-00005685' OR r.customer_code <> 'SIED' THEN
      RAISE EXCEPTION 'El proceso % no está como se esperaba (estado %, remito %, cliente %).',
        r.id, r.status, r.remito_number, r.customer_code;
    END IF;
  END LOOP;
  IF (SELECT count(*) FROM bejerman_ingreso_remitos WHERE id IN (905, 906) AND ingreso_id IN (29957, 29958)) <> 2 THEN
    RAISE EXCEPTION 'Los procesos 905 y 906 no son los de las OS 29957 y 29958.';
  END IF;
  IF EXISTS (
    SELECT 1 FROM bejerman_ingreso_remitos
     WHERE remito_number = 'RDA R 00001-00026770' OR manual_remito_number = 'RDA R 00001-00026770'
  ) THEN
    RAISE EXCEPTION 'NEXORA ya tiene el RDA R 00001-00026770 asociado a algún ingreso.';
  END IF;
END
$$;

UPDATE devices SET customer_id = 1598 WHERE id = 15622 AND customer_id = 194;

UPDATE bejerman_ingreso_remitos
   SET status = 'failed',
       document_mode = 'register',
       manual_remito_number = 'RDA R 00001-00026770',
       remito_number = NULL,
       comprobante_tipo = NULL,
       comprobante_letra = NULL,
       comprobante_pto_venta = NULL,
       comprobante_numero = NULL,
       customer_code = NULL,
       customer_name = NULL,
       generated_at = NULL,
       pdf_status = 'pending',
       last_error = 'El RDA R 00004-00005685 salió a SIED por error en el alta en lote del 16/11/2026 '
                    || 'y se borró en Bejerman. Se registra el RDA de papel R 00001-00026770 a SIMPLE SALUD.',
       request_payload = '{}'::jsonb,
       response_payload = jsonb_build_object(
         'correccion', 'OS 29957/29958: RDA a SIMPLE SALUD (17/11/2026)',
         'remitoAnterior', 'RDA R 00004-00005685',
         'clienteAnterior', 'SIED'
       ),
       updated_at = NOW()
 WHERE id IN (905, 906);

UPDATE ingresos SET remito_ingreso = 'RDA R 00001-00026770' WHERE id IN (29957, 29958);

\echo '=== Resultado ==='
SELECT d.id AS device_id, d.numero_interno, d.numero_serie, c.razon_social
  FROM devices d JOIN customers c ON c.id = d.customer_id
 WHERE d.id IN (15622, 16718) ORDER BY d.id;
SELECT r.id, r.ingreso_id, r.status, r.document_mode, r.manual_remito_number, r.remito_number, i.remito_ingreso
  FROM bejerman_ingreso_remitos r JOIN ingresos i ON i.id = r.ingreso_id
 WHERE r.id IN (905, 906) ORDER BY r.id;
