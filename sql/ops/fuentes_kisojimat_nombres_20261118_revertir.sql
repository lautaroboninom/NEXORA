-- Revierte fuentes_kisojimat_nombres_20261118_aplicar.sql: 1409062 (9314) y 1409058 (9311) vuelven a
-- su nombre anterior y se borran los 2 registros de repuestos_cambios. No toca la de 4 A (9313), que
-- tiene su propia reversión (fuente_1409061_costo_nombre_20261118_revertir.sql).
-- Sólo revierte si las fichas siguen con el nombre que les puso el script.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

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
BEGIN
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Fuentes KISOJIMAT 18/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'No están los 2 registros del 18/11: no hay nada que revertir o ya se revirtió.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN _ren x ON x.id = c.id AND c.codigo = x.codigo
                                                    AND c.nombre = x.nombre_new) <> 2 THEN
    RAISE EXCEPTION 'Alguna ficha cambió de nombre después del 18/11: revisar a mano antes de revertir.';
  END IF;
END
$$;

UPDATE catalogo_repuestos c
   SET nombre = x.nombre_prev, updated_at = NOW()
  FROM _ren x
 WHERE c.id = x.id AND c.nombre = x.nombre_new;

DELETE FROM repuestos_cambios WHERE nota LIKE '%Fuentes KISOJIMAT 18/11/2026%';

SELECT id, codigo, nombre FROM catalogo_repuestos WHERE id IN (9311, 9313, 9314) ORDER BY codigo;
