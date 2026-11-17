-- Corrige el cliente actual de los equipos vendidos a NOVAMED con remito RTN.
-- Los campos de venta identifican a NOVAMED como comprador; la hoja de servicio
-- muestra el cliente desde devices.customer_id.

BEGIN;

CREATE TEMP TABLE equipos_vendidos_novamed ON COMMIT DROP AS
SELECT d.id AS device_id,
       d.customer_id AS cliente_anterior_id,
       d.mg_venta_remito_numero AS remito
  FROM devices d
 WHERE d.mg_estado = 'inactivo_venta'
   AND d.mg_venta_customer_id = 12
   AND COALESCE(d.mg_venta_remito_numero, '') ILIKE 'RTN%'
   AND COALESCE(d.mg_venta_factura_numero, '') = '';

DO $$
DECLARE
  v_total integer;
  v_incorrectos integer;
BEGIN
  SELECT COUNT(*), COUNT(*) FILTER (WHERE cliente_anterior_id IS DISTINCT FROM 12)
    INTO v_total, v_incorrectos
    FROM equipos_vendidos_novamed;
  IF v_total <> 74 OR v_incorrectos <> 55 THEN
    RAISE EXCEPTION 'Se esperaban 74 ventas RTN a NOVAMED y 55 clientes para corregir; hay % ventas y % clientes distintos',
      v_total, v_incorrectos;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM equipos_vendidos_novamed x
    JOIN devices d ON d.id = x.device_id
    JOIN ingresos i ON i.device_id = d.id
    WHERE d.numero_serie = 'A1-0137' AND i.id = 29313
  ) THEN
    RAISE EXCEPTION 'No se encontró A1-0137 vinculado a la OS 29313 dentro del alcance';
  END IF;
END $$;

UPDATE devices d
   SET customer_id = 12
  FROM equipos_vendidos_novamed x
 WHERE d.id = x.device_id
   AND d.customer_id IS DISTINCT FROM 12;

DO $$
DECLARE
  v_actualizados integer;
  v_sin_corregir integer;
BEGIN
  SELECT COUNT(*) FILTER (WHERE x.cliente_anterior_id IS DISTINCT FROM 12 AND d.customer_id = 12)
    INTO v_actualizados
    FROM equipos_vendidos_novamed x
    JOIN devices d ON d.id = x.device_id;
  IF v_actualizados <> 55 THEN
    RAISE EXCEPTION 'Se esperaban corregir 55 equipos; se actualizaron %', v_actualizados;
  END IF;
  SELECT COUNT(*) INTO v_sin_corregir
    FROM equipos_vendidos_novamed x
    JOIN devices d ON d.id = x.device_id
   WHERE d.customer_id IS DISTINCT FROM 12;
  IF v_sin_corregir <> 0 THEN
    RAISE EXCEPTION 'Quedaron % equipos vendidos a NOVAMED con otro cliente', v_sin_corregir;
  END IF;
END $$;

COMMIT;
