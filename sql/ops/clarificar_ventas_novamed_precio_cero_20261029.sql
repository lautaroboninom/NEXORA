-- Aclara como ventas a precio cero los aportes a NOVAMED documentados con RTN.
-- Solo toca equipos que ya están vendidos en NEXORA y tienen un evento de venta
-- a NOVAMED con el mismo RTN, sin factura. No cambia fechas, comprador ni estados.

BEGIN;

CREATE TEMP TABLE ventas_novamed_rtn_cero ON COMMIT DROP AS
SELECT d.id AS device_id,
       e.id AS event_id,
       d.mg_venta_remito_numero AS remito
  FROM devices d
  JOIN device_mg_events e
    ON e.device_id = d.id
   AND e.accion = 'venta'
   AND e.venta_customer_id = 12
   AND e.remito_numero = d.mg_venta_remito_numero
 WHERE d.mg_estado = 'inactivo_venta'
   AND d.mg_venta_customer_id = 12
   AND COALESCE(d.mg_venta_remito_numero, '') ILIKE 'RTN%'
   AND COALESCE(d.mg_venta_factura_numero, '') = ''
   AND COALESCE(e.factura_numero, '') = '';

DO $$
DECLARE
  v_count integer;
  v_unclassified integer;
BEGIN
  SELECT COUNT(*) INTO v_count FROM ventas_novamed_rtn_cero;
  IF v_count <> 69 THEN
    RAISE EXCEPTION 'Se esperaban 69 ventas RTN a NOVAMED ya confirmadas; se encontraron %', v_count;
  END IF;

  SELECT COUNT(*) INTO v_unclassified
    FROM ventas_novamed_rtn_cero x
    JOIN devices d ON d.id = x.device_id
    JOIN device_mg_events e ON e.id = x.event_id
   WHERE COALESCE(d.mg_venta_observaciones, '') !~* '(venta a novamed|aporte a novamed|venta\s*-\s*novamed)'
      OR COALESCE(e.observaciones, '') !~* '(venta a novamed|aporte a novamed|venta\s*-\s*novamed)';
  IF v_unclassified <> 0 THEN
    RAISE EXCEPTION 'Hay % registros sin una leyenda de venta/aporte reconocida', v_unclassified;
  END IF;
END $$;

UPDATE devices d
   SET mg_venta_observaciones =
       regexp_replace(
         regexp_replace(
           regexp_replace(
             regexp_replace(d.mg_venta_observaciones,
               'VENTA\s*-\s*NOVAMED', 'VENTA A PRECIO CERO (APORTE) - NOVAMED', 'i'),
             '\(no facturable\)', '(precio cero; sin factura)', 'i'),
           'aporte a NOVAMED', 'venta a precio cero (aporte) a NOVAMED', 'i'),
         'venta a NOVAMED', 'venta a precio cero (aporte) a NOVAMED', 'i')
  FROM ventas_novamed_rtn_cero x
 WHERE d.id = x.device_id
   AND d.mg_venta_observaciones !~* 'venta a precio cero';

UPDATE device_mg_events e
   SET observaciones =
       regexp_replace(
         regexp_replace(
           regexp_replace(
             regexp_replace(e.observaciones,
               'VENTA\s*-\s*NOVAMED', 'VENTA A PRECIO CERO (APORTE) - NOVAMED', 'i'),
             '\(no facturable\)', '(precio cero; sin factura)', 'i'),
           'aporte a NOVAMED', 'venta a precio cero (aporte) a NOVAMED', 'i'),
         'venta a NOVAMED', 'venta a precio cero (aporte) a NOVAMED', 'i')
  FROM ventas_novamed_rtn_cero x
 WHERE e.id = x.event_id
   AND e.observaciones !~* 'venta a precio cero';

DO $$
DECLARE
  v_unclear integer;
BEGIN
  SELECT COUNT(*) INTO v_unclear
    FROM ventas_novamed_rtn_cero x
    JOIN devices d ON d.id = x.device_id
    JOIN device_mg_events e ON e.id = x.event_id
   WHERE d.mg_estado <> 'inactivo_venta'
      OR d.mg_venta_customer_id <> 12
      OR d.mg_venta_observaciones !~* 'venta a precio cero'
      OR e.observaciones !~* 'venta a precio cero';
  IF v_unclear <> 0 THEN
    RAISE EXCEPTION 'Quedaron % ventas RTN sin aclarar como precio cero', v_unclear;
  END IF;
END $$;

COMMIT;
