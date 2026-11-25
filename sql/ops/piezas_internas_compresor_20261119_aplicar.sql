-- Piezas internas de compresor: camisa del JAY-10, costo nacionalizado, multiplicador 3 y labios unificados. 19/11/2026.
-- Sigue a camisas_compresor_20261119_aplicar.sql (aplicado el 19/11). Pedido del jefe el 19/11/2026:
--   «el labio es el mismo pero la camisa no siempre es la misma porque puede ser más alta … la camisa de JAY-10
--    es del mismo diámetro pero más alta»; «el costo que le querés poner está bien pero a los componentes
--    internos de compresor ponele multiplicador por 3»; stock e inventario se resuelven después.
--
-- Evidencia:
--   * Compresores Gleeman (Changzhou): la cifra después del guion es el caudal. JAY-5 = ZGK500P2-90 (90 L/min) y
--     JAY-10 = ZGK500A-110 (110 L/min): misma serie y mismo labio de 72 mm, más caudal. Longfian nunca vendió la
--     camisa del JAY-10 (no está en su lista ni en ninguna OC o FCI de Bejerman): se crea su ficha aparte.
--   * La lista vigente de Longfian es una sola para «JAY5Q o JAY5AW» (compresor ZGK350P1-68, con «cup» y
--     «cylinder»). Longfian factura «JAY-5Q cylinder / piston cup / COMPRESORES» (24G1476) y SEPID los cargó como 5AW.
--   * Costo nacionalizado de camisas y labios Longfian: USD 7,2871 («Costo Nac», COSTO LONGFIAN 24G1476.xlsx,
--     FOB USD 6 + 21,45 % de derechos y gastos). El compresor del 5Q/5AW da USD 97,16 (no se cambia acá).
--   * Konsung KSOC-5: FOB USD 1 la camisa y USD 1,40 el labio (FCI 60309003, 26/05/2026, todavía sin costeo):
--     se estiman con el mismo 21,45 % hasta tener el costeo.
--
-- Qué hace (sólo NEXORA; Bejerman va por separado):
--   1) 1514002 vuelve a ser sólo del JAY-5 y se crea 1514019 «Camisa para compresor LONGFIAN JAY-10» (local
--      hasta darla de alta en Bejerman con el modelo 1514002).
--   2) Camisas y labios Longfian (1514002–1514005, 1514019, LA001, LA002): costo USD 7,29 y multiplicador 3.
--   3) Labios locales duplicados: 1518001 → 1514005 (72 mm) y 1518002 → 1514004 (66 mm) en las cargas y en los
--      presupuestos abiertos; las dos fichas locales quedan inactivas. LA001/LA002 siguen activas (tienen el stock
--      de Bejerman) y sin equipos, para que el buscador sugiera las 1514.
--   4) Multiplicador 3 en el resto de las piezas internas: camisas y labios Konsung (con costo estimado los del
--      KSOC-5), flapper JAY-5, camisas y kit Thomas, rodamientos de biela y labio de la bomba de vacío Motorcom.
--   5) 1514001 pasa a llamarse «Compresor LONGFIAN JAY-5Q / JAY-5AW» y suma esos equipos (costo sin cambiar).
--   Los presupuestos cerrados no se tocan; a las cargas tocadas se les sube «revision» (no «scope_revision»).
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: piezas_internas_compresor_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  n integer;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Piezas internas de compresor 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Camisas de compresor 19/11/2026%') <> 15 THEN
    RAISE EXCEPTION 'Falta la corrección anterior (camisas_compresor_20261119_aplicar.sql).';
  END IF;
  IF (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1) IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520.';
  END IF;

  -- Fichas: exactamente como se relevaron el 19/11/2026.
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3843 AND codigo = '1514002' AND bejerman_codigo = '1514002' AND activo
                   AND nombre = 'Camisa para compresor LONGFIAN JAY-5 / JAY-10' AND estado = E'Longfian | JAY-5\nLongfian | JAY-10'
                   AND costo_moneda = 'USD' AND costo_usd = 17.00 AND multiplicador IS NULL) THEN
    RAISE EXCEPTION 'La ficha 3843 (1514002) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3844 AND codigo = '1514003' AND activo
                   AND nombre = 'Camisa para compresor LONGFIAN JAY-5Q / JAY-5AW' AND costo_usd = 17.00 AND multiplicador IS NULL) THEN
    RAISE EXCEPTION 'La ficha 3844 (1514003) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8914 AND codigo = '1514004' AND activo
                   AND nombre = 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW' AND estado IS NULL AND costo_usd = 17.00 AND multiplicador IS NULL) THEN
    RAISE EXCEPTION 'La ficha 8914 (1514004) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9357 AND codigo = '1514005' AND activo
                   AND nombre = 'Labio sello de compresor de 72 MM JAY-5 / JAY-10' AND estado IS NULL AND costo_usd = 17.00 AND multiplicador IS NULL) THEN
    RAISE EXCEPTION 'La ficha 9357 (1514005) cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9265 AND codigo = 'LA001' AND bejerman_codigo = 'LA001' AND activo
                   AND costo_usd IS NULL AND multiplicador IS NULL AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9266 AND codigo = 'LA002' AND bejerman_codigo = 'LA002' AND activo
                   AND costo_usd IS NULL AND multiplicador IS NULL AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'Las fichas LA001 o LA002 cambiaron.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7893 AND codigo = '1518001' AND bejerman_codigo IS NULL AND activo
                   AND nombre = 'LABIOS PARA COMPRESOR LONGFIAN JAY-5/JAY-10' AND multiplicador = 1.5 AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7895 AND codigo = '1518002' AND bejerman_codigo IS NULL AND activo
                   AND nombre = 'LABIOS PARA COMPRESOR LONGFIAN JAY-5Q' AND multiplicador = 1.5 AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'Las fichas locales 1518001 o 1518002 cambiaron.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9356 AND codigo = '1514006' AND costo_usd IS NULL AND multiplicador IS NULL)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9239 AND codigo = '1514007' AND costo_usd IS NULL AND multiplicador IS NULL)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9254 AND codigo = '1514014' AND costo_usd IS NULL AND multiplicador IS NULL
                     AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = '')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9255 AND codigo = '1514015' AND costo_usd IS NULL AND multiplicador IS NULL
                     AND COALESCE(BTRIM(estado),'') = '' AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'Las fichas Konsung 1514006, 1514007, 1514014 o 1514015 cambiaron.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9341,156,157,158,8915,8916,8701) AND multiplicador IS NULL AND activo) <> 7 THEN
    RAISE EXCEPTION 'Alguna de las fichas 1514016, 1514018, PS-050, PS-051, 1517003, 1517004 o 1421001 ya tiene multiplicador o está inactiva.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 567 AND codigo = '1514001' AND nombre = 'Compresor LONGFIAN JAY-5AW'
                   AND estado = 'Philips Respironics | EVERFLO' AND COALESCE(BTRIM(notas),'') = '') THEN
    RAISE EXCEPTION 'La ficha 567 (1514001) cambió.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE UPPER(BTRIM(codigo)) = '1514019' OR UPPER(BTRIM(COALESCE(bejerman_codigo,''))) = '1514019'
                OR LOWER(BTRIM(nombre)) IN (LOWER('Camisa para compresor LONGFIAN JAY-10'), LOWER('Camisa para compresor LONGFIAN JAY-5'),
                                           LOWER('Compresor LONGFIAN JAY-5Q / JAY-5AW'))) THEN
    RAISE EXCEPTION 'El código 1514019 o alguno de los nombres nuevos ya está usado.';
  END IF;

  -- Cargas: exactamente los renglones relevados con los labios locales, y ninguna con los dos labios a la vez.
  SELECT COUNT(*) INTO n FROM technical_intervention_items WHERE repuesto_id IN (7893, 7895);
  IF n <> 45
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 7893 AND id NOT IN
          (62,112,131,249,314,328,343,347,354,368,392,403,412,419,426,449,467,556,564,578,611,706,714,730,749,763,773,788,797,848,874,1087,1148,1183))
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 7895 AND id NOT IN
          (283,362,383,493,545,630,638,691,738,832,1192)) THEN
    RAISE EXCEPTION 'Los renglones con 1518001 o 1518002 cambiaron (hay %).', n;
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items a JOIN technical_intervention_items b ON b.ingreso_id = a.ingreso_id
              WHERE a.repuesto_id IN (7893, 7895) AND b.repuesto_id IN (8914, 9357, 9265, 9266)) THEN
    RAISE EXCEPTION 'Alguna carga con un labio local ya tiene el labio de Bejerman.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id IN (3843, 3844, 8914, 9357, 9265, 9266, 7893, 7895)
               AND ingreso_id IN (SELECT i.id FROM ingresos i JOIN devices d ON d.id = i.device_id JOIN models m ON m.id = d.model_id
                                   WHERE m.nombre IN ('JAY-10'))) THEN
    RAISE EXCEPTION 'Hay una carga de JAY-10 con camisas o labios: revisarla antes.';
  END IF;

  -- Presupuestos abiertos con los labios locales: sólo los cuatro relevados.
  IF (SELECT COUNT(*) FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
       WHERE qi.repuesto_id IN (7893, 7895) AND q.estado::text IN ('pendiente','emitido','presupuestado')) <> 4
     OR (SELECT COUNT(*) FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
          WHERE qi.id IN (4315, 4810, 4886, 4902) AND qi.repuesto_id = 7893 AND qi.repuesto_codigo = '1518001'
            AND q.estado::text IN ('pendiente','presupuestado')) <> 4 THEN
    RAISE EXCEPTION 'Los presupuestos abiertos con 1518001 o 1518002 cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones
              WHERE quote_id IN (8969, 16105, 16115, 16118) OR request_payload::text ~ '(1518001|1518002)') THEN
    RAISE EXCEPTION 'Hay operaciones de stock con los labios locales o con esos presupuestos.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_piezas_internas') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_piezas_internas.';
  END IF;
END
$$;

-- Respaldo de las filas tal como estaban, para la reversión exacta.
CREATE TABLE ops_bkp_20261119_piezas_internas (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL,
                                              PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_piezas_internas
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c
 WHERE id IN (3843,3844,8914,9357,9265,9266,7893,7895,9356,9239,9254,9255,9341,156,157,158,8915,8916,8701,567)
UNION ALL
SELECT 'technical_intervention_items', id, to_jsonb(t) FROM technical_intervention_items t WHERE repuesto_id IN (7893, 7895)
UNION ALL
SELECT 'quote_items', id, to_jsonb(qi) FROM quote_items qi WHERE id IN (4315, 4810, 4886, 4902)
UNION ALL
SELECT 'quotes', id, jsonb_build_object('id', id, 'technical_snapshot', technical_snapshot) FROM quotes WHERE id IN (16105, 16115, 16118);

-- 1) Camisa del JAY-5 sola y camisa nueva del JAY-10.
UPDATE catalogo_repuestos
   SET nombre = 'Camisa para compresor LONGFIAN JAY-5',
       estado = 'Longfian | JAY-5',
       costo_moneda = 'USD', costo_usd = 7.29, costo_neto = 11080.80, multiplicador = 3,
       notas = 'Longfian la factura como «JAY-5 cylinder for compressor» (FC 24G1476). Compresor ZGK500P2-90 (90 L/min). No va en el JAY-10: su compresor (ZGK500A-110, 110 L/min) usa el mismo labio de 72 mm pero, según el jefe, una camisa más alta (1514019). Diámetro externo ~72 mm (sin medir). Costo: «Costo Nac» USD 7,2871 de COSTO LONGFIAN 24G1476.xlsx (FOB USD 6 + 21,45 %). Multiplicador 3 por ser pieza interna de compresor (jefe, 19/11/2026). Reemplaza a la ficha local 1510004 «CAMISAS 72mm».',
       updated_at = NOW()
 WHERE id = 3843;

INSERT INTO catalogo_repuestos
  (codigo, nombre, subrubro_codigo, tipo_articulo, estado, costo_moneda, costo_usd, costo_neto, multiplicador,
   stock_on_hand, stock_min, activo, notas, updated_at)
VALUES
  ('1514019', 'Camisa para compresor LONGFIAN JAY-10', '1514', 'nuevo', 'Longfian | JAY-10', 'USD', 7.29, 11080.80, 3, 0, 0, TRUE,
   'Camisa del compresor ZGK500A-110 (110 L/min) del JAY-10: mismo diámetro y mismo labio de 72 mm que la del JAY-5, pero más alta según el jefe (19/11/2026); falta medirla. Longfian no la tiene en su lista ni se compró nunca: pedirla en la próxima OC como «JAY-10 cylinder for compressor». Costo de referencia: el de la camisa del JAY-5 (USD 7,29 nacionalizado); actualizar con la compra. Multiplicador 3 por ser pieza interna de compresor.',
   NOW());

-- 2) Camisas y labios Longfian: costo nacionalizado y multiplicador 3.
UPDATE catalogo_repuestos
   SET costo_moneda = 'USD', costo_usd = 7.29, costo_neto = 11080.80, multiplicador = 3,
       notas = 'Longfian la factura como «JAY-5Q cylinder for compressor» (FC 24G1476); en Bejerman figura como JAY-5AW. La lista vigente de Longfian es una sola para «JAY5Q o JAY5AW» (compresor ZGK350P1-68, con camisa y labio). Los JAY-5Q viejos traían el ZGK350P2-75: si alguna camisa no calza, medirla. Más chica que la del JAY-5 (1514002). Costo: «Costo Nac» USD 7,2871 (COSTO LONGFIAN 24G1476.xlsx). Multiplicador 3 por ser pieza interna de compresor (jefe, 19/11/2026).',
       updated_at = NOW()
 WHERE id = 3844;
UPDATE catalogo_repuestos
   SET estado = E'Longfian | JAY-5Q\nLongfian | JAY-5AW',
       costo_moneda = 'USD', costo_usd = 7.29, costo_neto = 11080.80, multiplicador = 3,
       notas = 'Longfian lo factura como «JAY-5Q piston cup» (FC 24G1476). Hasta el 19/11/2026 se llamaba «COMPRESOR COMPLETO LONGFIAN JAY-10» por un choque de código: el compresor del JAY-10 es la 1514011. Reemplaza a la ficha local 1518002 (19/11/2026). LA001 es el mismo labio con el código viejo de Bejerman: se unifica en el inventario. Costo: «Costo Nac» USD 7,2871 (24G1476). Multiplicador 3 por ser pieza interna de compresor.',
       updated_at = NOW()
 WHERE id = 8914;
UPDATE catalogo_repuestos
   SET estado = E'Longfian | JAY-5\nLongfian | JAY-10',
       costo_moneda = 'USD', costo_usd = 7.29, costo_neto = 11080.80, multiplicador = 3,
       notas = 'Longfian lo factura como «JAY-5 piston cup» (FC 24G1476). Mismo labio en el JAY-5 y el JAY-10. Ficha del artículo 1514005 de Bejerman, que hasta el 19/11/2026 estaba unida al silenciador Konsung (ahora 1510009). Reemplaza a la ficha local 1518001 (19/11/2026). LA002 es el mismo labio con el código viejo de Bejerman: se unifica en el inventario. Costo: «Costo Nac» USD 7,2871 (24G1476). Multiplicador 3 por ser pieza interna de compresor.',
       updated_at = NOW()
 WHERE id = 9357;
UPDATE catalogo_repuestos
   SET costo_moneda = 'USD', costo_usd = 7.29, costo_neto = 11080.80, multiplicador = 3,
       notas = CASE id
         WHEN 9265 THEN 'Mismo labio de 66 mm (JAY-5Q / JAY-5AW) que la 1514004, con el código viejo de Bejerman (compras de 2022–2023). Sin equipos a propósito: el buscador sugiere la 1514004. Su stock pasa a la 1514004 en el inventario. Costo y multiplicador iguales a la 1514004.'
         ELSE 'Mismo labio de 72 mm (JAY-5 / JAY-10) que la 1514005, con el código viejo de Bejerman (compras de 2022–2023). Sin equipos a propósito: el buscador sugiere la 1514005. Su stock pasa a la 1514005 en el inventario. Costo y multiplicador iguales a la 1514005.'
       END,
       updated_at = NOW()
 WHERE id IN (9265, 9266);

-- 3) Labios locales duplicados: cargas y presupuestos abiertos a las fichas de Bejerman; las locales, inactivas.
UPDATE technical_intervention_items
   SET repuesto_id = CASE repuesto_id WHEN 7893 THEN 9357 ELSE 8914 END
 WHERE repuesto_id IN (7893, 7895);
UPDATE quote_items SET repuesto_id = 9357, repuesto_codigo = '1514005'
 WHERE id IN (4315, 4810, 4886, 4902) AND repuesto_id = 7893;
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '7893'
                                         THEN e || jsonb_build_object('repuesto_id', 9357, 'codigo', '1514005') ELSE e END ORDER BY o), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, o)))
 WHERE q.id IN (16105, 16115, 16118) AND jsonb_typeof(q.technical_snapshot->'items') = 'array';
UPDATE technical_interventions SET revision = revision + 1
 WHERE ingreso_id IN (27497,28173,28353,28951,29125,29147,29150,29151,29152,29154,29194,29210,29238,29239,29240,29273,29286,29479,
                      29487,29499,29579,29728,29730,29732,29738,29769,29782,29795,29797,29814,29840,29949,29956,29961,
                      29064,29153,29189,29374,29441,29598,29602,29709,29736,29812,29970);
UPDATE catalogo_repuestos
   SET activo = FALSE,
       notas = CASE id
         WHEN 7893 THEN 'Duplicada: es el labio de 72 mm del JAY-5 / JAY-10, ficha 1514005. Dada de baja el 19/11/2026; sus 34 renglones de cargas y los 4 presupuestos abiertos pasaron a la 1514005. Sus 179 de stock local se resuelven en el inventario.'
         ELSE 'Duplicada: es el labio de 66 mm del JAY-5Q / JAY-5AW, ficha 1514004. Dada de baja el 19/11/2026; sus 11 renglones de cargas pasaron a la 1514004. Sus 31 de stock local se resuelven en el inventario.'
       END,
       updated_at = NOW()
 WHERE id IN (7893, 7895);

-- 4) Resto de las piezas internas de compresor: multiplicador 3 (y costo estimado los Konsung KSOC-5).
UPDATE catalogo_repuestos
   SET costo_moneda = 'USD', costo_usd = CASE id WHEN 9356 THEN 1.70 ELSE 1.21 END,
       costo_neto = CASE id WHEN 9356 THEN 2584.00 ELSE 1839.20 END, multiplicador = 3,
       notas = notas || ' Costo estimado el 19/11/2026: FOB USD ' || CASE id WHEN 9356 THEN '1,40' ELSE '1' END
               || ' (FCI 60309003) + 21,45 % (el de la importación Longfian 24G1476); actualizar con el costeo de esa FCI. Multiplicador 3 por ser pieza interna de compresor.',
       updated_at = NOW()
 WHERE id IN (9356, 9239);
UPDATE catalogo_repuestos
   SET estado = 'Konsung | KSOC-10', multiplicador = 3,
       notas = 'Sin costo: no figura en ninguna OC ni factura de Bejerman todavía. Multiplicador 3 por ser pieza interna de compresor (19/11/2026).',
       updated_at = NOW()
 WHERE id IN (9254, 9255);
UPDATE catalogo_repuestos
   SET multiplicador = 3,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END
               || 'Multiplicador 3 por ser pieza interna de compresor (jefe, 19/11/2026).',
       updated_at = NOW()
 WHERE id IN (9341, 156, 157, 158, 8915, 8916, 8701);

-- 5) Compresor del JAY-5Q / JAY-5AW: nombre y equipos (el costo no se toca).
UPDATE catalogo_repuestos
   SET nombre = 'Compresor LONGFIAN JAY-5Q / JAY-5AW',
       estado = E'Longfian | JAY-5Q\nLongfian | JAY-5AW\nPhilips Respironics | EVERFLO',
       notas = 'Longfian lo factura como «JAY-5Q COMPRESORES» (FC 24G1476, FOB USD 80); la lista «JAY5Q o JAY5AW» lo da como ZGK350P1-68. El costo cargado (USD 220) es precio de lista: el nacionalizado de 24G1476 es USD 97,16 (sin cambiar, decide el jefe).',
       updated_at = NOW()
 WHERE id = 567;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (3843, '1514002', 'renombre', 'Camisa para compresor LONGFIAN JAY-5 / JAY-10', 'Camisa para compresor LONGFIAN JAY-5',
   'La camisa del JAY-10 es más alta: va en la 1514019. Equipos antes JAY-5 / JAY-10, ahora JAY-5. Piezas internas de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1514019'), '1514019', 'alta_provisoria', NULL, 'Camisa para compresor LONGFIAN JAY-10',
   'Código local provisional hasta darla de alta en Bejerman (modelo 1514002). Piezas internas de compresor 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1514019'), '1514019', 'alta', NULL, 'Camisa para compresor LONGFIAN JAY-10',
   'Camisa del compresor ZGK500A-110 del JAY-10. Piezas internas de compresor 19/11/2026'),
  (3843, '1514002', 'costo', NULL, NULL, 'Costo USD 17 → 7,29 (nacionalizado 24G1476), multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (3844, '1514003', 'costo', NULL, NULL, 'Costo USD 17 → 7,29 (nacionalizado 24G1476), multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (8914, '1514004', 'costo', NULL, NULL, 'Costo USD 17 → 7,29 (nacionalizado 24G1476), multiplicador general → 3. Equipos JAY-5Q / JAY-5AW. Piezas internas de compresor 19/11/2026'),
  (9357, '1514005', 'costo', NULL, NULL, 'Costo USD 17 → 7,29 (nacionalizado 24G1476), multiplicador general → 3. Equipos JAY-5 / JAY-10. Piezas internas de compresor 19/11/2026'),
  (9265, 'LA001', 'costo', NULL, NULL, 'Sin costo → USD 7,29, multiplicador general → 3 (igual que 1514004). Piezas internas de compresor 19/11/2026'),
  (9266, 'LA002', 'costo', NULL, NULL, 'Sin costo → USD 7,29, multiplicador general → 3 (igual que 1514005). Piezas internas de compresor 19/11/2026'),
  (7893, '1518001', 'baja', 'LABIOS PARA COMPRESOR LONGFIAN JAY-5/JAY-10', NULL,
   'Duplicada de la 1514005. 34 renglones de cargas y los presupuestos 8969, 16105, 16115 y 16118 pasaron a la 1514005. Piezas internas de compresor 19/11/2026'),
  (7895, '1518002', 'baja', 'LABIOS PARA COMPRESOR LONGFIAN JAY-5Q', NULL,
   'Duplicada de la 1514004. 11 renglones de cargas pasaron a la 1514004. Piezas internas de compresor 19/11/2026'),
  (9356, '1514006', 'costo', NULL, NULL, 'Sin costo → USD 1,70 estimado (FOB 1,40 + 21,45 %), multiplicador 3. Piezas internas de compresor 19/11/2026'),
  (9239, '1514007', 'costo', NULL, NULL, 'Sin costo → USD 1,21 estimado (FOB 1 + 21,45 %), multiplicador 3. Piezas internas de compresor 19/11/2026'),
  (9254, '1514014', 'costo', NULL, NULL, 'Multiplicador general → 3, equipo Konsung | KSOC-10. Piezas internas de compresor 19/11/2026'),
  (9255, '1514015', 'costo', NULL, NULL, 'Multiplicador general → 3, equipo Konsung | KSOC-10. Piezas internas de compresor 19/11/2026'),
  (9341, '1514016', 'costo', NULL, NULL, 'Multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (156, '1514018', 'costo', NULL, NULL, 'Multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (157, 'PS-050', 'costo', NULL, NULL, 'Multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (158, 'PS-051', 'costo', NULL, NULL, 'Multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (8915, '1517003', 'costo', NULL, NULL, 'Multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (8916, '1517004', 'costo', NULL, NULL, 'Multiplicador general → 3. Piezas internas de compresor 19/11/2026'),
  (8701, '1421001', 'costo', NULL, NULL, 'Multiplicador general → 3 (labio de la bomba de vacío). Piezas internas de compresor 19/11/2026'),
  (567, '1514001', 'renombre', 'Compresor LONGFIAN JAY-5AW', 'Compresor LONGFIAN JAY-5Q / JAY-5AW',
   'Longfian lo factura como «JAY-5Q COMPRESORES». Equipos JAY-5Q / JAY-5AW sumados. Costo sin cambiar. Piezas internas de compresor 19/11/2026');

-- Postcheck.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id IN (7893, 7895))
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 9357 AND id IN
          (62,112,131,249,314,328,343,347,354,368,392,403,412,419,426,449,467,556,564,578,611,706,714,730,749,763,773,788,797,848,874,1087,1148,1183)) <> 34
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 8914 AND id IN
          (283,362,383,493,545,630,638,691,738,832,1192)) <> 11 THEN
    RAISE EXCEPTION 'Postcheck: los renglones de los labios locales no quedaron como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4315, 4810, 4886, 4902) AND repuesto_id = 9357 AND repuesto_codigo = '1514005') <> 4
     OR EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(COALESCE(q.technical_snapshot->'items','[]'::jsonb)) e
                 WHERE q.id IN (16105, 16115, 16118) AND e->>'repuesto_id' IN ('7893','7895')) THEN
    RAISE EXCEPTION 'Postcheck: los presupuestos abiertos no quedaron al día.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (3843,3844,8914,9357,9265,9266) AND costo_usd = 7.29 AND multiplicador = 3) <> 6
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = '1514019' AND activo AND costo_usd = 7.29 AND multiplicador = 3 AND bejerman_codigo IS NULL)
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9356,9239,9254,9255,9341,156,157,158,8915,8916,8701) AND multiplicador = 3) <> 11
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (7893, 7895) AND NOT activo) <> 2 THEN
    RAISE EXCEPTION 'Postcheck: las fichas no quedaron como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Piezas internas de compresor 19/11/2026%') <> 23 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron los 23 registros en repuestos_cambios.';
  END IF;
  IF (SELECT COUNT(*) FROM ops_bkp_20261119_piezas_internas) <> 20 + 45 + 4 + 3 THEN
    RAISE EXCEPTION 'Postcheck: el respaldo no tiene las 72 filas esperadas.';
  END IF;
END
$$;

\echo '=== Fichas ==='
SELECT c.id, c.codigo, c.nombre, c.activo, c.costo_usd, c.multiplicador AS mult,
       ROUND(c.costo_usd * 1520 * COALESCE(c.multiplicador, 1.5), 2) AS precio_ars,
       replace(COALESCE(c.estado,''), E'\n', ' // ') AS equipos
  FROM catalogo_repuestos c
 WHERE c.id IN (3843,3844,8914,9357,9265,9266,7893,7895,9356,9239,9254,9255,9341,156,157,158,8915,8916,8701,567) OR c.codigo = '1514019'
 ORDER BY c.codigo;
