-- Presupuestos viejos vinculados a una ficha que hoy es otra pieza: pasan a la ficha de la pieza que se presupuestó. 19/11/2026.
-- Pedido del jefe el 19/11/2026: «para esos presupuestos hay que cambiar el artículo que tienen para que aparezca el mismo nombre
-- que aparecía antes (misma pieza; no importa si el nombre cambió un poco)».
--
-- Origen: la sincronización del 27/10 unió por código fichas de NEXORA con artículos distintos de Bejerman. Con
-- camisas_compresor_20261119_aplicar.sql cada ficha quedó con su artículo verdadero, y estos renglones viejos quedaron
-- apuntando a la ficha que hoy es otra pieza:
--   * 6 renglones «COMPRESOR MOVIVAC - WA70DCB12V(CHINO)» (OS 29682, 29685, 29687, 29694, 29695) en la 9239, que hoy es la
--     1514007 «Camisa para compresor KONSUNG KSOC-5» → pasan a la 9312, 1409059 «Compresor MOVIVAC - Mod. WA70DCB12V (chino)».
--   * 1 renglón «COMPRESOR COMPLETO LONGFIAN JAY-10» (OS 29198) en la 8914, que hoy es la 1514004 «Labio sello de compresor de
--     66 MM» → pasa a la 9251, 1514011 «Compresor LONGFIAN JAY-10».
-- Se cambian el artículo (repuesto_id) y el código del renglón; la descripción, la cantidad, el precio y el costo guardados no se
-- tocan (el PDF imprime la descripción guardada). Los 5 egresos de stock local de esos presupuestos acompañan al renglón.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: presupuestos_viejos_reasignar_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Presupuestos viejos reasignados 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_reasignar') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_reasignar.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9312 AND codigo = '1409059' AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9251 AND codigo = '1514011' AND activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9239 AND codigo = '1514007' AND nombre = 'Camisa para compresor KONSUNG KSOC-5')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8914 AND codigo = '1514004' AND nombre = 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW') THEN
    RAISE EXCEPTION 'Alguna de las fichas 9312, 9251, 9239 u 8914 cambió.';
  END IF;
  -- Exactamente los renglones relevados, todos de presupuestos cerrados y con la descripción del compresor.
  IF (SELECT COUNT(*) FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
       WHERE qi.id IN (4470, 4462, 4468, 4489, 4492, 4522) AND qi.repuesto_id = 9239 AND qi.repuesto_codigo = '1514007'
         AND qi.descripcion = 'COMPRESOR MOVIVAC - WA70DCB12V(CHINO)' AND q.estado::text IN ('aprobado','anulado','rechazado')) <> 6
     OR NOT EXISTS (SELECT 1 FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id
                     WHERE qi.id = 4039 AND qi.quote_id = 8724 AND qi.repuesto_id = 8914 AND qi.repuesto_codigo = '1514004'
                       AND qi.descripcion = 'COMPRESOR COMPLETO LONGFIAN JAY-10' AND q.estado::text = 'aprobado')
     OR (SELECT COUNT(*) FROM quote_items WHERE repuesto_id = 9239) <> 6
     OR (SELECT COUNT(*) FROM quote_items WHERE repuesto_id = 8914 AND descripcion = 'COMPRESOR COMPLETO LONGFIAN JAY-10') <> 1 THEN
    RAISE EXCEPTION 'Los renglones de presupuesto relevados cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(COALESCE(q.technical_snapshot->'items','[]'::jsonb)) e
              WHERE q.id IN (9076, 9081, 9083, 11578, 11580, 11584, 8724) AND e->>'repuesto_id' IN ('9239','8914')) THEN
    RAISE EXCEPTION 'Algún presupuesto tiene foto técnica con estas fichas: revisarlo antes.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (506, 518, 522, 524) AND repuesto_id = 9239 AND ref_tipo = 'quote'
        AND ref_id IN (11584, 11578, 9076, 9083)) <> 4
     OR NOT EXISTS (SELECT 1 FROM repuestos_movimientos WHERE id = 314 AND repuesto_id = 8914 AND ref_tipo = 'quote' AND ref_id = 8724)
     OR (SELECT COUNT(*) FROM repuestos_movimientos WHERE repuesto_id IN (9239, 8914)) <> 5 THEN
    RAISE EXCEPTION 'Los movimientos de stock de esos presupuestos cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones WHERE quote_id IN (9076, 9081, 9083, 11578, 11580, 11584, 8724)) THEN
    RAISE EXCEPTION 'Hay operaciones de stock de Bejerman para esos presupuestos: revisarlas antes.';
  END IF;
END
$$;

CREATE TABLE ops_bkp_20261119_reasignar (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_reasignar
SELECT 'quote_items', id, to_jsonb(qi) FROM quote_items qi WHERE id IN (4470, 4462, 4468, 4489, 4492, 4522, 4039)
UNION ALL
SELECT 'repuestos_movimientos', id, to_jsonb(m) FROM repuestos_movimientos m WHERE id IN (506, 518, 522, 524, 314);

UPDATE quote_items SET repuesto_id = 9312, repuesto_codigo = '1409059'
 WHERE id IN (4470, 4462, 4468, 4489, 4492, 4522) AND repuesto_id = 9239;
UPDATE quote_items SET repuesto_id = 9251, repuesto_codigo = '1514011'
 WHERE id = 4039 AND repuesto_id = 8914;
UPDATE repuestos_movimientos SET repuesto_id = 9312 WHERE id IN (506, 518, 522, 524) AND repuesto_id = 9239;
UPDATE repuestos_movimientos SET repuesto_id = 9251 WHERE id = 314 AND repuesto_id = 8914;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (9312, '1409059', 'reasignacion', 'Camisa para compresor KONSUNG KSOC-5', 'Compresor MOVIVAC - Mod. WA70DCB12V (chino)',
   'Renglones 4470, 4462, 4468, 4489, 4492 y 4522 (presupuestos 9076, 9081, 9083, 11578, 11580 y 11584, «COMPRESOR MOVIVAC - WA70DCB12V(CHINO)») y egresos 506, 518, 522 y 524: de la ficha 9239 (1514007, hoy camisa KSOC-5) a esta. Descripción y precio guardados sin cambios. Presupuestos viejos reasignados 19/11/2026'),
  (9251, '1514011', 'reasignacion', 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW', 'Compresor LONGFIAN JAY-10',
   'Renglón 4039 (presupuesto 8724, OS 29198, «COMPRESOR COMPLETO LONGFIAN JAY-10») y egreso 314: de la ficha 8914 (1514004, hoy labio de 66 mm) a esta. Descripción y precio guardados sin cambios. Presupuestos viejos reasignados 19/11/2026');

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4470, 4462, 4468, 4489, 4492, 4522) AND repuesto_id = 9312 AND repuesto_codigo = '1409059') <> 6
     OR NOT EXISTS (SELECT 1 FROM quote_items WHERE id = 4039 AND repuesto_id = 9251 AND repuesto_codigo = '1514011')
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 9239)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id IN (9239, 8914))
     OR (SELECT COUNT(*) FROM ops_bkp_20261119_reasignar) <> 12
     OR (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Presupuestos viejos reasignados 19/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'Postcheck: los renglones o movimientos no quedaron como se esperaba.';
  END IF;
END
$$;

\echo '=== Renglones reasignados ==='
SELECT qi.id, qi.quote_id, q.estado::text AS estado, q.ingreso_id AS os, qi.repuesto_codigo AS cod, c.nombre AS ficha_hoy, qi.descripcion AS descripcion_guardada, qi.precio_u
  FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id JOIN catalogo_repuestos c ON c.id = qi.repuesto_id
 WHERE qi.id IN (4470, 4462, 4468, 4489, 4492, 4522, 4039) ORDER BY qi.id;
