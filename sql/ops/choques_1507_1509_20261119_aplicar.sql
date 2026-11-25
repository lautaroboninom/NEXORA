-- Choques de código 1507005, 1507006 y 1509008, nombres de los compresores Longfian y multiplicador del canister 5AW. 19/11/2026.
-- Sigue a familias_compresor_20261119_aplicar.sql. Pedido del jefe el 19/11/2026:
--   «arreglalo también, pero si tenés que pisar un repuesto, ese repuesto no puede dejar de aparecer: ponelo en otro lado»;
--   «mientras el costo sea el neto y no el FOB y el multiplicador no sea menor a 1,5, no importa que el precio baje»;
--   y en la pantalla de Repuestos «Compresor JAY-10» no encontraba nada (la ficha se llama «Compresor LONG FIAN JAY 10»).
--
-- Qué hace (sólo NEXORA; los artículos de Bejerman ya existen):
--   1) 1514010 y 1514011 pasan a «Compresor LONGFIAN JAY-5» y «Compresor LONGFIAN JAY-10» (mismo nombre que el resto de la familia).
--   2) 1504005: el multiplicador 1,3 pasa al general (1,5): no se vende con menos de 1,5.
--   3) Choques de código con Bejerman, como el de las camisas (el sync unió por código fichas distintas):
--        1507005 es el «Conector DISS O2 plastico p/flowmeter»   (NEXORA: «Traba cable "safe lock"», ficha 9150 → 1507008)
--        1507006 es el «Conector DISS AIRE plastico p/flowmeter» (NEXORA: «JACK», ficha 9242 → 1507009)
--        1509008 es la «Batería KONSUNG original de monitor AURORA» (NEXORA: «BATERÍA GEL 6V 7Ah», ficha 7885 → 1509012)
--      Las fichas de NEXORA cambian de código en el lugar (conservan historia y presupuestos), quedan como alta provisoria y se
--      crean las fichas de los tres artículos de Bejerman con su stock y sus compras. 1507008, 1507009 y 1509012 son los primeros
--      libres en NEXORA, SEPID y MG BIO. El presupuesto abierto 8673 (OS 29077) muestra el código nuevo.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: choques_1507_1509_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Choques 1507 y 1509 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Familias de compresor 19/11/2026%') <> 31 THEN
    RAISE EXCEPTION 'Falta la corrección anterior (familias_compresor_20261119_aplicar.sql).';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_choques') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_choques.';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9250 AND codigo = '1514010' AND nombre = 'Compresor LONG FIAN JAY 5' AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9251 AND codigo = '1514011' AND nombre = 'Compresor LONG FIAN JAY 10' AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3814 AND codigo = '1504005' AND multiplicador = 1.3 AND costo_usd = 145.74 AND activo) THEN
    RAISE EXCEPTION 'Los compresores 1514010 o 1514011 o el canister 1504005 cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE LOWER(BTRIM(nombre)) IN (LOWER('Compresor LONGFIAN JAY-5'), LOWER('Compresor LONGFIAN JAY-10'),
               LOWER('Conector DISS O2 plástico para flowmeter'), LOWER('Conector DISS AIRE plástico para flowmeter'),
               LOWER('Batería KONSUNG original de monitor AURORA'))) THEN
    RAISE EXCEPTION 'Ya hay una ficha con alguno de los nombres nuevos.';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9150 AND codigo = '1507005' AND bejerman_codigo = '1507005' AND activo
                   AND nombre = 'Traba cable "safe lock"' AND costo_usd = 19.35 AND stock_on_hand = 0 AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9242 AND codigo = '1507006' AND bejerman_codigo = '1507006' AND activo
                   AND nombre = 'JACK' AND costo_usd = 0.40 AND stock_on_hand = 0 AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7885 AND codigo = '1509008' AND bejerman_codigo = '1509008' AND activo
                   AND nombre = 'BATERÍA GEL 6V 7Ah' AND costo_usd = 23.00 AND stock_on_hand = 0 AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'Alguna de las fichas 9150, 9242 o 7885 cambió.';
  END IF;
  IF (SELECT COALESCE(SUM(qty),0) FROM repuestos_movimientos WHERE repuesto_id = 9150) <> 0
     OR (SELECT COALESCE(SUM(qty),0) FROM repuestos_movimientos WHERE repuesto_id = 9242) <> -1
     OR (SELECT COALESCE(SUM(qty),0) FROM repuestos_movimientos WHERE repuesto_id = 7885) <> -2
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 9150 AND article_code = '1507005') <> 2
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 9242 AND article_code = '1507006') <> 2
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 7885 AND article_code = '1509008') <> 1
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id IN (9150, 9242, 7885)) <> 5
     OR (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id IN (9150, 9242, 7885)) <> 6
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id IN (9150, 9242, 7885)) <> 0 THEN
    RAISE EXCEPTION 'Los movimientos, las compras o el stock de 9150, 9242 o 7885 cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) IN ('1507008','1507009','1509012') OR UPPER(BTRIM(COALESCE(bejerman_codigo,''))) IN ('1507008','1507009','1509012')) THEN
    RAISE EXCEPTION 'Alguno de los códigos 1507008, 1507009 o 1509012 ya está usado.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
       WHERE qi.repuesto_id IN (9150, 9242, 7885) AND q.estado::text IN ('pendiente','emitido','presupuestado')) <> 1
     OR NOT EXISTS (SELECT 1 FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
                     WHERE qi.id = 3972 AND qi.quote_id = 8673 AND qi.repuesto_id = 9150 AND qi.repuesto_codigo = '1507005'
                       AND q.estado::text = 'presupuestado' AND q.technical_snapshot IS NULL) THEN
    RAISE EXCEPTION 'Los presupuestos abiertos con estas fichas cambiaron.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id IN (9150, 9242, 7885)) <> 1
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 9150)
     OR EXISTS (SELECT 1 FROM production_order_components WHERE repuesto_id IN (9150, 9242, 7885))
     OR EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones WHERE request_payload::text ~ '(1507005|1507006|1509008|1507008|1507009|1509012)') THEN
    RAISE EXCEPTION 'Las cargas, órdenes de producción u operaciones de stock con estas fichas cambiaron (se esperaba una carga con la 9150).';
  END IF;
END
$$;

-- Respaldo de las filas tal como estaban, para la reversión exacta.
CREATE TABLE ops_bkp_20261119_choques (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_choques
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id IN (9250, 9251, 3814, 9150, 9242, 7885)
UNION ALL
SELECT 'quote_items', id, to_jsonb(qi) FROM quote_items qi WHERE id = 3972;

-- 1) Nombres de los compresores.
UPDATE catalogo_repuestos SET nombre = 'Compresor LONGFIAN JAY-5', updated_at = NOW() WHERE id = 9250;
UPDATE catalogo_repuestos SET nombre = 'Compresor LONGFIAN JAY-10', updated_at = NOW() WHERE id = 9251;

-- 2) Canister 5AW: multiplicador general (1,5).
UPDATE catalogo_repuestos
   SET multiplicador = NULL,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Multiplicador 1,3 → general (1,5) el 19/11/2026: no se vende con menos de 1,5.',
       updated_at = NOW()
 WHERE id = 3814;

-- 3) Choques de código: primero cambian de código las fichas de NEXORA, después se crean las de Bejerman.
UPDATE catalogo_repuestos
   SET codigo = '1507008', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL,
       notas = 'Código cambiado de 1507005 a 1507008 el 19/11/2026: el 1507005 de Bejerman es el conector DISS de O2 para flowmeter. Esta traba de cable no tiene artículo en Bejerman.',
       updated_at = NOW()
 WHERE id = 9150;
UPDATE catalogo_repuestos
   SET codigo = '1507009', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL, stock_on_hand = -1,
       notas = 'Código cambiado de 1507006 a 1507009 el 19/11/2026: el 1507006 de Bejerman es el conector DISS de aire para flowmeter. Este jack no tiene artículo en Bejerman. Stock local repuesto a -1, el saldo de sus egresos.',
       updated_at = NOW()
 WHERE id = 9242;
UPDATE catalogo_repuestos
   SET codigo = '1509012', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL, stock_on_hand = -2,
       notas = 'Código cambiado de 1509008 a 1509012 el 19/11/2026: el 1509008 de Bejerman es la batería del monitor Konsung AURORA. Esta batería de gel de 6V 7Ah no tiene artículo en Bejerman. Stock local repuesto a -2, el saldo de sus egresos.',
       updated_at = NOW()
 WHERE id = 7885;

INSERT INTO catalogo_repuestos
  (codigo, nombre, bejerman_codigo, bejerman_descripcion, bejerman_controla_stock, bejerman_controla_partida,
   bejerman_factor_conversion, subrubro_codigo, tipo_articulo, estado, costo_moneda, costo_usd, costo_neto,
   stock_on_hand, stock_min, activo, notas, updated_at)
VALUES
  ('1507005', 'Conector DISS O2 plástico para flowmeter', '1507005', 'Conector DISS O2 plastico p/flowmeter', TRUE, FALSE, 1.000000, '1507', 'nuevo', NULL, 'USD', NULL, 0,
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 9150 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1507005 de Bejerman, que hasta el 19/11/2026 estaba unida a la traba de cable «safe lock» (ahora 1507008). Sin costo cargado.', NOW()),
  ('1507006', 'Conector DISS AIRE plástico para flowmeter', '1507006', 'Conector DISS AIRE plastico p/flowmeter', TRUE, FALSE, 1.000000, '1507', 'nuevo', NULL, 'USD', NULL, 0,
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 9242 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1507006 de Bejerman, que hasta el 19/11/2026 estaba unida al jack (ahora 1507009). Sin costo cargado.', NOW()),
  ('1509008', 'Batería KONSUNG original de monitor AURORA', '1509008', 'Batería KONSUNG original de monitor AURORA', TRUE, FALSE, 1.000000, '1509', 'nuevo', NULL, 'USD', NULL, 0,
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7885 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1509008 de Bejerman, que hasta el 19/11/2026 estaba unida a la batería de gel 6V 7Ah (ahora 1509012). Sin costo cargado.', NOW());

UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1507005') WHERE repuesto_id = 9150;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1507006') WHERE repuesto_id = 9242;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1509008') WHERE repuesto_id = 7885;
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1507005') WHERE repuesto_id = 9150 AND article_code = '1507005';
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1507006') WHERE repuesto_id = 9242 AND article_code = '1507006';
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1509008') WHERE repuesto_id = 7885 AND article_code = '1509008';

-- El presupuesto abierto de la traba de cable muestra el código nuevo.
UPDATE quote_items SET repuesto_codigo = '1507008' WHERE id = 3972 AND repuesto_id = 9150;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (9250, '1514010', 'renombre', 'Compresor LONG FIAN JAY 5', 'Compresor LONGFIAN JAY-5', 'Mismo nombre que el resto de la familia: la búsqueda «JAY-5» no encontraba «JAY 5». Choques 1507 y 1509 19/11/2026'),
  (9251, '1514011', 'renombre', 'Compresor LONG FIAN JAY 10', 'Compresor LONGFIAN JAY-10', 'Mismo nombre que el resto de la familia: la búsqueda «JAY-10» no encontraba «JAY 10». Choques 1507 y 1509 19/11/2026'),
  (3814, '1504005', 'costo', NULL, NULL, 'Multiplicador 1,3 → general (1,5). Choques 1507 y 1509 19/11/2026'),
  (9150, '1507008', 'recodificacion', NULL, NULL, 'Código actualizado de 1507005 a 1507008 y desvinculado de Bejerman: 1507005 es el conector DISS O2. Choques 1507 y 1509 19/11/2026'),
  (9242, '1507009', 'recodificacion', NULL, NULL, 'Código actualizado de 1507006 a 1507009 y desvinculado de Bejerman: 1507006 es el conector DISS aire. Choques 1507 y 1509 19/11/2026'),
  (7885, '1509012', 'recodificacion', NULL, NULL, 'Código actualizado de 1509008 a 1509012 y desvinculado de Bejerman: 1509008 es la batería del monitor AURORA. Choques 1507 y 1509 19/11/2026'),
  (9150, '1507008', 'alta_provisoria', NULL, 'Traba cable "safe lock"', 'Código local provisional; requiere vinculación explícita con Bejerman. Choques 1507 y 1509 19/11/2026'),
  (9242, '1507009', 'alta_provisoria', NULL, 'JACK', 'Código local provisional; requiere vinculación explícita con Bejerman. Choques 1507 y 1509 19/11/2026'),
  (7885, '1509012', 'alta_provisoria', NULL, 'BATERÍA GEL 6V 7Ah', 'Código local provisional; requiere vinculación explícita con Bejerman. Choques 1507 y 1509 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1507005'), '1507005', 'alta', NULL, 'Conector DISS O2 plástico para flowmeter', 'Ficha del artículo de Bejerman 1507005, separada de la traba de cable. Choques 1507 y 1509 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1507006'), '1507006', 'alta', NULL, 'Conector DISS AIRE plástico para flowmeter', 'Ficha del artículo de Bejerman 1507006, separada del jack. Choques 1507 y 1509 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1509008'), '1509008', 'alta', NULL, 'Batería KONSUNG original de monitor AURORA', 'Ficha del artículo de Bejerman 1509008, separada de la batería de gel. Choques 1507 y 1509 19/11/2026');

-- Postcheck.
DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('1507005','1507006','1509008') AND bejerman_codigo = codigo AND activo) <> 3
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9150, 9242, 7885) AND bejerman_codigo IS NULL AND codigo IN ('1507008','1507009','1509012')) <> 3
     OR EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (9150, 9242, 7885))
     OR (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1507005','1507006','1509008'))) <> 6
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1507005','1507006','1509008'))) <> 5
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 3972 AND repuesto_id = 9150 AND repuesto_codigo = '1507008') THEN
    RAISE EXCEPTION 'Postcheck: las fichas no quedaron como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Choques 1507 y 1509 19/11/2026%') <> 12
     OR (SELECT COUNT(*) FROM ops_bkp_20261119_choques) <> 7 THEN
    RAISE EXCEPTION 'Postcheck: registros de repuestos_cambios o respaldo no son los esperados.';
  END IF;
END
$$;

\echo '=== Fichas ==='
SELECT c.id, c.codigo, c.bejerman_codigo AS bej, c.nombre, c.activo AS act, c.costo_usd, c.multiplicador AS mult, c.stock_on_hand AS stock
  FROM catalogo_repuestos c
 WHERE c.id IN (9250, 9251, 3814, 9150, 9242, 7885) OR c.codigo IN ('1507005','1507006','1509008')
 ORDER BY c.codigo;
