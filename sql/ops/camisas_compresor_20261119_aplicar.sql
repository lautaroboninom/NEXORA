-- Camisas de compresor y fichas mal vinculadas del subrubro 1514. 19/11/2026.
-- Pedido del jefe (18/11/2026): Juan Coronel pidió dar de alta «camisas para compresor JAY-5Q»
-- (solicitud 92, OS 29970) y el jefe creía que ya existía. Existía: es la 1514003 de Bejerman.
-- El 19/11 el jefe aprobó el plan («ok. hacelo»): sólo en NEXORA (Bejerman conserva sus descripciones).
--
-- Evidencia (FC/PL de Longfian 24G1476 y listas de repuestos en Z:\Servicio Tecnico\1_LONGFIAN):
--   * Longfian factura «JAY-5 cylinder for compressor» (= 1514002) y «JAY-5Q cylinder for compressor»
--     (= 1514003, que SEPID cargó como «JAY-5AW»). El JAY-5Q y el JAY-5AW usan compresor de la serie
--     ZGK350; el JAY-5 y el JAY-10, de la serie ZGK500.
--   * El JAY-10 va con la camisa del JAY-5: el maestro viejo del taller le da el mismo labio de 72 mm que
--     al JAY-5 («JAY-5/JAY-10»), el taller usa los mismos labios y puso esa camisa en la OS 29809.
--   * «CAMISAS 72mm» (1510004) es una ficha local duplicada de la camisa del JAY-5.
--   * La sincronización del 27/10 unió por código fichas de NEXORA con artículos distintos de Bejerman:
--     1514004 «COMPRESOR COMPLETO JAY-10» (en Bejerman, labio 66 mm), 1514005 «SILENCIADOR KONSUNG»
--     (labio 72 mm), 1514006 «COMPRESOR AirSep New Life» (labio KSOC-5), 1514007 «COMPRESOR MOVIVAC»
--     (camisa KSOC-5) y SP818 «KIT S/CAMISAS THOMAS 2650» (kit de caja de compresor del Inogen G5).
--
-- Qué hace:
--   1) 1514002 → «Camisa para compresor LONGFIAN JAY-5 / JAY-10» y 1514003 → «Camisa para compresor
--      LONGFIAN JAY-5Q / JAY-5AW», con sus equipos y notas.
--   2) 1510004 «CAMISAS 72mm»: sus 18 renglones de cargas abiertas pasan a la 1514002 (16 JAY-5) o a la
--      1514003 (OS 29189 y 29598, JAY-5Q) y la ficha queda inactiva.
--   3) 1514007: el compresor MoviVac de la OS 29913 (carga y presupuesto 16060) pasa a la 1409059, que
--      recibe el costo (USD 72,30) y el equipo; la ficha queda como «Camisa para compresor KONSUNG KSOC-5».
--   4) 1514004: el compresor JAY-10 de la OS 29877 pasa a la 1514011, que recibe el equipo; la ficha queda
--      como el labio de 66 mm.
--   5) Piezas reales sin otra ficha: cambian de código en el lugar (conservan su historia) y se crea la ficha
--      del artículo de Bejerman que liberan, con su stock y sus compras:
--        9140 compresor AirSep 1514006 → 1514017   (nueva 1514006 «Labio sello de compresor KONSUNG KSOC-5»)
--        8919 silenciador Konsung 1514005 → 1510009 (nueva 1514005 «Labio sello de compresor de 72 MM JAY-5 / JAY-10»)
--        156 kit Thomas 2650 SP818 → 1514018      (nueva SP818 «Kit de caja de compresor G5»)
--      1510009, 1514017 y 1514018 son los primeros libres en NEXORA y en Bejerman (SEPID y MG BIO).
--   6) PS-050 y PS-051 (camisas Thomas) quedan asociadas a AirSep.
--   Los presupuestos cerrados no se tocan. A las cargas tocadas se les sube «revision» (no «scope_revision»):
--   una pantalla abierta con datos viejos pide recargar y los presupuestos siguen vigentes.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: camisas_compresor_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

-- Mismo lock que la sincronización de repuestos: no se cruza con una pasada del sync.
SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  dolar numeric;
  n integer;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Camisas de compresor 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  SELECT dolar_ars INTO dolar FROM repuestos_config ORDER BY id LIMIT 1;
  IF dolar IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520 (es %).', dolar;
  END IF;

  -- Fichas: tienen que estar exactamente como se relevaron el 19/11/2026.
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3843 AND codigo = '1514002' AND bejerman_codigo = '1514002' AND activo
                   AND nombre = 'Cilindro para compresor LONGFIAN JAY-5' AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'La ficha 3843 (1514002) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3844 AND codigo = '1514003' AND bejerman_codigo = '1514003' AND activo
                   AND nombre = 'Cilindro para compresor LONGFIAN JAY-5AW' AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'La ficha 3844 (1514003) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7900 AND codigo = '1510004' AND bejerman_codigo IS NULL AND activo
                   AND nombre = 'CAMISAS 72mm' AND estado = E'Longfian | JAY-5\nLongfian | JAY-10\nLongfian | JAY-5Q' AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'La ficha 7900 (1510004) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8914 AND codigo = '1514004' AND bejerman_codigo = '1514004' AND activo
                   AND nombre = 'COMPRESOR COMPLETO LONGFIAN JAY-10' AND estado = 'Longfian | JAY-10' AND COALESCE(BTRIM(notas),'') = ''
                   AND costo_usd = 17.00) THEN
    RAISE EXCEPTION 'La ficha 8914 (1514004) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8919 AND codigo = '1514005' AND bejerman_codigo = '1514005' AND activo
                   AND nombre = 'SILENCIADOR KONSUNG' AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = ''
                   AND costo_moneda = 'USD' AND costo_usd = 17.00 AND costo_neto = 24820.00 AND multiplicador IS NULL AND precio_venta IS NULL
                   AND subrubro_codigo = '1514' AND tipo_articulo = 'nuevo') THEN
    RAISE EXCEPTION 'La ficha 8919 (1514005) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9140 AND codigo = '1514006' AND bejerman_codigo = '1514006' AND activo
                   AND nombre = 'COMPRESOR AirSep New Life' AND estado = E'AirSep | NewLife Elite\nAirSep | NewLife Elite | 5L'
                   AND COALESCE(BTRIM(notas),'') = '' AND costo_usd = 110.00 AND subrubro_codigo = '1514' AND tipo_articulo = 'nuevo') THEN
    RAISE EXCEPTION 'La ficha 9140 (1514006) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9239 AND codigo = '1514007' AND bejerman_codigo = '1514007' AND activo
                   AND nombre = 'COMPRESOR MOVIVAC - WA70DCB12V(CHINO)' AND estado = 'Movi-vac | A-550' AND COALESCE(BTRIM(notas),'') = ''
                   AND costo_moneda = 'USD' AND costo_usd = 72.30 AND costo_neto = 109896.00) THEN
    RAISE EXCEPTION 'La ficha 9239 (1514007) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 156 AND codigo = 'SP818' AND bejerman_codigo = 'SP818' AND activo
                   AND nombre = 'KIT S/CAMISAS COMPRESOR THOMAS 2650 (GRANDES)' AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = ''
                   AND costo_usd = 33.00 AND subrubro_codigo = '1408' AND tipo_articulo = 'nuevo') THEN
    RAISE EXCEPTION 'La ficha 156 (SP818) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 157 AND codigo = 'PS-050' AND COALESCE(BTRIM(estado),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 158 AND codigo = 'PS-051' AND COALESCE(BTRIM(estado),'') = '') THEN
    RAISE EXCEPTION 'Las fichas PS-050 o PS-051 cambiaron.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9312 AND codigo = '1409059' AND bejerman_codigo = '1409059' AND activo
                   AND costo_usd IS NULL AND COALESCE(costo_neto,0) = 0 AND COALESCE(BTRIM(estado),'') = '') THEN
    RAISE EXCEPTION 'La ficha 9312 (1409059) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9251 AND codigo = '1514011' AND bejerman_codigo = '1514011' AND activo
                   AND COALESCE(BTRIM(estado),'') = '') THEN
    RAISE EXCEPTION 'La ficha 9251 (1514011) cambió.';
  END IF;

  -- Códigos y nombres nuevos libres.
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) IN ('1510009','1514017','1514018')
                 OR UPPER(BTRIM(COALESCE(bejerman_codigo,''))) IN ('1510009','1514017','1514018')) THEN
    RAISE EXCEPTION 'Alguno de los códigos 1510009, 1514017 o 1514018 ya está usado.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE LOWER(BTRIM(nombre)) IN (
               LOWER('Camisa para compresor LONGFIAN JAY-5 / JAY-10'), LOWER('Camisa para compresor LONGFIAN JAY-5Q / JAY-5AW'),
               LOWER('Camisa para compresor KONSUNG KSOC-5'), LOWER('Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW'),
               LOWER('Labio sello de compresor KONSUNG KSOC-5'), LOWER('Labio sello de compresor de 72 MM JAY-5 / JAY-10'),
               LOWER('Kit de caja de compresor G5'))) THEN
    RAISE EXCEPTION 'Ya hay una ficha con alguno de los nombres nuevos.';
  END IF;

  -- Cargas técnicas: exactamente los renglones relevados.
  SELECT COUNT(*) INTO n FROM technical_intervention_items WHERE repuesto_id = 7900;
  IF n <> 18 OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 7900 AND id NOT IN
       (114,315,330,370,384,394,405,421,428,451,558,613,631,716,765,775,790,799)) THEN
    RAISE EXCEPTION 'Los renglones con la 1510004 cambiaron (hay %).', n;
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items t JOIN ingresos i ON i.id = t.ingreso_id JOIN devices d ON d.id = i.device_id
        JOIN models m ON m.id = d.model_id
       WHERE t.repuesto_id = 7900 AND m.nombre = 'JAY-5Q') <> 2
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 384 AND ingreso_id = 29189 AND repuesto_id = 7900)
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 631 AND ingreso_id = 29598 AND repuesto_id = 7900) THEN
    RAISE EXCEPTION 'Los dos JAY-5Q con la 1510004 ya no son las OS 29189 y 29598.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items a JOIN technical_intervention_items b ON b.ingreso_id = a.ingreso_id
              WHERE a.repuesto_id = 7900 AND b.repuesto_id IN (3843,3844)) THEN
    RAISE EXCEPTION 'Alguna carga con la 1510004 ya tiene la 1514002 o la 1514003.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id IN (8914,9239,9140,8919,156)) <> 3
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 902 AND ingreso_id = 29877 AND repuesto_id = 8914)
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 933 AND ingreso_id = 29913 AND repuesto_id = 9239)
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 1114 AND ingreso_id = 29925 AND repuesto_id = 9140) THEN
    RAISE EXCEPTION 'Las cargas con 1514004, 1514006, 1514007, 1514005 o SP818 cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE ingreso_id = 29877 AND repuesto_id = 9251)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE ingreso_id = 29913 AND repuesto_id = 9312) THEN
    RAISE EXCEPTION 'La OS 29877 ya tiene la 1514011 o la OS 29913 ya tiene la 1409059.';
  END IF;

  -- Presupuestos abiertos: sólo los dos relevados.
  IF (SELECT COUNT(*) FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
       WHERE qi.repuesto_id IN (7900,8914,9239,9140,8919,156) AND q.estado::text IN ('pendiente','emitido','presupuestado')) <> 2
     OR NOT EXISTS (SELECT 1 FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
                     WHERE qi.id = 4668 AND qi.quote_id = 16060 AND qi.repuesto_id = 9239 AND qi.repuesto_codigo = '1514007' AND q.estado::text = 'presupuestado')
     OR NOT EXISTS (SELECT 1 FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
                     WHERE qi.id = 4897 AND qi.quote_id = 16116 AND qi.repuesto_id = 9140 AND qi.repuesto_codigo = '1514006' AND q.estado::text = 'pendiente') THEN
    RAISE EXCEPTION 'Los presupuestos abiertos con estas fichas cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones
              WHERE request_payload::text ~ '(1514004|1514005|1514006|1514007|SP818|1510004)') THEN
    RAISE EXCEPTION 'Hay operaciones de stock con alguno de estos códigos.';
  END IF;
END
$$;

-- 1) Camisas Longfian: nombre por modelo, equipos y especificación.
UPDATE catalogo_repuestos
   SET nombre = 'Camisa para compresor LONGFIAN JAY-5 / JAY-10',
       estado = E'Longfian | JAY-5\nLongfian | JAY-10',
       notas = 'Longfian la factura como «JAY-5 cylinder for compressor» (FC 24G1476). Compresores de la serie ZGK500: JAY-5 ZGK500P2-90, JAY-10 ZGK500A-110. JAY-10 según el uso del taller (OS 29809) y el maestro viejo, que le da el mismo labio de 72 mm que al JAY-5; Longfian no la vende aparte para el JAY-10. Diámetro externo ~72 mm según el jefe (sin medir). Reemplaza a la ficha local 1510004 «CAMISAS 72mm».',
       updated_at = NOW()
 WHERE id = 3843;
UPDATE catalogo_repuestos
   SET nombre = 'Camisa para compresor LONGFIAN JAY-5Q / JAY-5AW',
       estado = E'Longfian | JAY-5Q\nLongfian | JAY-5AW',
       notas = 'Longfian la factura como «JAY-5Q cylinder for compressor» (FC 24G1476); en Bejerman figura como JAY-5AW. El JAY-5Q y el JAY-5AW usan compresores de la serie ZGK350 (ZGK350P2-75 y ZGK350P1-68). Más chica que la del JAY-5 (1514002).',
       updated_at = NOW()
 WHERE id = 3844;

-- 2) «CAMISAS 72mm»: sus renglones abiertos pasan a la camisa que corresponde y la ficha queda inactiva.
UPDATE technical_intervention_items
   SET repuesto_id = CASE WHEN id IN (384, 631) THEN 3844 ELSE 3843 END
 WHERE repuesto_id = 7900 AND id IN (114,315,330,370,384,394,405,421,428,451,558,613,631,716,765,775,790,799);
UPDATE catalogo_repuestos
   SET activo = FALSE,
       notas = 'Duplicada: es la camisa del JAY-5 / JAY-10, ficha 1514002. Dada de baja el 19/11/2026; en los JAY-5Q va la 1514003. Sus 9 de stock local se resuelven con el conteo de la 1514002.',
       updated_at = NOW()
 WHERE id = 7900;

-- 3) Compresor MoviVac de la OS 29913: a la 1409059. La 9239 queda como la camisa KSOC-5 de Bejerman.
UPDATE technical_intervention_items SET repuesto_id = 9312 WHERE id = 933 AND repuesto_id = 9239;
UPDATE quote_items SET repuesto_id = 9312, repuesto_codigo = '1409059' WHERE id = 4668 AND repuesto_id = 9239;
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '9239'
                                         THEN e || jsonb_build_object('repuesto_id', 9312, 'codigo', '1409059') ELSE e END ORDER BY o), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, o)))
 WHERE q.id = 16060 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';
UPDATE catalogo_repuestos
   SET costo_moneda = 'USD', costo_usd = 72.30, costo_neto = 109896.00, estado = 'Movi-vac | A-550', updated_at = NOW()
 WHERE id = 9312;
UPDATE catalogo_repuestos
   SET nombre = 'Camisa para compresor KONSUNG KSOC-5',
       estado = 'Konsung | KSOC-5',
       costo_usd = NULL, costo_neto = 0,
       notas = 'Hasta el 19/11/2026 se llamaba «COMPRESOR MOVIVAC - WA70DCB12V(CHINO)» por un choque de código: el compresor MoviVac es la 1409059. Los presupuestos de MoviVac anteriores quedaron con esta ficha. Sin costo cargado: FOB USD 1 (FCI 60309003 de Konsung, 26/05/2026).',
       updated_at = NOW()
 WHERE id = 9239;

-- 4) Compresor JAY-10 de la OS 29877: a la 1514011. La 8914 queda como el labio de 66 mm de Bejerman.
UPDATE technical_intervention_items SET repuesto_id = 9251 WHERE id = 902 AND repuesto_id = 8914;
UPDATE catalogo_repuestos SET estado = 'Longfian | JAY-10', updated_at = NOW() WHERE id = 9251;
UPDATE catalogo_repuestos
   SET nombre = 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW',
       estado = NULL,
       notas = 'Hasta el 19/11/2026 se llamaba «COMPRESOR COMPLETO LONGFIAN JAY-10» por un choque de código: el compresor del JAY-10 es la 1514011. Longfian lo factura como «JAY-5Q piston cup» (FC 24G1476). Falta unificarlo con LA001 y con la ficha local 1518002.',
       updated_at = NOW()
 WHERE id = 8914;

UPDATE technical_interventions SET revision = revision + 1
 WHERE ingreso_id IN (28173,29125,29147,29154,29189,29194,29210,29239,29240,29273,29479,29579,29598,29730,29769,29782,29795,29797,29913,29877);

-- 5) Piezas reales que cambian de código en el lugar y fichas nuevas para los artículos de Bejerman.
UPDATE catalogo_repuestos
   SET codigo = '1514017', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL,
       bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = -3,
       notas = 'Código cambiado de 1514006 a 1514017 el 19/11/2026: el 1514006 de Bejerman es el labio del compresor KONSUNG KSOC-5. Este compresor no tiene artículo en Bejerman. Stock local repuesto a -3, el saldo de sus egresos.',
       updated_at = NOW()
 WHERE id = 9140;
UPDATE catalogo_repuestos
   SET codigo = '1510009', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL,
       bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, subrubro_codigo = '1510', stock_on_hand = 0,
       costo_usd = NULL, costo_neto = 0,
       notas = 'Código cambiado de 1514005 a 1510009 el 19/11/2026: el 1514005 de Bejerman es el labio de 72 mm. Sin costo cargado: los USD 17 eran los del labio.',
       updated_at = NOW()
 WHERE id = 8919;
UPDATE catalogo_repuestos
   SET codigo = '1514018', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL,
       bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, subrubro_codigo = '1514', estado = 'AirSep',
       notas = 'Código cambiado de SP818 a 1514018 el 19/11/2026: el SP818 de Bejerman es el kit de caja de compresor del Inogen G5. Costo de referencia: USD 33 de SYNCROTECH (2011).',
       updated_at = NOW()
 WHERE id = 156;

INSERT INTO catalogo_repuestos
  (codigo, nombre, bejerman_codigo, bejerman_descripcion, bejerman_controla_stock, bejerman_controla_partida,
   bejerman_factor_conversion, subrubro_codigo, tipo_articulo, estado, costo_moneda, costo_usd, costo_neto,
   stock_on_hand, stock_min, activo, notas, updated_at)
VALUES
  ('1514006', 'Labio sello de compresor KONSUNG KSOC-5', '1514006', 'Labio sello de compresor KONSUNG KSOC-5', TRUE, FALSE,
   1.000000, '1514', 'nuevo', 'Konsung | KSOC-5', 'USD', NULL, 0, 0, 0, TRUE,
   'Ficha del artículo 1514006 de Bejerman, que hasta el 19/11/2026 estaba unida al compresor AirSep (ahora 1514017). Sin costo cargado: FOB USD 1,40 (FCI 60309003 de Konsung, 26/05/2026).', NOW()),
  ('1514005', 'Labio sello de compresor de 72 MM JAY-5 / JAY-10', '1514005', 'Labio sello de compresor de 72 MM JAY-5', TRUE, FALSE,
   1.000000, '1514', 'nuevo', NULL, 'USD', 17.00, 24820.00, 102, 0, TRUE,
   'Ficha del artículo 1514005 de Bejerman, que hasta el 19/11/2026 estaba unida al silenciador Konsung (ahora 1510009). Longfian lo factura como «JAY-5 piston cup» (FC 24G1476). Falta unificarlo con LA002 y con la ficha local 1518001.', NOW()),
  ('SP818', 'Kit de caja de compresor G5', 'SP818', 'Kit de caja de compresor G5', TRUE, FALSE,
   1.000000, '1408', 'nuevo', 'Inogen | ONE | G5', 'USD', NULL, 0, 0, 0, TRUE,
   'Ficha del artículo SP818 de Bejerman, que hasta el 19/11/2026 estaba unida al kit Thomas 2650 (ahora 1514018).', NOW());

UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514006') WHERE repuesto_id = 9140;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514005') WHERE repuesto_id = 8919;
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = 'SP818') WHERE repuesto_id = 156;
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514006')
 WHERE repuesto_id = 9140 AND article_code = '1514006';
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514005')
 WHERE repuesto_id = 8919 AND article_code = '1514005';
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = 'SP818')
 WHERE repuesto_id = 156 AND article_code = 'SP818';

-- El presupuesto abierto del compresor AirSep muestra el código nuevo.
UPDATE quote_items SET repuesto_codigo = '1514017' WHERE id = 4897 AND repuesto_id = 9140;
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '9140'
                                         THEN e || jsonb_build_object('codigo', '1514017') ELSE e END ORDER BY o), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, o)))
 WHERE q.id = 16116 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';

-- 6) Camisas Thomas: son de AirSep (la línea «AirSep» cubre todos sus modelos).
UPDATE catalogo_repuestos SET estado = 'AirSep', updated_at = NOW() WHERE id IN (157, 158);

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (3843, '1514002', 'renombre', 'Cilindro para compresor LONGFIAN JAY-5', 'Camisa para compresor LONGFIAN JAY-5 / JAY-10',
   'Nombre por modelo y equipos JAY-5 / JAY-10. Camisas de compresor 19/11/2026'),
  (3844, '1514003', 'renombre', 'Cilindro para compresor LONGFIAN JAY-5AW', 'Camisa para compresor LONGFIAN JAY-5Q / JAY-5AW',
   'Es la camisa del JAY-5Q (Longfian: «JAY-5Q cylinder for compressor»). Equipos JAY-5Q / JAY-5AW. Camisas de compresor 19/11/2026'),
  (7900, '1510004', 'baja', 'CAMISAS 72mm', NULL,
   'Duplicada de la 1514002. Sus 18 renglones de cargas abiertas pasaron a la 1514002 (16) y a la 1514003 (OS 29189 y 29598, JAY-5Q). Camisas de compresor 19/11/2026'),
  (9239, '1514007', 'renombre', 'COMPRESOR MOVIVAC - WA70DCB12V(CHINO)', 'Camisa para compresor KONSUNG KSOC-5',
   'Choque de código con Bejerman. El compresor MoviVac de la OS 29913 (carga y presupuesto 16060) pasó a la 1409059. Costo antes USD 72,30, ahora sin costo. Camisas de compresor 19/11/2026'),
  (9312, '1409059', 'costo', NULL, NULL,
   'Costo cargado: USD 72,30, el que tenía la ficha 9239 cuando se usaba para el compresor MoviVac. Equipo Movi-vac | A-550. Camisas de compresor 19/11/2026'),
  (8914, '1514004', 'renombre', 'COMPRESOR COMPLETO LONGFIAN JAY-10', 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW',
   'Choque de código con Bejerman. El compresor JAY-10 de la OS 29877 pasó a la 1514011. Equipos antes Longfian | JAY-10, ahora ninguno hasta unificar los labios. Camisas de compresor 19/11/2026'),
  (9140, '1514017', 'recodificacion', NULL, NULL,
   'Código actualizado de 1514006 a 1514017 y desvinculado de Bejerman: 1514006 es el labio del KONSUNG KSOC-5. Camisas de compresor 19/11/2026'),
  (9140, '1514017', 'alta_provisoria', NULL, 'COMPRESOR AirSep New Life',
   'Código local provisional; requiere vinculación explícita con Bejerman. Camisas de compresor 19/11/2026'),
  (8919, '1510009', 'recodificacion', NULL, NULL,
   'Código actualizado de 1514005 a 1510009 y desvinculado de Bejerman: 1514005 es el labio de 72 mm. Costo antes USD 17 (del labio), ahora sin costo. Camisas de compresor 19/11/2026'),
  (8919, '1510009', 'alta_provisoria', NULL, 'SILENCIADOR KONSUNG',
   'Código local provisional; requiere vinculación explícita con Bejerman. Camisas de compresor 19/11/2026'),
  (156, '1514018', 'recodificacion', NULL, NULL,
   'Código actualizado de SP818 a 1514018 y desvinculado de Bejerman: SP818 es el kit de caja de compresor del Inogen G5. Equipo AirSep. Camisas de compresor 19/11/2026'),
  (156, '1514018', 'alta_provisoria', NULL, 'KIT S/CAMISAS COMPRESOR THOMAS 2650 (GRANDES)',
   'Código local provisional; requiere vinculación explícita con Bejerman. Camisas de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1514006'), '1514006', 'alta', NULL, 'Labio sello de compresor KONSUNG KSOC-5',
   'Ficha del artículo de Bejerman 1514006, separada del compresor AirSep. Camisas de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1514005'), '1514005', 'alta', NULL, 'Labio sello de compresor de 72 MM JAY-5 / JAY-10',
   'Ficha del artículo de Bejerman 1514005, separada del silenciador Konsung. Camisas de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'SP818'), 'SP818', 'alta', NULL, 'Kit de caja de compresor G5',
   'Ficha del artículo de Bejerman SP818, separada del kit Thomas 2650. Camisas de compresor 19/11/2026');

-- Postcheck.
DO $$
BEGIN
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 7900) <> 0
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (384, 631) AND repuesto_id = 3844) <> 2
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 3843
           AND id IN (114,315,330,370,394,405,421,428,451,558,613,716,765,775,790,799)) <> 16 THEN
    RAISE EXCEPTION 'Postcheck: los renglones de la 1510004 no quedaron como se esperaba.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 933 AND repuesto_id = 9312)
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 902 AND repuesto_id = 9251)
     OR NOT EXISTS (SELECT 1 FROM technical_intervention_items WHERE id = 1114 AND repuesto_id = 9140)
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 4668 AND repuesto_id = 9312 AND repuesto_codigo = '1409059')
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 4897 AND repuesto_id = 9140 AND repuesto_codigo = '1514017') THEN
    RAISE EXCEPTION 'Postcheck: las órdenes abiertas no quedaron como se esperaba.';
  END IF;
  IF EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(COALESCE(q.technical_snapshot->'items','[]'::jsonb)) e
              WHERE q.id IN (16060, 16116) AND (e->>'repuesto_id' = '9239' OR (e->>'repuesto_id' = '9140' AND e->>'codigo' <> '1514017'))) THEN
    RAISE EXCEPTION 'Postcheck: la foto técnica de los presupuestos 16060 o 16116 no quedó al día.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('1514005','1514006','SP818') AND bejerman_codigo = codigo AND activo) <> 3
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9140, 8919, 156) AND bejerman_codigo IS NULL
           AND codigo IN ('1514017','1510009','1514018')) <> 3
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7900 AND NOT activo) THEN
    RAISE EXCEPTION 'Postcheck: las fichas no quedaron como se esperaba.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (9140, 8919, 156))
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman
          WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514005')) <> 102 THEN
    RAISE EXCEPTION 'Postcheck: el stock de Bejerman no pasó a las fichas nuevas.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Camisas de compresor 19/11/2026%') <> 15 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron los 15 registros en repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Fichas ==='
SELECT c.id, c.codigo, c.bejerman_codigo AS bej, c.nombre, c.activo, c.costo_usd, c.stock_on_hand AS stock,
       replace(COALESCE(c.estado,''), E'\n', ' // ') AS equipos
  FROM catalogo_repuestos c
 WHERE c.id IN (3843,3844,7900,8914,8919,9140,9239,156,157,158,9312,9251) OR c.codigo IN ('1514005','1514006','SP818')
 ORDER BY c.codigo;

\echo '=== Registro en repuestos_cambios ==='
SELECT id, repuesto_id, codigo, accion, nombre_prev, nombre_new FROM repuestos_cambios
 WHERE nota LIKE '%Camisas de compresor 19/11/2026%' ORDER BY id;
