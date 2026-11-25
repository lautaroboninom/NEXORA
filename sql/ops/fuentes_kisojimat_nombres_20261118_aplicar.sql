-- Mismo formato de nombre para las tres fuentes KISOJIMAT de 12 V (producción MoviVac). 18/11/2026.
-- Pedido del jefe: que se distingan por el amperaje, como la de 4 A (1409061, ficha 9313, renombrada
-- ese mismo día con fuente_1409061_costo_nombre_20261118_aplicar.sql).
--   9314  1409062  FUENTE ALIMENTACION KISOJIMAT FSW-1230TT  ->  FUENTE 12V 3A KISOJIMAT FSW-1230TT
--   9311  1409058  FUENTE DE ALIMENTACION 12V 2A KISOJIMAT   ->  FUENTE 12V 2A KISOJIMAT
-- El modelo de la de 2 A no figura en Bejerman ni en la lista de materiales del MoviVac: no se agrega.
-- Sólo cambia el nombre en NEXORA: Bejerman conserva su descripción y la sincronización no pisa el nombre.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: fuentes_kisojimat_nombres_20261118_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

-- Mismo lock que la sincronización de repuestos: no se cruza con una pasada del sync.
SELECT pg_advisory_xact_lock(726498301);

CREATE TEMP TABLE _ren (
  id          integer PRIMARY KEY,
  codigo      text NOT NULL,
  nombre_prev text NOT NULL,
  nombre_new  text NOT NULL
) ON COMMIT DROP;
INSERT INTO _ren (id, codigo, nombre_prev, nombre_new) VALUES
  (9314, '1409062', 'FUENTE ALIMENTACION KISOJIMAT FSW-1230TT', 'FUENTE 12V 3A KISOJIMAT FSW-1230TT'),
  (9311, '1409058', 'FUENTE DE ALIMENTACION 12V 2A KISOJIMAT', 'FUENTE 12V 2A KISOJIMAT');

SELECT id FROM catalogo_repuestos WHERE id IN (SELECT id FROM _ren) ORDER BY id FOR UPDATE;

DO $$
DECLARE
  r record;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Fuentes KISOJIMAT 18/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  FOR r IN SELECT x.*, c.codigo AS cod_actual, c.bejerman_codigo, c.nombre AS nombre_actual, c.activo
             FROM _ren x LEFT JOIN catalogo_repuestos c ON c.id = x.id LOOP
    IF r.cod_actual IS NULL THEN
      RAISE EXCEPTION 'No existe la ficha %.', r.id;
    END IF;
    IF r.cod_actual <> r.codigo OR r.bejerman_codigo IS DISTINCT FROM r.codigo OR NOT r.activo THEN
      RAISE EXCEPTION 'La ficha % ya no es la % activa y vinculada (código %, Bejerman %, activa %).',
        r.id, r.codigo, r.cod_actual, r.bejerman_codigo, r.activo;
    END IF;
    IF r.nombre_actual <> r.nombre_prev THEN
      RAISE EXCEPTION 'El nombre de la ficha % cambió: %', r.id, r.nombre_actual;
    END IF;
    IF EXISTS (SELECT 1 FROM catalogo_repuestos
                WHERE id <> r.id AND LOWER(BTRIM(nombre)) = LOWER(r.nombre_new)) THEN
      RAISE EXCEPTION 'Otra ficha ya se llama %.', r.nombre_new;
    END IF;
  END LOOP;
END
$$;

WITH upd AS (
  UPDATE catalogo_repuestos c
     SET nombre = x.nombre_new, updated_at = NOW()
    FROM _ren x
   WHERE c.id = x.id AND c.nombre = x.nombre_prev
  RETURNING c.id
)
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota)
SELECT x.id, x.codigo, 'renombre', x.nombre_prev, x.nombre_new,
       'Mismo formato de nombre que la de 4 A (FUENTE 12V + amperes + KISOJIMAT), para distinguirlas; Bejerman conserva su descripción. Fuentes KISOJIMAT 18/11/2026'
  FROM upd JOIN _ren x ON x.id = upd.id;

DO $$
BEGIN
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN _ren x ON x.id = c.id AND c.nombre = x.nombre_new) <> 2 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron las 2 fichas con el nombre nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Fuentes KISOJIMAT 18/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron los 2 registros en repuestos_cambios.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9313 AND nombre = 'FUENTE 12V 4A KISOJIMAT FSW-1240TT') THEN
    RAISE EXCEPTION 'Postcheck: la de 4 A (9313) no tiene el nombre esperado.';
  END IF;
END
$$;

\echo '=== Las tres fuentes KISOJIMAT ==='
SELECT id, codigo, nombre, bejerman_descripcion
  FROM catalogo_repuestos WHERE id IN (9311, 9313, 9314) ORDER BY nombre;
