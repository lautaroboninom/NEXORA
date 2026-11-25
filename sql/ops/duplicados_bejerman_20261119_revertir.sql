-- Reversión de duplicados_bejerman_20261119_aplicar.sql: las 14 fichas vuelven a como estaban.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261119_duplicados') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_duplicados: no hay nada que revertir.';
  END IF;
END
$$;

UPDATE catalogo_repuestos c
   SET activo = r.activo, estado = r.estado, notas = r.notas, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).* FROM ops_bkp_20261119_duplicados b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;
DELETE FROM repuestos_cambios WHERE nota LIKE '%Duplicados de Bejerman 19/11/2026%';
DROP TABLE ops_bkp_20261119_duplicados;
