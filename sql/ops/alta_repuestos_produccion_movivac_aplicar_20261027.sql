-- Alta de producción MoviVac 27/10/2026 (v2: con el sync de repuestos Bejerman activo desde el 27/10 10:36)
-- Origen: Stock_equip_MoviVac.xlsm, hoja Stock 2.0 (110 artículos, rubro 14 de Bejerman).
-- 1) Desvincula dos fichas que la recodificación del 24/07 cruzó con códigos de producción y que el
--    primer sync dejó vinculadas a artículos MoviVac:
--      id 7   PLACA PRINCIPAL BPAP 25A & 25T        1416018 -> SC-101 (sin artículo en Bejerman)
--      id 124 LLAVE ENCENDIDO LONGFIAN JA5-5/JAY-5Q 1416025 -> SC-108, inactiva (duplicado de SW001)
-- 2) Crea las 10 fichas que faltan, vinculadas a Bejerman igual que lo hace el sync
--    (8 sin ficha + 1416018 y 1416025 liberados en el paso 1).
-- 3) Reactiva las fichas de producción inactivas.
-- No toca stock: lo publica el sync de Bejerman (VAL + SAR).
-- Reversión: alta_repuestos_produccion_movivac_revertir_20261027.sql
\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';
BEGIN;
-- Mismo lock que el sync de repuestos: no corre en paralelo con una lectura o emisión.
SELECT pg_advisory_xact_lock(726498301);

CREATE TEMP TABLE _prod (codigo TEXT PRIMARY KEY) ON COMMIT DROP;
INSERT INTO _prod (codigo) VALUES
  ('1401002'),
  ('1401003'),
  ('1402004'),
  ('1402009'),
  ('1403009'),
  ('1403010'),
  ('1403011'),
  ('1403012'),
  ('1403013'),
  ('1403014'),
  ('1404002'),
  ('1405002'),
  ('1405004'),
  ('1406001'),
  ('1406002'),
  ('1406004'),
  ('1406006'),
  ('1406007'),
  ('1407013'),
  ('1407014'),
  ('1407015'),
  ('1407017'),
  ('1407018'),
  ('1407019'),
  ('1407020'),
  ('1407021'),
  ('1407022'),
  ('1407023'),
  ('1407024'),
  ('1408001'),
  ('1409003'),
  ('1409004'),
  ('1409020'),
  ('1409021'),
  ('1409026'),
  ('1409028'),
  ('1409030'),
  ('1409035'),
  ('1409038'),
  ('1409040'),
  ('1409041'),
  ('1409042'),
  ('1409043'),
  ('1409044'),
  ('1409045'),
  ('1409046'),
  ('1409047'),
  ('1409050'),
  ('1409058'),
  ('1409059'),
  ('1409060'),
  ('1409061'),
  ('1409062'),
  ('1411005'),
  ('1411011'),
  ('1411012'),
  ('1411014'),
  ('1411015'),
  ('1411022'),
  ('1411027'),
  ('1411028'),
  ('1411029'),
  ('1411030'),
  ('1411031'),
  ('1411032'),
  ('1411034'),
  ('1413001'),
  ('1413014'),
  ('1413024'),
  ('1413026'),
  ('1413027'),
  ('1413028'),
  ('1413029'),
  ('1413033'),
  ('1415001'),
  ('1415003'),
  ('1415005'),
  ('1415007'),
  ('1415016'),
  ('1415019'),
  ('1415021'),
  ('1415022'),
  ('1415025'),
  ('1415026'),
  ('1415027'),
  ('1415028'),
  ('1416017'),
  ('1416018'),
  ('1416025'),
  ('1416026'),
  ('1416027'),
  ('1416028'),
  ('1416031'),
  ('1417003'),
  ('1417004'),
  ('1417006'),
  ('1417008'),
  ('1417009'),
  ('1417010'),
  ('1417013'),
  ('1417014'),
  ('1417017'),
  ('1417018'),
  ('1417020'),
  ('1417021'),
  ('1417022'),
  ('1417023'),
  ('1417026'),
  ('1417031'),
  ('1417032');

CREATE TEMP TABLE _alta (
  codigo TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  subrubro TEXT NOT NULL,
  controla_stock BOOLEAN NOT NULL,
  controla_partida BOOLEAN NOT NULL
) ON COMMIT DROP;
INSERT INTO _alta (codigo, nombre, subrubro, controla_stock, controla_partida) VALUES
  ('1409058', 'FUENTE DE ALIMENTACION 12V 2A KISOJIMAT', '1409', TRUE, FALSE),
  ('1409059', 'Compresor MOVIVAC - Mod. WA70DCB12V (chino)', '1409', TRUE, FALSE),
  ('1409061', 'FUENTE ALIMENTACION KISOJIMAT FSW-1240TT', '1409', TRUE, FALSE),
  ('1409062', 'FUENTE ALIMENTACION KISOJIMAT FSW-1230TT', '1409', TRUE, FALSE),
  ('1413033', 'TIRA GOMA ESPONJA 8 X 25 MM', '1413', TRUE, FALSE),
  ('1417023', 'TORNILLO PARKER CAB.FIJADORA N2 X 5/16', '1417', FALSE, FALSE),
  ('1417031', 'REMACHE POP 3,5 X 6 MM', '1417', TRUE, FALSE),
  ('1417032', 'PRISIONERO SIN CABEZA 4 X 12 MM', '1417', TRUE, FALSE),
  ('1416018', 'PLACA ELECTRONICA ARMADA MOVI VAC', '1416', TRUE, FALSE),
  ('1416025', 'CABLEADO LLAVE DE ENCENDIDO', '1416', TRUE, FALSE);

DO $$
DECLARE
  n INTEGER;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7 AND codigo = '1416018'
                    AND nombre = 'PLACA PRINCIPAL BPAP 25A & 25T' AND bejerman_codigo = '1416018') THEN
    RAISE EXCEPTION 'Preflight: la ficha id 7 ya no es la placa BPAP vinculada a 1416018.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 124 AND codigo = '1416025'
                    AND nombre = 'LLAVE ENCENDIDO LONGFIAN JA5-5/JAY-5Q' AND bejerman_codigo = '1416025') THEN
    RAISE EXCEPTION 'Preflight: la ficha id 124 ya no es la llave Longfian vinculada a 1416025.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo = 'SW001' AND bejerman_codigo = 'SW001' AND activo) THEN
    RAISE EXCEPTION 'Preflight: no está la ficha SW001 vinculada y activa que reemplaza a la llave vieja.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) IN ('SC-101', 'SC-108')
                 OR UPPER(BTRIM(COALESCE(bejerman_codigo, ''))) IN ('SC-101', 'SC-108')) THEN
    RAISE EXCEPTION 'Preflight: SC-101 o SC-108 ya están en uso.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos
              WHERE UPPER(BTRIM(codigo)) IN ('1409058', '1409059', '1409061', '1409062', '1413033', '1417023', '1417031', '1417032')
                 OR UPPER(BTRIM(COALESCE(bejerman_codigo, ''))) IN ('1409058', '1409059', '1409061', '1409062', '1413033', '1417023', '1417031', '1417032')) THEN
    RAISE EXCEPTION 'Preflight: alguno de los 8 códigos faltantes ya tiene ficha.';
  END IF;
  SELECT COUNT(*) INTO n FROM catalogo_repuestos c JOIN _prod p ON c.codigo = p.codigo;
  IF n <> 102 THEN
    RAISE EXCEPTION 'Preflight: se esperaban 102 fichas de producción existentes y hay %.', n;
  END IF;
  IF EXISTS (
    SELECT 1 FROM repuestos_presupuesto_operaciones o,
           jsonb_array_elements(COALESCE(o.request_payload->'items', '[]'::jsonb)) it
     WHERE it->>'repuesto_id' IN ('7', '124')
  ) THEN
    RAISE EXCEPTION 'Preflight: hay operaciones de presupuesto contra Bejerman con las fichas 7 o 124.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Alta de producción MoviVac 27/10/2026%') THEN
    RAISE EXCEPTION 'Preflight: este alta ya se aplicó.';
  END IF;
END
$$;

-- 1) Desvincular las dos fichas cruzadas (conservan id, presupuestos y movimientos).
UPDATE catalogo_repuestos
   SET codigo = 'SC-101', bejerman_codigo = NULL, bejerman_descripcion = NULL,
       bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, subrubro_codigo = NULL,
       updated_at = NOW()
 WHERE id = 7;
UPDATE catalogo_repuestos
   SET codigo = 'SC-108', bejerman_codigo = NULL, bejerman_descripcion = NULL,
       bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, subrubro_codigo = NULL,
       activo = FALSE, updated_at = NOW()
 WHERE id = 124;
DELETE FROM repuestos_stock_bejerman WHERE repuesto_id IN (7, 124);
UPDATE quote_items SET repuesto_codigo = 'SC-101' WHERE repuesto_id = 7 AND repuesto_codigo = '1416018';
UPDATE quote_items SET repuesto_codigo = 'SC-108' WHERE repuesto_id = 124 AND repuesto_codigo = '1416025';
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota) VALUES
  (7, 'SC-101', 'recodificacion',
   'Vuelve a su código anterior SC-101 y se desvincula de Bejerman: 1416018 es la placa MoviVac; la placa BPAP 25A & 25T no tiene artículo en Bejerman. Alta de producción MoviVac 27/10/2026'),
  (124, 'SC-108', 'recodificacion',
   'Vuelve a su código anterior SC-108 y se desvincula de Bejerman: 1416025 es el cableado MoviVac. Alta de producción MoviVac 27/10/2026'),
  (124, 'SC-108', 'baja',
   'Duplicado de SW001 (llave de encendido Longfian vinculada a Bejerman); se conserva como historial. Alta de producción MoviVac 27/10/2026');

-- 2) Alta de las fichas que faltan, vinculadas como lo hace el sync.
WITH altas AS (
  INSERT INTO catalogo_repuestos
    (codigo, nombre, bejerman_codigo, bejerman_descripcion, bejerman_controla_stock,
     bejerman_controla_partida, subrubro_codigo)
  SELECT a.codigo, a.nombre, a.codigo, a.nombre, a.controla_stock, a.controla_partida, a.subrubro
    FROM _alta a
  RETURNING id, codigo, nombre
)
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_new, nota)
SELECT id, codigo, 'alta', nombre, 'Repuesto de producción dado de alta. Alta de producción MoviVac 27/10/2026' FROM altas;

-- 3) Reactivación de las fichas de producción inactivas.
WITH reactivados AS (
  UPDATE catalogo_repuestos c
     SET activo = TRUE, updated_at = NOW()
    FROM _prod p
   WHERE c.codigo = p.codigo AND NOT c.activo
  RETURNING c.id, c.codigo
)
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota)
SELECT id, codigo, 'reactivacion', 'Repuesto de producción reactivado. Alta de producción MoviVac 27/10/2026' FROM reactivados;

-- Control antes de confirmar.
SELECT COUNT(*) AS fichas, COUNT(*) FILTER (WHERE c.activo) AS activas,
       COUNT(c.bejerman_codigo) AS vinculadas,
       COUNT(*) FILTER (WHERE c.bejerman_codigo IS DISTINCT FROM c.codigo) AS sin_vinculo_o_distinto
  FROM _prod p JOIN catalogo_repuestos c ON c.codigo = p.codigo;
SELECT accion, COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Alta de producción MoviVac 27/10/2026%' GROUP BY accion ORDER BY accion;
SELECT id, codigo, nombre, activo, bejerman_codigo, stock_on_hand
  FROM catalogo_repuestos
 WHERE id IN (7, 124) OR codigo IN ('SW001', '1416018', '1416025', '1403014') ORDER BY codigo;

DO $$
DECLARE
  n INTEGER;
BEGIN
  SELECT COUNT(*) INTO n FROM catalogo_repuestos c JOIN _prod p ON c.codigo = p.codigo WHERE c.activo;
  IF n <> 110 THEN
    RAISE EXCEPTION 'Postcheck: se esperaban 110 repuestos de producción activos y hay %.', n;
  END IF;
  SELECT COUNT(*) INTO n FROM catalogo_repuestos c JOIN _prod p ON c.codigo = p.codigo
   WHERE c.bejerman_codigo = c.codigo;
  IF n <> 109 THEN
    RAISE EXCEPTION 'Postcheck: se esperaban 109 vinculados a Bejerman (todos salvo 1403014) y hay %.', n;
  END IF;
END
$$;

COMMIT;
