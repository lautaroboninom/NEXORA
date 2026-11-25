-- Artículos repetidos en Bejerman (la misma pieza con el código viejo y el nuevo): una sola ficha activa por pieza. 19/11/2026.
-- Sigue a cierre_articulos_20261119_aplicar.sql. En Bejerman no se toca nada: el stock se pasa de un código al otro con el
-- conteo físico, como pidió el jefe («temas stock e inventario los resolvemos luego, cuando tengamos todos los artículos bien
-- creados»). Lista completa en outputs\maestro_codigos_20261119\Correcciones del maestro de códigos 19-11-2026.xlsx (hoja Inventario).
--   1) Sin stock y sin uso: el código viejo se da de baja en NEXORA (CM001, CM002, MO005, BA401, BA306, SP516, SP709).
--   2) Con stock en Bejerman: el código viejo queda habilitado hasta el conteo, sin equipos (el buscador sugiere el nuevo) y con
--      la nota del código que hay que usar (LA001, LA002, MO001–MO004, VN003, 1208054, y TR002 a confirmar).
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: duplicados_bejerman_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Duplicados de Bejerman 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_duplicados') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_duplicados.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Cierre de artículos 19/11/2026%') <> 5 THEN
    RAISE EXCEPTION 'Falta cierre_articulos_20261119_aplicar.sql.';
  END IF;
  -- Las que se dan de baja: sin stock, sin presupuestos, sin cargas y sin movimientos.
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES (9262,'CM001'),(9263,'CM002'),(9287,'MO005'),(3877,'BA401'),(9258,'BA306'),(87,'SP516'),(210,'SP709')) AS v(id, cod)
        ON v.id = c.id AND c.codigo = v.cod AND c.bejerman_codigo = v.cod AND c.activo AND COALESCE(c.stock_on_hand,0) = 0) <> 7
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id IN (9262,9263,9287,3877,9258,87,210))
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id IN (9262,9263,9287,3877,9258,87,210))
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id IN (9262,9263,9287,3877,9258,87,210))
     OR EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (9262,9263,9287,3877,9258,87,210) AND stock_real <> 0) THEN
    RAISE EXCEPTION 'Alguna de las fichas a dar de baja tiene stock o uso: revisarla.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES (9283,'MO001'),(9284,'MO002'),(9285,'MO003'),(9286,'MO004'),(9300,'VN003'),(8698,'1208054'),(9296,'TR002')) AS v(id, cod)
        ON v.id = c.id AND c.codigo = v.cod AND c.bejerman_codigo = v.cod) <> 7 THEN
    RAISE EXCEPTION 'Alguna ficha de código viejo con stock cambió.';
  END IF;
END
$$;

CREATE TABLE ops_bkp_20261119_duplicados (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_duplicados
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id IN (9262,9263,9287,3877,9258,87,210,9283,9284,9285,9286,9300,8698,9296);

UPDATE catalogo_repuestos c
   SET activo = FALSE, estado = NULL,
       notas = CASE WHEN COALESCE(BTRIM(c.notas),'') = '' THEN '' ELSE c.notas || ' ' END || v.nota,
       updated_at = NOW()
  FROM (VALUES
    (9262, 'Código viejo de Bejerman del compresor del JAY-5Q / JAY-5AW: se usa la 1514001. Sin stock ni uso; dada de baja en NEXORA el 19/11/2026.'),
    (9263, 'Código viejo de Bejerman del compresor del JAY-10 (nunca se compró con este código): se usa la 1514011. Dada de baja en NEXORA el 19/11/2026.'),
    (9287, 'Código viejo de Bejerman del canister del Everflo: se usa la 1504001. Sin stock ni uso; dada de baja en NEXORA el 19/11/2026.'),
    (3877, 'Código viejo de Bejerman de la fuente de AC del Inogen G4: se usa la 1213044 (BA-401). Sin stock ni uso; dada de baja en NEXORA el 19/11/2026.'),
    (9258, 'Código viejo de Bejerman de la fuente DC del Inogen G3/G4/G5: se usa la 1213043 (BA-306). Sin stock ni uso; dada de baja en NEXORA el 19/11/2026.'),
    (87,   'Código viejo de Bejerman del cuerpo del filtro del Inogen G3: se usa la 1208042 (SP-516). Sin stock ni uso; dada de baja en NEXORA el 19/11/2026.'),
    (210,  'Código viejo de Bejerman del kit de compresor del Inogen G4: se usa la 1510003 (SP-709). Sin stock ni uso; dada de baja en NEXORA el 19/11/2026.')
  ) AS v(id, nota)
 WHERE c.id = v.id;

UPDATE catalogo_repuestos c
   SET estado = NULL,
       notas = CASE WHEN COALESCE(BTRIM(c.notas),'') = '' THEN '' ELSE c.notas || ' ' END || v.nota,
       updated_at = NOW()
  FROM (VALUES
    (9283, 'Código viejo de Bejerman del canister del JAY-5: se usa la 1504004 (el par). Tiene stock en Bejerman (203 al 19/11/2026, compra de 2023): se pasa a la 1504004 con el conteo; ojo, este código cuenta canisters sueltos y la 1504004 pares.'),
    (9284, 'Código viejo de Bejerman del canister del JAY-5Q: se usa la 1504005 (el par). Tiene stock en Bejerman (99 al 19/11/2026): se pasa con el conteo; este código cuenta canisters sueltos y la 1504005 pares.'),
    (9285, 'Código viejo de Bejerman del canister del JAY-10: se usa la 1504006 (el par). Tiene stock en Bejerman (32 al 19/11/2026): se pasa con el conteo; este código cuenta canisters sueltos y la 1504006 pares.'),
    (9286, 'Código viejo de Bejerman del canister del JAY-10D: se usa la 1504007. Tiene stock en Bejerman (2 al 19/11/2026): se pasa con el conteo.'),
    (9300, 'Válvula neumática del JAY-10: en NEXORA la misma electroválvula sirve al JAY-5 y al JAY-10 y se usa la VN001. Tiene stock en Bejerman (10 al 19/11/2026): se unifica con el conteo, si los técnicos confirman que es la misma.'),
    (8698, 'Mismo filtro interno del KSOC-5 que la 1208056, que es el que se compra ahora. Tiene stock en Bejerman (4 al 19/11/2026): se pasa a la 1208056 con el conteo.'),
    (9296, 'Posible duplicado del CL001 (cooler Konsung de 12 V 120 x 120 x 25 mm, otro proveedor): a confirmar con los técnicos. Sin stock.')
  ) AS v(id, nota)
 WHERE c.id = v.id;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota)
SELECT c.id, c.codigo, CASE WHEN c.activo THEN 'equipos' ELSE 'baja' END, c.nombre, NULL,
       CASE WHEN c.activo THEN 'Código viejo de Bejerman con stock: sin equipos y con la nota del código a usar hasta el conteo. '
            ELSE 'Código viejo de Bejerman sin stock ni uso: dada de baja en NEXORA. ' END || 'Duplicados de Bejerman 19/11/2026'
  FROM catalogo_repuestos c WHERE c.id IN (9262,9263,9287,3877,9258,87,210,9283,9284,9285,9286,9300,8698,9296);

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9262,9263,9287,3877,9258,87,210) AND NOT activo) <> 7
     OR (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Duplicados de Bejerman 19/11/2026%') <> 14 THEN
    RAISE EXCEPTION 'Postcheck: los duplicados no quedaron como se esperaba.';
  END IF;
END
$$;

SELECT id, codigo, nombre, activo, stock_on_hand FROM catalogo_repuestos WHERE id IN (9262,9263,9287,3877,9258,87,210,9283,9284,9285,9286,9300,8698,9296) ORDER BY codigo;
