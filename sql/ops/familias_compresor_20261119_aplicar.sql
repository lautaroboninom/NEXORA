-- Compresores, canisters y válvulas Longfian / Everflo: costo real, multiplicador, duplicados y choques de código. 19/11/2026.
-- Sigue a piezas_internas_compresor_20261119_aplicar.sql. Pedido del jefe el 19/11/2026:
--   «de todos esos poné el costo real (no el FOB); el precio final tiene que rondar entre 250.000 y 400.000, así que el
--    multiplicador tiene que ir en base a eso, 1,5 o 2 o algo así. Canister de Longfian son importados; canister de Everflo
--    costo USD 300 y multiplicador 1,3; canister de AirSep nacionales. Solucioná todo, resolvé todo criterio.»
--
-- Criterio de costo: «Costo Nac» = FOB × 1,2145 (derechos 15,9 % + depósito, despachante, ANMAT, fletes y banco: el
-- 21,45 % del costeo real COSTO LONGFIAN 24G1476.xlsx). Los IVA y percepciones se recuperan y no cuentan.
--   FOB de las OC de Bejerman: compresor 5Q/5AW USD 80 (recibido, 24G1476), JAY-5 USD 95 y JAY-10 USD 140 (OC 00002-00001415,
--   abril 2026, sin recibir), KSOC-5 USD 59 (FCI 60309003). Canisters (por par) de la misma OC: JAY-5 USD 90, 5AW USD 120,
--   JAY-10 USD 165; el JAY-10D (uno) USD 68 (recibido, 24G1476). Electroválvula Longfian USD 22 (lista y OC viejas).
--   El costo y el multiplicador dan estos precios con el dólar a $1.520:
--     compresor 5Q/5AW 97,16 ×2 = $295.366; JAY-5 115,38 ×2 = $350.755; JAY-10 170,03 ×1,5 = $387.668; KSOC-5 71,66 ×2,5 = $272.308.
--   AirSep: el recambio de zeolita (1504008) es nacional (se compra en pesos): no se toca.
--
-- Qué hace (sólo NEXORA; los artículos de Bejerman ya existen y no se tocan):
--   1) Costos y multiplicadores de compresores, canisters Longfian y Everflo y electroválvulas Longfian.
--   2) Duplicados locales: PS-025 «COMPRESOR COMPLETO LONGFIAN JAY-5Q» pasa a la 1514001 (sus 9 renglones de cargas y el
--      presupuesto pendiente 8629) y queda inactiva; ME-020 «COMPRESOR COMPLETO LONGFIAN JAY-5» (es la 1514010) queda inactiva.
--   3) Choques de código con Bejerman, como el de las camisas (el sync unió por código fichas distintas):
--        1504010 es el «Par canister zeolita BMC Medical SO1 5B»  (NEXORA: «Canister ceolita EVERFLO + Válvula», ficha 7859 → 1504013)
--        1519001 es la «Valvula p/concentrador EVERFLO»          (NEXORA: electroválvula Longfian JAY-5/JAY-10, ficha 8911 → 1519011)
--        1519002 es la válvula del KSOC-5                         (NEXORA: «VÁLVULLA INTEGRADA MAGNAMED», ficha 7877 → 1519012)
--        1519003 es la válvula del KSOC-10                        (NEXORA: «PRODUCT MANIFOLD KIT Service Part G4», ficha 7907 → 1519013)
--      Las fichas de NEXORA cambian de código en el lugar (conservan historia y presupuestos), quedan como alta provisoria y se
--      crean las fichas de los cuatro artículos de Bejerman con su stock y sus compras. 1504013 y 1519011–1519013 son los
--      primeros libres en NEXORA, SEPID y MG BIO.
--   4) Equipos: silenciadores, rodamientos de biela y electroválvula del 5Q con los modelos de su nombre.
--   Los presupuestos cerrados no se tocan; a las cargas tocadas se les sube «revision» (no «scope_revision»).
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: familias_compresor_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  n integer;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Familias de compresor 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Piezas internas de compresor 19/11/2026%') <> 23 THEN
    RAISE EXCEPTION 'Falta la corrección anterior (piezas_internas_compresor_20261119_aplicar.sql).';
  END IF;
  IF (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1) IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_familias') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_familias.';
  END IF;

  -- Costos y multiplicadores de partida.
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 567 AND codigo = '1514001' AND costo_usd = 220.00 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9250 AND codigo = '1514010' AND costo_usd IS NULL AND COALESCE(costo_neto,0) = 0 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9251 AND codigo = '1514011' AND costo_usd IS NULL AND COALESCE(costo_neto,0) = 0 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9248 AND codigo = '1514008' AND costo_usd = 95.00 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 563 AND codigo = '1504004' AND costo_usd = 140.00 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3814 AND codigo = '1504005' AND costo_usd = 180.00 AND multiplicador = 1.3 AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 568 AND codigo = '1504006' AND costo_usd = 250.00 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3816 AND codigo = '1504007' AND costo_usd = 210.00 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3810 AND codigo = '1504001' AND costo_usd IS NULL AND COALESCE(costo_neto,0) = 0 AND multiplicador IS NULL AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8912 AND codigo = '1519006' AND bejerman_codigo IS NULL AND costo_usd = 65.00 AND multiplicador IS NULL AND activo
                      AND COALESCE(BTRIM(estado),'') = '') THEN
    RAISE EXCEPTION 'Alguna ficha de compresor o canister cambió.';
  END IF;

  -- Fichas con choque de código: exactamente como se relevaron.
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7859 AND codigo = '1504010' AND bejerman_codigo = '1504010' AND activo
                   AND nombre = 'Canister ceolita EVERFLO + Válvula' AND costo_usd = 200.00 AND multiplicador = 1.35 AND stock_on_hand = 3
                   AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8911 AND codigo = '1519001' AND bejerman_codigo = '1519001' AND activo
                   AND nombre = 'ELECTROVÁLVULA LONGFIAN JAY-5/JAY-10' AND costo_usd IS NULL AND stock_on_hand = 50
                   AND estado = E'Longfian | JAY-5\nKonsung | KSOC-5' AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7877 AND codigo = '1519002' AND bejerman_codigo = '1519002' AND activo
                   AND nombre = 'VÁLVULLA INTEGRADA MAGNAMED' AND stock_on_hand = 0 AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7907 AND codigo = '1519003' AND bejerman_codigo = '1519003' AND activo
                   AND nombre = 'PRODUCT MANIFOLD KIT Service Part G4' AND stock_on_hand = 0 AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'Alguna de las fichas 7859, 8911, 7877 o 7907 cambió.';
  END IF;
  IF (SELECT COALESCE(SUM(qty),0) FROM repuestos_movimientos WHERE repuesto_id = 7859) <> -5
     OR (SELECT COALESCE(SUM(qty),0) FROM repuestos_movimientos WHERE repuesto_id = 8911) <> -7
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 7859 AND article_code = '1504010') <> 2
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 8911 AND article_code = '1519001') <> 1
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id IN (7859, 8911) AND article_code NOT IN ('1504010','1519001')) <> 0
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7859 AND partida = '') <> 3
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 8911 AND partida = '') <> 50 THEN
    RAISE EXCEPTION 'Los movimientos, las compras o el stock de 7859 u 8911 cambiaron.';
  END IF;
  -- Códigos y nombres nuevos libres.
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) IN ('1504013','1519011','1519012','1519013')
                 OR UPPER(BTRIM(COALESCE(bejerman_codigo,''))) IN ('1504013','1519011','1519012','1519013')) THEN
    RAISE EXCEPTION 'Alguno de los códigos 1504013 o 1519011–1519013 ya está usado.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE LOWER(BTRIM(nombre)) IN (
               LOWER('Par canister zeolita BMC Medical S01 5B'), LOWER('Válvula para concentrador EVERFLO'),
               LOWER('Válvula para concentrador KONSUNG KSOC-5'), LOWER('Válvula para concentrador KONSUNG KSOC-10'))) THEN
    RAISE EXCEPTION 'Ya hay una ficha con alguno de los nombres nuevos.';
  END IF;

  -- Duplicados locales de compresor.
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 135 AND codigo = 'PS-025' AND bejerman_codigo IS NULL AND activo
                   AND nombre = 'COMPRESOR COMPLETO LONGFIAN JAY-5Q' AND costo_usd = 80.00 AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 136 AND codigo = 'ME-020' AND bejerman_codigo IS NULL AND activo
                   AND nombre = 'COMPRESOR COMPLETO LONGFIAN JAY-5' AND costo_usd = 95.00 AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'Las fichas PS-025 o ME-020 cambiaron.';
  END IF;
  SELECT COUNT(*) INTO n FROM technical_intervention_items WHERE repuesto_id = 135;
  IF n <> 9 OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 135 AND id NOT IN (74,209,255,320,434,474,499,505,804)) THEN
    RAISE EXCEPTION 'Los renglones con PS-025 cambiaron (hay %).', n;
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 136)
     OR EXISTS (SELECT 1 FROM technical_intervention_items a JOIN technical_intervention_items b ON b.ingreso_id = a.ingreso_id
                 WHERE a.repuesto_id = 135 AND b.repuesto_id = 567) THEN
    RAISE EXCEPTION 'ME-020 tiene cargas o alguna carga con PS-025 ya tiene la 1514001.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
       WHERE qi.repuesto_id IN (135, 136, 7859, 8911, 7877, 7907)
         AND q.estado::text IN ('pendiente','emitido','presupuestado')) <> 1
     OR NOT EXISTS (SELECT 1 FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
                     WHERE qi.id = 3907 AND qi.quote_id = 8629 AND qi.repuesto_id = 135 AND qi.repuesto_codigo = 'PS-025' AND q.estado::text = 'pendiente'
                       AND q.technical_snapshot IS NULL) THEN
    RAISE EXCEPTION 'Los presupuestos abiertos con estas fichas cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones
              WHERE request_payload::text ~ '(PS-025|ME-020|1504010|1519001|1519002|1519003|1504013|1519011)') THEN
    RAISE EXCEPTION 'Hay operaciones de stock con alguno de estos códigos.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8917 AND estado = 'Longfian | JAY-5')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8918 AND COALESCE(BTRIM(estado),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8915 AND estado = E'Longfian | JAY-5\nDrive DeVilbiss Healthcare | 7305 | PD')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8916 AND estado = E'Longfian | JAY-5\nLongfian | JAY-5Q') THEN
    RAISE EXCEPTION 'Los equipos de los silenciadores o rodamientos cambiaron.';
  END IF;
END
$$;

-- Respaldo de las filas tal como estaban, para la reversión exacta.
CREATE TABLE ops_bkp_20261119_familias (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_familias
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c
 WHERE id IN (567,9250,9251,9248,563,3814,568,3816,3810,7859,8911,8912,7877,7907,135,136,8917,8918,8915,8916)
UNION ALL
SELECT 'technical_intervention_items', id, to_jsonb(t) FROM technical_intervention_items t WHERE repuesto_id = 135
UNION ALL
SELECT 'quote_items', id, to_jsonb(qi) FROM quote_items qi WHERE id = 3907;

-- 1) Costos y multiplicadores (costo nacionalizado = FOB × 1,2145; neto = USD × 1.520).
UPDATE catalogo_repuestos c
   SET costo_moneda = 'USD', costo_usd = v.usd, costo_neto = ROUND(v.usd * 1520, 2), multiplicador = COALESCE(v.mult, c.multiplicador),
       notas = CASE WHEN COALESCE(BTRIM(c.notas),'') = '' THEN '' ELSE c.notas || ' ' END || v.nota,
       updated_at = NOW()
  FROM (VALUES
    (567,  97.16::numeric, 2::numeric,   'Costo 19/11/2026: «Costo Nac» USD 97,16 (FOB 80 + 21,45 %, COSTO LONGFIAN 24G1476.xlsx), en lugar de los USD 220 de lista. Multiplicador 2: precio ≈ $295.000.'),
    (9250, 115.38, 2,                    'Costo estimado 19/11/2026: FOB USD 95 (OC 00002-00001415, sin recibir) + 21,45 %. Multiplicador 2: precio ≈ $351.000. Actualizar con el costeo de la importación.'),
    (9251, 170.03, 1.5,                  'Costo estimado 19/11/2026: FOB USD 140 (OC 00002-00001415, sin recibir) + 21,45 %. Multiplicador 1,5: precio ≈ $388.000. Actualizar con el costeo de la importación.'),
    (9248, 71.66, 2.5,                   'Costo estimado 19/11/2026: FOB USD 59 (FCI 60309003) + 21,45 %. Multiplicador 2,5: precio ≈ $272.000. Actualizar con el costeo de esa FCI.'),
    (563,  109.31, NULL,                 'Costo 19/11/2026: par a FOB USD 90 (OC 00002-00001415) + 21,45 %, en lugar de los USD 140 de lista. Actualizar con el costeo de la importación.'),
    (3814, 145.74, NULL,                 'Costo 19/11/2026: par a FOB USD 120 (OC 00002-00001415; en 24G1476 se pagaron USD 60 cada uno) + 21,45 %, en lugar de los USD 180 de lista.'),
    (568,  200.39, NULL,                 'Costo 19/11/2026: par a FOB USD 165 (OC 00002-00001415; en 24G1476 se pagaron USD 82,5 cada uno) + 21,45 %, en lugar de los USD 250 de lista.'),
    (3816, 82.59,  NULL,                 'Costo 19/11/2026: «Costo Nac» USD 82,59 (FOB 68 + 21,45 %, COSTO LONGFIAN 24G1476.xlsx), en lugar de los USD 210 de lista. La OC 00002-00001415 trae USD 136: confirmar si es un par.'),
    (3810, 300,    1.3,                  'Costo USD 300 y multiplicador 1,3 por indicación del jefe (19/11/2026).'),
    (8912, 26.72,  NULL,                 'Costo 19/11/2026: FOB USD 22 (válvula de la lista de Longfian y de las OC) + 21,45 %, en lugar de USD 65.')
  ) AS v(id, usd, mult, nota)
 WHERE c.id = v.id;

-- 2) Duplicados locales de compresor: los renglones de PS-025 pasan a la 1514001; las dos fichas quedan inactivas.
UPDATE technical_intervention_items SET repuesto_id = 567 WHERE repuesto_id = 135 AND id IN (74,209,255,320,434,474,499,505,804);
UPDATE quote_items SET repuesto_id = 567, repuesto_codigo = '1514001' WHERE id = 3907 AND repuesto_id = 135;
UPDATE technical_interventions SET revision = revision + 1 WHERE ingreso_id IN (27605,28805,29008,29129,29242,29304,29375,29376,29799);
UPDATE catalogo_repuestos
   SET activo = FALSE,
       notas = 'Duplicada: es el compresor del JAY-5Q / JAY-5AW, ficha 1514001 (Longfian: «JAY-5Q COMPRESORES»). Dada de baja el 19/11/2026; sus 9 renglones de cargas y el presupuesto 8629 pasaron a la 1514001. Sus 2 de saldo negativo local se resuelven en el inventario.',
       updated_at = NOW()
 WHERE id = 135;
UPDATE catalogo_repuestos
   SET activo = FALSE,
       notas = 'Duplicada: es el compresor del JAY-5, ficha 1514010. Dada de baja el 19/11/2026 (no tenía cargas; su único presupuesto está rechazado). Sus 4 de stock local se resuelven en el inventario. Tenía como equipo EVERFLO por un uso equivocado.',
       updated_at = NOW()
 WHERE id = 136;

-- 3) Choques de código: las fichas de NEXORA cambian de código y se crean las fichas de los artículos de Bejerman.
-- Primero las fichas viejas cambian de código (el código es único); después se crean las de Bejerman.
UPDATE catalogo_repuestos
   SET codigo = '1504013', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL, stock_on_hand = -5,
       costo_moneda = 'USD', costo_usd = 300, costo_neto = 456000.00, multiplicador = 1.3,
       notas = 'Código cambiado de 1504010 a 1504013 el 19/11/2026: el 1504010 de Bejerman es el canister de BMC S01 5B. Este canister Everflo con válvula no tiene artículo en Bejerman (el canister es el 1504001 y la válvula, el 1519001). Stock local repuesto a -5, el saldo de sus movimientos. Costo USD 300 y multiplicador 1,3 por indicación del jefe (19/11/2026); antes USD 200 y 1,35.',
       updated_at = NOW()
 WHERE id = 7859;
UPDATE catalogo_repuestos
   SET codigo = '1519011', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL, subrubro_codigo = '1519', stock_on_hand = -7, estado = E'Longfian | JAY-5\nLongfian | JAY-10',
       costo_moneda = 'USD', costo_usd = 26.72, costo_neto = 40614.40,
       notas = 'Código cambiado de 1519001 a 1519011 el 19/11/2026: el 1519001 de Bejerman es la válvula del Everflo. Esta electroválvula no tiene artículo en Bejerman (las viejas son VN001–VN003). Stock local repuesto a -7, el saldo de sus egresos. Equipos según el nombre (se sacó Konsung KSOC-5). Costo: FOB USD 22 + 21,45 %.',
       updated_at = NOW()
 WHERE id = 8911;
UPDATE catalogo_repuestos
   SET codigo = '1519012', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL, subrubro_codigo = '1519',
       notas = 'Código cambiado de 1519002 a 1519012 el 19/11/2026: el 1519002 de Bejerman es la válvula del KSOC-5. Esta válvula integrada Magnamed no tiene artículo en Bejerman.',
       updated_at = NOW()
 WHERE id = 7877;
UPDATE catalogo_repuestos
   SET codigo = '1519013', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL,
       bejerman_factor_conversion = NULL, subrubro_codigo = '1519',
       notas = 'Código cambiado de 1519003 a 1519013 el 19/11/2026: el 1519003 de Bejerman es la válvula del KSOC-10. Este manifold kit G4 no tiene artículo en Bejerman.',
       updated_at = NOW()
 WHERE id = 7907;

INSERT INTO catalogo_repuestos
  (codigo, nombre, bejerman_codigo, bejerman_descripcion, bejerman_controla_stock, bejerman_controla_partida,
   bejerman_factor_conversion, subrubro_codigo, tipo_articulo, estado, costo_moneda, costo_usd, costo_neto,
   stock_on_hand, stock_min, activo, notas, updated_at)
VALUES
  ('1504010', 'Par canister zeolita BMC Medical S01 5B', '1504010', 'Par canister zeolita BMC Medical SO1 5B', TRUE, FALSE, 1.000000, '1504', 'nuevo', NULL, 'USD', NULL, 0,
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7859 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1504010 de Bejerman, que hasta el 19/11/2026 estaba unida al canister Everflo con válvula (ahora 1504013). Sin costo cargado: FOB USD 1 (marcador de las OC de BMC).', NOW()),
  ('1519001', 'Válvula para concentrador EVERFLO', '1519001', 'Valvula p/concentrador EVERFLO', TRUE, FALSE, 1.000000, '1519', 'nuevo', 'Philips Respironics | EVERFLO', 'USD', 35.34, ROUND(35.34 * 1520, 2),
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 8911 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1519001 de Bejerman, que hasta el 19/11/2026 estaba unida a la electroválvula Longfian JAY-5/JAY-10 (ahora 1519011). Costo estimado: FOB USD 29,10 (OC 00002-00001371, ECE Tibbi) + 21,45 %.', NOW()),
  ('1519002', 'Válvula para concentrador KONSUNG KSOC-5', '1519002', 'Valvula para concentrador KONSUNG KSOC-5', TRUE, FALSE, 1.000000, '1519', 'nuevo', 'Konsung | KSOC-5', 'USD', NULL, 0,
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7877 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1519002 de Bejerman, que hasta el 19/11/2026 estaba unida a la válvula integrada Magnamed (ahora 1519012). Sin costo cargado.', NOW()),
  ('1519003', 'Válvula para concentrador KONSUNG KSOC-10', '1519003', 'Valvula para concentrador KONSUNG KSOC-10', TRUE, FALSE, 1.000000, '1519', 'nuevo', 'Konsung | KSOC-10', 'USD', NULL, 0,
   (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7907 AND partida = ''), 0, TRUE,
   'Ficha del artículo 1519003 de Bejerman, que hasta el 19/11/2026 estaba unida al manifold kit G4 (ahora 1519013). Sin costo cargado.', NOW());

UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1504010') WHERE repuesto_id = 7859;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1519001') WHERE repuesto_id = 8911;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1519002') WHERE repuesto_id = 7877;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1519003') WHERE repuesto_id = 7907;
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1504010') WHERE repuesto_id = 7859 AND article_code = '1504010';
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1519001') WHERE repuesto_id = 8911 AND article_code = '1519001';

-- 4) Equipos según el nombre de cada pieza.
UPDATE catalogo_repuestos SET estado = E'Longfian | JAY-5\nLongfian | JAY-10', updated_at = NOW() WHERE id = 8917;
UPDATE catalogo_repuestos SET estado = 'Longfian | JAY-5Q', updated_at = NOW() WHERE id IN (8918, 8912);
UPDATE catalogo_repuestos SET estado = E'Longfian | JAY-5\nLongfian | JAY-10\nDrive DeVilbiss Healthcare | 7305 | PD', updated_at = NOW() WHERE id = 8915;
UPDATE catalogo_repuestos SET estado = 'Longfian | JAY-5Q', updated_at = NOW() WHERE id = 8916;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (567,  '1514001', 'costo', NULL, NULL, 'Costo USD 220 → 97,16 (nacionalizado), multiplicador general → 2. Familias de compresor 19/11/2026'),
  (9250, '1514010', 'costo', NULL, NULL, 'Sin costo → USD 115,38 estimado, multiplicador general → 2. Familias de compresor 19/11/2026'),
  (9251, '1514011', 'costo', NULL, NULL, 'Sin costo → USD 170,03 estimado, multiplicador general → 1,5. Familias de compresor 19/11/2026'),
  (9248, '1514008', 'costo', NULL, NULL, 'Costo USD 95 → 71,66 estimado, multiplicador general → 2,5. Familias de compresor 19/11/2026'),
  (563,  '1504004', 'costo', NULL, NULL, 'Costo USD 140 → 109,31 (par nacionalizado). Familias de compresor 19/11/2026'),
  (3814, '1504005', 'costo', NULL, NULL, 'Costo USD 180 → 145,74 (par nacionalizado). Familias de compresor 19/11/2026'),
  (568,  '1504006', 'costo', NULL, NULL, 'Costo USD 250 → 200,39 (par nacionalizado). Familias de compresor 19/11/2026'),
  (3816, '1504007', 'costo', NULL, NULL, 'Costo USD 210 → 82,59 (nacionalizado). Familias de compresor 19/11/2026'),
  (3810, '1504001', 'costo', NULL, NULL, 'Sin costo → USD 300, multiplicador 1,3 (indicación del jefe). Familias de compresor 19/11/2026'),
  (7859, '1504013', 'costo', NULL, NULL, 'Costo USD 200 → 300, multiplicador 1,35 → 1,3 (indicación del jefe). Familias de compresor 19/11/2026'),
  (8911, '1519011', 'costo', NULL, NULL, 'Sin costo → USD 26,72 (FOB 22 + 21,45 %). Familias de compresor 19/11/2026'),
  (8912, '1519006', 'costo', NULL, NULL, 'Costo USD 65 → 26,72 (FOB 22 + 21,45 %). Familias de compresor 19/11/2026'),
  (7859, '1504013', 'recodificacion', NULL, NULL, 'Código actualizado de 1504010 a 1504013 y desvinculado de Bejerman: 1504010 es el canister de BMC S01 5B. Familias de compresor 19/11/2026'),
  (8911, '1519011', 'recodificacion', NULL, NULL, 'Código actualizado de 1519001 a 1519011 y desvinculado de Bejerman: 1519001 es la válvula del Everflo. Familias de compresor 19/11/2026'),
  (7877, '1519012', 'recodificacion', NULL, NULL, 'Código actualizado de 1519002 a 1519012 y desvinculado de Bejerman: 1519002 es la válvula del KSOC-5. Familias de compresor 19/11/2026'),
  (7907, '1519013', 'recodificacion', NULL, NULL, 'Código actualizado de 1519003 a 1519013 y desvinculado de Bejerman: 1519003 es la válvula del KSOC-10. Familias de compresor 19/11/2026'),
  (7859, '1504013', 'alta_provisoria', NULL, 'Canister ceolita EVERFLO + Válvula', 'Código local provisional; requiere vinculación explícita con Bejerman. Familias de compresor 19/11/2026'),
  (8911, '1519011', 'alta_provisoria', NULL, 'ELECTROVÁLVULA LONGFIAN JAY-5/JAY-10', 'Código local provisional; requiere vinculación explícita con Bejerman. Familias de compresor 19/11/2026'),
  (7877, '1519012', 'alta_provisoria', NULL, 'VÁLVULLA INTEGRADA MAGNAMED', 'Código local provisional; requiere vinculación explícita con Bejerman. Familias de compresor 19/11/2026'),
  (7907, '1519013', 'alta_provisoria', NULL, 'PRODUCT MANIFOLD KIT Service Part G4', 'Código local provisional; requiere vinculación explícita con Bejerman. Familias de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1504010'), '1504010', 'alta', NULL, 'Par canister zeolita BMC Medical S01 5B', 'Ficha del artículo de Bejerman 1504010, separada del canister Everflo con válvula. Familias de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1519001'), '1519001', 'alta', NULL, 'Válvula para concentrador EVERFLO', 'Ficha del artículo de Bejerman 1519001, separada de la electroválvula Longfian. Familias de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1519002'), '1519002', 'alta', NULL, 'Válvula para concentrador KONSUNG KSOC-5', 'Ficha del artículo de Bejerman 1519002, separada de la válvula Magnamed. Familias de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1519003'), '1519003', 'alta', NULL, 'Válvula para concentrador KONSUNG KSOC-10', 'Ficha del artículo de Bejerman 1519003, separada del manifold kit G4. Familias de compresor 19/11/2026'),
  (135, 'PS-025', 'baja', 'COMPRESOR COMPLETO LONGFIAN JAY-5Q', NULL, 'Duplicada de la 1514001. 9 renglones de cargas y el presupuesto 8629 pasaron a la 1514001. Familias de compresor 19/11/2026'),
  (136, 'ME-020', 'baja', 'COMPRESOR COMPLETO LONGFIAN JAY-5', NULL, 'Duplicada de la 1514010. Familias de compresor 19/11/2026'),
  (8917, '1510005', 'equipos', NULL, NULL, 'Equipos JAY-5 / JAY-10 según el nombre. Familias de compresor 19/11/2026'),
  (8918, '1510006', 'equipos', NULL, NULL, 'Equipo JAY-5Q según el nombre. Familias de compresor 19/11/2026'),
  (8915, '1517003', 'equipos', NULL, NULL, 'Se suma JAY-10 según el nombre. Familias de compresor 19/11/2026'),
  (8916, '1517004', 'equipos', NULL, NULL, 'Sólo JAY-5Q según el nombre (se sacó JAY-5). Familias de compresor 19/11/2026'),
  (8912, '1519006', 'equipos', NULL, NULL, 'Equipo JAY-5Q según el nombre. Familias de compresor 19/11/2026');

-- Postcheck.
DO $$
BEGIN
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 135) <> 0
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 567 AND id IN (74,209,255,320,434,474,499,505,804)) <> 9
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 3907 AND repuesto_id = 567 AND repuesto_codigo = '1514001') THEN
    RAISE EXCEPTION 'Postcheck: los renglones de PS-025 no quedaron como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('1504010','1519001','1519002','1519003') AND bejerman_codigo = codigo AND activo) <> 4
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (7859, 8911, 7877, 7907) AND bejerman_codigo IS NULL
           AND codigo IN ('1504013','1519011','1519012','1519013')) <> 4
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (135, 136) AND NOT activo) <> 2 THEN
    RAISE EXCEPTION 'Postcheck: las fichas no quedaron como se esperaba.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (7859, 8911, 7877, 7907))
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1519001') AND partida = '') <> 50
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1504010','1519001'))) <> 3 THEN
    RAISE EXCEPTION 'Postcheck: el stock o las compras de Bejerman no pasaron a las fichas nuevas.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (567, 9250, 9251, 9248) AND costo_usd IS NOT NULL AND multiplicador IS NOT NULL) <> 4
     OR (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Familias de compresor 19/11/2026%') <> 31 THEN
    RAISE EXCEPTION 'Postcheck: costos o registros de repuestos_cambios no son los esperados.';
  END IF;
  IF (SELECT COUNT(*) FROM ops_bkp_20261119_familias) <> 20 + 9 + 1 THEN
    RAISE EXCEPTION 'Postcheck: el respaldo no tiene las 30 filas esperadas.';
  END IF;
END
$$;

\echo '=== Fichas y precios (dólar 1.520) ==='
SELECT c.id, c.codigo, c.bejerman_codigo AS bej, c.nombre, c.activo AS act, c.costo_usd, c.multiplicador AS mult,
       ROUND(c.costo_usd * 1520 * COALESCE(c.multiplicador, 1.5)) AS precio_ars, c.stock_on_hand AS stock
  FROM catalogo_repuestos c
 WHERE c.id IN (567,9250,9251,9248,563,3814,568,3816,3810,7859,8911,8912,7877,7907,135,136)
    OR c.codigo IN ('1504010','1519001','1519002','1519003')
 ORDER BY c.codigo;
