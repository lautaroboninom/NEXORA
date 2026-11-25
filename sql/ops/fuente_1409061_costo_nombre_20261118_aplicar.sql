-- Fuente 12V 4A KISOJIMAT FSW-1240TT (Bejerman 1409061, ficha NEXORA 9313): costo y nombre. 18/11/2026.
-- Pedido del jefe el 18/11/2026 (eligió costo en dólares y renombrar).
--
-- Costo: la FC A 00020-00173376 de ARLEX S.A. del 26/08/2026 (que aplicó la OC 00002-00001567)
--        trae 15 unidades a $16.791,66 netos cada una. Se carga en USD 11,05 (16.791,66 / 1.520,
--        el dólar de repuestos_config), como el resto del catálogo.
-- Nombre: sólo en NEXORA, para que aparezca al buscar «12V 4A». Bejerman conserva su descripción
--         (bejerman_descripcion) y la sincronización del catálogo no pisa el nombre.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: fuente_1409061_costo_nombre_20261118_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

-- Mismo lock que la sincronización de repuestos: no se cruza con una pasada del sync.
SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  r record;
  dolar numeric;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Fuente 1409061 18/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;

  SELECT dolar_ars INTO dolar FROM repuestos_config ORDER BY id LIMIT 1;
  IF dolar IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520 (es %): revisar la conversión antes de aplicar.', dolar;
  END IF;

  SELECT * INTO r FROM catalogo_repuestos WHERE id = 9313 FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'No existe la ficha 9313.';
  END IF;
  IF r.codigo <> '1409061' OR r.bejerman_codigo IS DISTINCT FROM '1409061' OR NOT r.activo THEN
    RAISE EXCEPTION 'La ficha 9313 ya no es la 1409061 activa y vinculada (código %, Bejerman %, activa %).',
      r.codigo, r.bejerman_codigo, r.activo;
  END IF;
  IF r.nombre <> 'FUENTE ALIMENTACION KISOJIMAT FSW-1240TT' THEN
    RAISE EXCEPTION 'El nombre de la ficha 9313 cambió: %', r.nombre;
  END IF;
  IF COALESCE(r.costo_usd, 0) <> 0 OR COALESCE(r.costo_neto, 0) <> 0
     OR r.precio_venta IS NOT NULL OR r.multiplicador IS NOT NULL THEN
    RAISE EXCEPTION 'La ficha 9313 ya tiene costo, precio o multiplicador cargado: no se pisa.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE id <> 9313 AND LOWER(BTRIM(nombre)) = LOWER('FUENTE 12V 4A KISOJIMAT FSW-1240TT')) THEN
    RAISE EXCEPTION 'Otra ficha ya se llama FUENTE 12V 4A KISOJIMAT FSW-1240TT.';
  END IF;
END
$$;

-- Se escribe como lo hace la pantalla de Repuestos: costo en USD y costo neto al dólar vigente.
UPDATE catalogo_repuestos
   SET costo_moneda = 'USD',
       costo_usd = 11.05,
       costo_neto = round(11.05 * (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1), 2),
       nombre = 'FUENTE 12V 4A KISOJIMAT FSW-1240TT',
       updated_at = NOW()
 WHERE id = 9313;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (9313, '1409061', 'costo', NULL, NULL,
   'Costo cargado: USD 11,05, de $16.791,66 netos por unidad de la FC A 00020-00173376 de ARLEX S.A. del 26/08/2026 (aplicó la OC 00002-00001567), al dólar 1.520. Fuente 1409061 18/11/2026'),
  (9313, '1409061', 'renombre', 'FUENTE ALIMENTACION KISOJIMAT FSW-1240TT', 'FUENTE 12V 4A KISOJIMAT FSW-1240TT',
   'Nombre con 12V 4A para encontrarla al buscar; Bejerman conserva su descripción. Fuente 1409061 18/11/2026');

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos
                  WHERE id = 9313 AND costo_moneda = 'USD' AND costo_usd = 11.05 AND costo_neto = 16796.00
                    AND nombre = 'FUENTE 12V 4A KISOJIMAT FSW-1240TT' AND bejerman_codigo = '1409061' AND activo) THEN
    RAISE EXCEPTION 'Postcheck: la ficha 9313 no quedó como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE repuesto_id = 9313 AND nota LIKE '%Fuente 1409061 18/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron los 2 registros en repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Resultado (precio sugerido con la configuración vigente) ==='
SELECT c.id, c.codigo, c.nombre, c.bejerman_descripcion, c.costo_moneda, c.costo_usd, c.costo_neto,
       COALESCE(c.multiplicador, cfg.multiplicador_general) AS multiplicador_aplicado,
       round(c.costo_neto * COALESCE(c.multiplicador, cfg.multiplicador_general), 2) AS precio_sugerido
  FROM catalogo_repuestos c
 CROSS JOIN (SELECT multiplicador_general FROM repuestos_config ORDER BY id LIMIT 1) cfg
 WHERE c.id = 9313;

\echo '=== Registro en repuestos_cambios ==='
SELECT id, accion, nombre_prev, nombre_new, created_at FROM repuestos_cambios
 WHERE repuesto_id = 9313 AND nota LIKE '%Fuente 1409061 18/11/2026%' ORDER BY id;
