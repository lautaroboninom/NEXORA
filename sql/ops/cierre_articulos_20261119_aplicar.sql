-- Cierre del alta de artículos en Bejerman (19/11/2026): nombres de NEXORA iguales a Bejerman y consumos bloqueados al día.
-- Sigue a articulos_bejerman_20261119_aplicar.sql, al alta en lote (outputs/articulos_bejerman_20261119/alta_lote.py) y al
-- cambio de descripciones en Bejerman (outputs/articulos_bejerman_20261119/descripciones.py, SEPID y MG BIO).
--   1) Nombres: 1212027 (estaba en inglés en Bejerman), 1504008, 1208036 y 1413028 toman la descripción nueva de Bejerman;
--      1409040 toma la de Bejerman («MINI COMPRESOR 12 V CONTROLS COMPANY»). 1413028 es el filtro original del MoviVac A-550
--      (PS-058 del maestro de códigos); el jefe no sabía qué era «FILTRO ASPIRADOR SEPID».
--   2) Consumos bloqueados 20 (OS del presupuesto 16112, filtro Caire 1208064) y 22 (OS 29915, SC-105 → 1416022): el renglón
--      queda vinculado al artículo nuevo, como lo haría «Resolver». Siguen bloqueados hasta que haya stock en Bejerman.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: cierre_articulos_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Cierre de artículos 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_cierre') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_cierre.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Artículos en Bejerman 19/11/2026%') <> 253 THEN
    RAISE EXCEPTION 'Falta articulos_bejerman_20261119_aplicar.sql.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES
        (9235, '1212027', 'Sensor SPO2 DE SILICONA PARA ADULTO. POLYWATCH YH-600B PRO'),
        (994, '1504008', 'RECAMBIO CEOLITA AIRSEP (PAR)'),
        (8120, '1208036', 'FILTRO CONCENTRADOR EVERFLOW GENÉRICO'),
        (8864, '1413028', 'FILTRO ASPIRADOR SEPID'),
        (2182, '1409040', 'COMPRESOR 12V COMPLETO MOVI VAC')) AS v(id, cod, nombre)
        ON v.id = c.id AND c.codigo = v.cod AND c.bejerman_codigo = v.cod AND c.nombre = v.nombre AND c.activo) <> 5 THEN
    RAISE EXCEPTION 'Alguna de las cinco fichas cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9340 AND codigo = '1208064' AND bejerman_codigo = '1208064' AND bejerman_controla_stock AND NOT bejerman_controla_partida)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 4253 AND codigo = '1416022' AND bejerman_codigo = '1416022' AND bejerman_controla_stock AND NOT bejerman_controla_partida) THEN
    RAISE EXCEPTION 'Las fichas 9340 o 4253 no están vinculadas como se esperaba.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o WHERE o.id = 20 AND o.quote_id = 16112 AND o.estado = 'blocked'
                   AND jsonb_array_length(o.request_payload->'items') = 1 AND o.request_payload->'items'->0->>'repuesto_id' = '9340'
                   AND o.request_payload->'items'->0->>'vinculado' = 'false'
                   AND NOT EXISTS (SELECT 1 FROM jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d WHERE d.value->>'status' IN ('sending','uncertain','confirmed')))
     OR NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o WHERE o.id = 22 AND o.quote_id = 16094 AND o.estado = 'blocked'
                   AND jsonb_array_length(o.request_payload->'items') = 4 AND o.request_payload->'items'->3->>'repuesto_id' = '4253'
                   AND o.request_payload->'items'->3->>'codigo' = 'SC-105'
                   AND NOT EXISTS (SELECT 1 FROM jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d WHERE d.value->>'status' IN ('sending','uncertain','confirmed'))) THEN
    RAISE EXCEPTION 'Los consumos 20 o 22 cambiaron.';
  END IF;
END
$$;

CREATE TABLE ops_bkp_20261119_cierre (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_cierre
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id IN (9235, 994, 8120, 8864, 2182)
UNION ALL
SELECT 'repuestos_presupuesto_operaciones', id, to_jsonb(o) FROM repuestos_presupuesto_operaciones o WHERE id IN (20, 22);

-- 1) Nombres.
UPDATE catalogo_repuestos SET nombre = 'Sensor SpO2 silicona adulto POLYWATCH YH-600B PRO', bejerman_descripcion = 'Sensor SpO2 silicona adulto POLYWATCH YH-600B PRO', updated_at = NOW() WHERE id = 9235;
UPDATE catalogo_repuestos SET nombre = 'Recambio de zeolita AIRSEP NEWLIFE (par)', bejerman_descripcion = 'Recambio de zeolita AIRSEP NEWLIFE (par)', updated_at = NOW() WHERE id = 994;
UPDATE catalogo_repuestos SET nombre = 'Filtro de aire interno EVERFLO genérico', bejerman_descripcion = 'Filtro de aire interno EVERFLO genérico', updated_at = NOW() WHERE id = 8120;
UPDATE catalogo_repuestos
   SET nombre = 'Filtro aspirador MOVI VAC A-550 original (SEPID)', bejerman_descripcion = 'Filtro aspirador MOVI VAC A-550 original (SEPID)',
       estado = 'Movi-vac | A-550', nro_parte = CASE WHEN COALESCE(BTRIM(nro_parte),'') = '' THEN 'PS-058' ELSE nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END
               || 'Filtro original del aspirador MoviVac A-550: PS-058 «FILTRO ASPIRADOR SEPID» del maestro de códigos. La última compra fue el 13/06/2024 con el código viejo PS058 («Filtro Aspirador MoviVac Original»). Su proveedor en Bejerman es la cooperativa Picborg, la misma del genérico 1208001 «Filtro aspirador generico FA550», que es el que se compra y usa hoy. Si es el mismo filtro, se puede dar de baja. Nombre aclarado el 19/11/2026.',
       updated_at = NOW()
 WHERE id = 8864;
UPDATE catalogo_repuestos
   SET nombre = 'MINI COMPRESOR 12 V CONTROLS COMPANY', estado = 'Movi-vac | A-550',
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END
               || 'Compresor original del MoviVac A-550 (ME-046 del maestro de códigos, proveedor Motorcom). El compresor chino que lo reemplaza es la 1409059. Nombre igual a Bejerman desde el 19/11/2026; antes «COMPRESOR 12V COMPLETO MOVI VAC».',
       updated_at = NOW()
 WHERE id = 2182;

-- 2) Consumos bloqueados: el renglón queda vinculado al artículo nuevo.
INSERT INTO repuestos_conciliaciones (tipo, detalle, created_by)
SELECT 'asignacion_operacion', jsonb_build_object('operacion_id', o.id, 'antes', o.request_payload,
         'despues', jsonb_set(o.request_payload, '{items,0}', (o.request_payload->'items'->0) || '{"vinculado": true, "controla_stock": true, "controla_partida": false}'::jsonb),
         'nota', 'Cierre de artículos 19/11/2026'), NULL
  FROM repuestos_presupuesto_operaciones o WHERE o.id = 20;
UPDATE repuestos_presupuesto_operaciones o
   SET request_payload = jsonb_set(o.request_payload, '{items,0}', (o.request_payload->'items'->0) || '{"vinculado": true, "controla_stock": true, "controla_partida": false}'::jsonb),
       updated_at = NOW()
 WHERE o.id = 20;
INSERT INTO repuestos_conciliaciones (tipo, detalle, created_by)
SELECT 'asignacion_operacion', jsonb_build_object('operacion_id', o.id, 'antes', o.request_payload,
         'despues', jsonb_set(o.request_payload, '{items,3}', (o.request_payload->'items'->3) || '{"codigo": "1416022", "vinculado": true, "controla_stock": true, "controla_partida": false}'::jsonb),
         'nota', 'Cierre de artículos 19/11/2026'), NULL
  FROM repuestos_presupuesto_operaciones o WHERE o.id = 22;
UPDATE repuestos_presupuesto_operaciones o
   SET request_payload = jsonb_set(o.request_payload, '{items,3}', (o.request_payload->'items'->3) || '{"codigo": "1416022", "vinculado": true, "controla_stock": true, "controla_partida": false}'::jsonb),
       updated_at = NOW()
 WHERE o.id = 22;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (9235, '1212027', 'renombre', 'Sensor SPO2 DE SILICONA PARA ADULTO. POLYWATCH YH-600B PRO', 'Sensor SpO2 silicona adulto POLYWATCH YH-600B PRO', 'Mismo nombre en NEXORA y Bejerman (en Bejerman estaba en inglés). Cierre de artículos 19/11/2026'),
  (994, '1504008', 'renombre', 'RECAMBIO CEOLITA AIRSEP (PAR)', 'Recambio de zeolita AIRSEP NEWLIFE (par)', 'Mismo nombre en NEXORA y Bejerman. Cierre de artículos 19/11/2026'),
  (8120, '1208036', 'renombre', 'FILTRO CONCENTRADOR EVERFLOW GENÉRICO', 'Filtro de aire interno EVERFLO genérico', 'Mismo nombre en NEXORA y Bejerman. Cierre de artículos 19/11/2026'),
  (8864, '1413028', 'renombre', 'FILTRO ASPIRADOR SEPID', 'Filtro aspirador MOVI VAC A-550 original (SEPID)', 'Nombre aclarado en NEXORA y Bejerman: filtro original del MoviVac A-550 (PS-058). Cierre de artículos 19/11/2026'),
  (2182, '1409040', 'renombre', 'COMPRESOR 12V COMPLETO MOVI VAC', 'MINI COMPRESOR 12 V CONTROLS COMPANY', 'Mismo nombre que Bejerman; equipo MoviVac A-550. Cierre de artículos 19/11/2026');

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9235, 994, 8120, 8864) AND nombre = bejerman_descripcion) <> 4
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 2182 AND nombre = bejerman_descripcion)
     OR NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones WHERE id = 20 AND request_payload->'items'->0->>'vinculado' = 'true')
     OR NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones WHERE id = 22 AND request_payload->'items'->3->>'codigo' = '1416022'
                      AND request_payload->'items'->3->>'vinculado' = 'true')
     OR (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Cierre de artículos 19/11/2026%') <> 5 THEN
    RAISE EXCEPTION 'Postcheck: el cierre no quedó como se esperaba.';
  END IF;
END
$$;

SELECT id, codigo, nombre, bejerman_descripcion FROM catalogo_repuestos WHERE id IN (9235, 994, 8120, 8864, 2182) ORDER BY id;
