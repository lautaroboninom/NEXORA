-- Ficha nueva U1208049: «Filtro de aire Auto CPAP BMC MINI» USADO, copia de la ficha 497 (Bejerman 1208049). 18/11/2026.
-- Pedido del jefe el 18/11/2026. El original 1208049 lleva partida en Bejerman (lotes de BMC); para los
-- filtros usados quiere otra ficha igual, con tipo de artículo «usado», que no pida partida.
--
-- Un usado vive sólo en NEXORA: stock en el depósito TALLER, sin partida, sin vínculo y sin movimientos en
-- Bejerman. Se crea como «Agregar repuesto» con tipo «usado» (POST /repuestos): ficha sin vínculo y stock
-- del taller en 0, que después se carga con «Registrar conteo en el taller».
--
-- Código: la pantalla toma el primer número libre del subrubro según NEXORA (1208019), pero en Bejerman ya
-- existen 1208001 a 1208062 y el 1208019 es «Filtro HME - ABULAX 3310». Un número del subrubro terminaría
-- chocando con un artículo nuevo de Bejerman; «U» + el código del original, no.
--
-- Se copian del original al momento de aplicar: nombre, subrubro, costo, moneda, multiplicador, stock mínimo,
-- equipos compatibles (columna estado) y los datos de detalle. No se copian: la fecha de última compra, la
-- columna precio_venta (en desuso: el precio sugerido sale de costo × multiplicador) ni los datos de Bejerman.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: filtro_mini_usado_20261118_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

-- Mismo lock que la sincronización de repuestos y el alta de la pantalla.
SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  r record;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI usado 18/11/2026%') THEN
    RAISE EXCEPTION 'Este alta ya se aplicó.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) = 'U1208049' OR UPPER(BTRIM(COALESCE(bejerman_codigo, ''))) = 'U1208049') THEN
    RAISE EXCEPTION 'Ya existe una ficha con el código U1208049.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE tipo_articulo = 'usado' AND LOWER(BTRIM(nombre)) = LOWER('Filtro de aire Auto CPAP BMC MINI')) THEN
    RAISE EXCEPTION 'Ya hay una ficha usada que se llama Filtro de aire Auto CPAP BMC MINI.';
  END IF;
  SELECT * INTO r FROM catalogo_repuestos WHERE id = 497;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'No existe la ficha 497.';
  END IF;
  IF r.codigo <> '1208049' OR r.bejerman_codigo IS DISTINCT FROM '1208049' OR NOT r.activo
     OR COALESCE(r.tipo_articulo, 'nuevo') <> 'nuevo' OR r.subrubro_codigo IS DISTINCT FROM '1208'
     OR r.nombre <> 'Filtro de aire Auto CPAP BMC MINI' THEN
    RAISE EXCEPTION 'La ficha 497 ya no es el filtro 1208049 nuevo, activo y vinculado (código %, Bejerman %, tipo %, nombre %).',
      r.codigo, r.bejerman_codigo, r.tipo_articulo, r.nombre;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_subrubros WHERE codigo = '1208' AND activo) THEN
    RAISE EXCEPTION 'El subrubro 1208 no está activo.';
  END IF;
END
$$;

WITH alta AS (
  INSERT INTO catalogo_repuestos
    (codigo, nombre, costo_neto, costo_usd, costo_moneda, multiplicador, stock_on_hand, stock_min,
     tipo_articulo, unidad_medida, marca_fabricante, nro_parte, estado, notas, subrubro_codigo, updated_at)
  SELECT 'U1208049', o.nombre, o.costo_neto, o.costo_usd, o.costo_moneda, o.multiplicador, 0, o.stock_min,
         'usado', NULLIF(BTRIM(o.unidad_medida), ''), NULLIF(BTRIM(o.marca_fabricante), ''),
         NULLIF(BTRIM(o.nro_parte), ''), NULLIF(BTRIM(o.estado), ''), NULLIF(BTRIM(o.notas), ''),
         o.subrubro_codigo, NOW()
    FROM catalogo_repuestos o
   WHERE o.id = 497
  RETURNING id, codigo, nombre
), taller AS (
  -- Como el alta de la pantalla: el stock del usado arranca en 0 y se carga con un conteo en el taller.
  INSERT INTO repuestos_stock_local (repuesto_id, deposito, cantidad)
  SELECT id, 'TALLER', 0 FROM alta
  RETURNING repuesto_id
)
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota)
SELECT a.id, a.codigo, 'alta', NULL, a.nombre,
       'Usado: copia de la ficha 497 (1208049) con tipo «usado». Stock sólo en el taller de NEXORA, sin partida ni vínculo con Bejerman. Pedido del jefe. Filtro MINI usado 18/11/2026'
  FROM alta a JOIN taller t ON t.repuesto_id = a.id;

DO $$
DECLARE
  n record;
  o record;
BEGIN
  SELECT * INTO n FROM catalogo_repuestos WHERE codigo = 'U1208049';
  SELECT * INTO o FROM catalogo_repuestos WHERE id = 497;
  IF n.id IS NULL OR n.tipo_articulo <> 'usado' OR NOT n.activo OR n.bejerman_codigo IS NOT NULL
     OR n.bejerman_controla_partida IS NOT NULL OR n.subrubro_codigo IS DISTINCT FROM '1208'
     OR n.nombre <> o.nombre OR n.costo_moneda <> o.costo_moneda
     OR n.costo_usd IS DISTINCT FROM o.costo_usd OR n.costo_neto <> o.costo_neto
     OR n.multiplicador IS DISTINCT FROM o.multiplicador
     OR n.estado IS DISTINCT FROM NULLIF(BTRIM(o.estado), '') THEN
    RAISE EXCEPTION 'Postcheck: la ficha U1208049 no quedó como se esperaba.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_stock_local WHERE repuesto_id = n.id AND deposito = 'TALLER' AND cantidad = 0) THEN
    RAISE EXCEPTION 'Postcheck: falta el stock del taller en 0.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE repuesto_id = n.id AND nota LIKE '%Filtro MINI usado 18/11/2026%') <> 1 THEN
    RAISE EXCEPTION 'Postcheck: no quedó el registro en repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Original y usado (precio sugerido con la configuración vigente) ==='
SELECT c.id, c.codigo, c.nombre, c.tipo_articulo, c.subrubro_codigo AS sub, c.costo_moneda, c.costo_usd, c.costo_neto,
       COALESCE(c.multiplicador, cfg.multiplicador_general) AS mult,
       round(c.costo_neto * COALESCE(c.multiplicador, cfg.multiplicador_general), 2) AS precio_sugerido,
       c.estado AS equipos, c.bejerman_codigo, l.cantidad AS stock_taller
  FROM catalogo_repuestos c
 CROSS JOIN (SELECT multiplicador_general FROM repuestos_config ORDER BY id LIMIT 1) cfg
  LEFT JOIN repuestos_stock_local l ON l.repuesto_id = c.id AND l.deposito = 'TALLER'
 WHERE c.id = 497 OR c.codigo = 'U1208049'
 ORDER BY c.id;

\echo '=== Registro en repuestos_cambios ==='
SELECT id, repuesto_id, codigo, accion, nombre_new, created_at FROM repuestos_cambios
 WHERE nota LIKE '%Filtro MINI usado 18/11/2026%' ORDER BY id;
