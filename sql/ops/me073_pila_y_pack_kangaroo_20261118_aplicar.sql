-- ME073: separar la pila 3,6V 80mAh del pack de la bomba Kangaroo. 18/11/2026.
-- Pedido del jefe el 18/11/2026: «el pack de baterías de Kangaroo es un pack de baterías y debería estar
-- en el subrubro 1509; la pila de 3,6V 80mA que solicita Juan Coronel es un componente electrónico».
--
-- Qué estaba mezclado en la ficha 9143 (ME073, vinculada al artículo ME073 de Bejerman):
--   * Bejerman: ME073 «Pack Bateria 3,6V 80mA Ni-Mh 2 Pines», subrubro 1403 «Componente Eléctrico»,
--     proveedor SANTOS. Es la pila chica: la compran a $578 (2023), $2.380 (2025) y $2.650 (17/12/2025).
--   * NEXORA: nombre «Pack Bateria Kangaroo…», equipos asociados Kangaroo / KANGAROO | 324 y USD 33,80,
--     que es lo que se viene cobrando como pack de la bomba (el pack real de la Kangaroo 224/324 es de 7,2 V).
--
-- Qué hace este script:
--   1) Ficha 9143 (ME073) queda como la pila: nombre «Pila Ni-MH 3,6V 80mAh 2 pines», costo USD 1,74
--      (= $2.650 netos de la FC A 00008-00010030 de SANTOS del 17/12/2025 / 1.520), última compra 17/12/2025,
--      equipo asociado Longfian | JAY-5 (OS 29960). Sigue vinculada a ME073 y en el subrubro 1403.
--   2) Ficha nueva 1509011 «Pack de baterías 7,2V para bomba Kangaroo 224/324», subrubro 1509 «Baterías»,
--      con el USD 33,80 de referencia y los equipos KANGAROO | 224 y KANGAROO | 324. Código local
--      provisional: en Bejerman no existe ningún artículo para este pack. El 1509011 es el primero libre
--      en NEXORA y en Bejerman (NEXORA ya usa el 1509009 y el 1509010; Bejerman llega al 1509008).
--   Los presupuestos ya emitidos no se tocan.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: me073_pila_y_pack_kangaroo_20261118_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

-- Mismo lock que la sincronización de repuestos: no se cruza con una pasada del sync.
SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  r record;
  dolar numeric;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Pila ME073 y pack Kangaroo 18/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;

  SELECT dolar_ars INTO dolar FROM repuestos_config ORDER BY id LIMIT 1;
  IF dolar IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520 (es %): revisar la conversión antes de aplicar.', dolar;
  END IF;

  SELECT * INTO r FROM catalogo_repuestos WHERE id = 9143 FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'No existe la ficha 9143.';
  END IF;
  IF r.codigo <> 'ME073' OR r.bejerman_codigo IS DISTINCT FROM 'ME073' OR NOT r.activo
     OR r.subrubro_codigo IS DISTINCT FROM '1403' THEN
    RAISE EXCEPTION 'La ficha 9143 ya no es la ME073 activa, vinculada y en el 1403 (código %, Bejerman %, activa %, subrubro %).',
      r.codigo, r.bejerman_codigo, r.activo, r.subrubro_codigo;
  END IF;
  IF r.nombre <> 'Pack Bateria Kangaroo 3,6V 80mA Ni-Mh 2 Pines' THEN
    RAISE EXCEPTION 'El nombre de la ficha 9143 cambió: %', r.nombre;
  END IF;
  IF r.costo_moneda <> 'USD' OR r.costo_usd IS DISTINCT FROM 33.80 OR COALESCE(r.costo_neto, 0) <> 0
     OR r.precio_venta IS NOT NULL OR r.multiplicador IS NOT NULL THEN
    RAISE EXCEPTION 'El costo de la ficha 9143 cambió (moneda %, USD %, neto %, precio %, mult. %).',
      r.costo_moneda, r.costo_usd, r.costo_neto, r.precio_venta, r.multiplicador;
  END IF;
  IF r.estado IS DISTINCT FROM E'Kangaroo\nKANGAROO | 324' OR COALESCE(BTRIM(r.notas), '') <> ''
     OR r.fecha_ultima_compra IS NOT NULL THEN
    RAISE EXCEPTION 'Los equipos asociados, las notas o la fecha de compra de la ficha 9143 cambiaron.';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM repuestos_subrubros WHERE codigo = '1509') THEN
    RAISE EXCEPTION 'No existe el subrubro 1509.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) = '1509011' OR UPPER(BTRIM(COALESCE(bejerman_codigo, ''))) = '1509011') THEN
    RAISE EXCEPTION 'El código 1509011 ya está usado en NEXORA.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE LOWER(BTRIM(nombre)) IN (LOWER('Pila Ni-MH 3,6V 80mAh 2 pines'),
                                             LOWER('Pack de baterías 7,2V para bomba Kangaroo 224/324'))) THEN
    RAISE EXCEPTION 'Ya hay una ficha con alguno de los nombres nuevos.';
  END IF;
END
$$;

-- 1) La ficha 9143 queda como la pila. Costo en USD y costo neto al dólar vigente, como la pantalla.
UPDATE catalogo_repuestos
   SET nombre = 'Pila Ni-MH 3,6V 80mAh 2 pines',
       costo_moneda = 'USD',
       costo_usd = 1.74,
       costo_neto = round(1.74 * (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1), 2),
       fecha_ultima_compra = DATE '2025-12-17',
       estado = 'Longfian | JAY-5',
       notas = 'No es el pack de la bomba Kangaroo: ese es el 1509011.',
       updated_at = NOW()
 WHERE id = 9143;

-- 2) El pack de la Kangaroo, ficha local provisional en el subrubro 1509 (como «Agregar repuesto»).
INSERT INTO catalogo_repuestos
  (codigo, nombre, costo_neto, costo_usd, costo_moneda, multiplicador, stock_on_hand, stock_min,
   tipo_articulo, estado, notas, subrubro_codigo, activo, updated_at)
VALUES
  ('1509011', 'Pack de baterías 7,2V para bomba Kangaroo 224/324',
   round(33.80 * (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1), 2), 33.80, 'USD', NULL, 0, 0,
   'nuevo', E'KANGAROO | 224\nKANGAROO | 324',
   'Pack principal de la bomba. Costo de referencia USD 33,80: el que tenía ME073 cuando se usaba para la Kangaroo; no hay compras de este pack en Bejerman. No confundir con ME073, la pila de 3,6V 80mAh.',
   '1509', TRUE, NOW());

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (9143, 'ME073', 'renombre', 'Pack Bateria Kangaroo 3,6V 80mA Ni-Mh 2 Pines', 'Pila Ni-MH 3,6V 80mAh 2 pines',
   'Es la pila de 3,6V 80mAh (componente, subrubro 1403), no el pack de la Kangaroo, que pasó al 1509011. Equipos asociados: antes Kangaroo / KANGAROO | 324, ahora Longfian | JAY-5. Pila ME073 y pack Kangaroo 18/11/2026'),
  (9143, 'ME073', 'costo', NULL, NULL,
   'Costo cargado: USD 1,74, de $2.650 netos por unidad de la FC A 00008-00010030 de SANTOS DANIEL Y SANTOS ALEJANDRO S.H. del 17/12/2025, al dólar 1.520. Antes: USD 33,80, el costo del pack de la Kangaroo, que pasó al 1509011. Pila ME073 y pack Kangaroo 18/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1509011'), '1509011', 'alta_provisoria', NULL,
   'Pack de baterías 7,2V para bomba Kangaroo 224/324',
   'Pack de la bomba Kangaroo separado de ME073. Código local provisional; requiere vinculación explícita con Bejerman. Pila ME073 y pack Kangaroo 18/11/2026');

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos
                  WHERE id = 9143 AND nombre = 'Pila Ni-MH 3,6V 80mAh 2 pines' AND costo_moneda = 'USD'
                    AND costo_usd = 1.74 AND costo_neto = 2644.80 AND bejerman_codigo = 'ME073'
                    AND subrubro_codigo = '1403' AND estado = 'Longfian | JAY-5' AND activo) THEN
    RAISE EXCEPTION 'Postcheck: la ficha 9143 no quedó como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos
       WHERE codigo = '1509011' AND bejerman_codigo IS NULL AND subrubro_codigo = '1509' AND activo
         AND costo_usd = 33.80 AND costo_neto = 51376.00 AND tipo_articulo = 'nuevo') <> 1 THEN
    RAISE EXCEPTION 'Postcheck: la ficha 1509011 no quedó como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Pila ME073 y pack Kangaroo 18/11/2026%') <> 3 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron los 3 registros en repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Resultado (precio sugerido con la configuración vigente) ==='
SELECT c.id, c.codigo, c.bejerman_codigo, c.subrubro_codigo, c.nombre, c.costo_moneda, c.costo_usd, c.costo_neto,
       round(c.costo_neto * COALESCE(c.multiplicador, cfg.multiplicador_general), 2) AS precio_sugerido,
       replace(c.estado, E'\n', ' // ') AS equipos
  FROM catalogo_repuestos c
 CROSS JOIN (SELECT multiplicador_general FROM repuestos_config ORDER BY id LIMIT 1) cfg
 WHERE c.id = 9143 OR c.codigo = '1509011'
 ORDER BY c.id;

\echo '=== Registro en repuestos_cambios ==='
SELECT id, repuesto_id, codigo, accion, nombre_prev, nombre_new, created_at FROM repuestos_cambios
 WHERE nota LIKE '%Pila ME073 y pack Kangaroo 18/11/2026%' ORDER BY id;
