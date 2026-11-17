-- Deshace restaurar_costos_repuestos_20261112_aplicar.sql.
-- Sólo vuelve a dejar sin costo las fichas que siguen con el valor que puso la corrección.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

CREATE TEMP TABLE _fix (
  repuesto_id   integer PRIMARY KEY,
  codigo        text NOT NULL,
  costo_usd     numeric(12,2) NOT NULL,
  multiplicador numeric(10,4)
) ON COMMIT DROP;

INSERT INTO _fix VALUES
  (9269, 'ME061',   16.89, NULL),
  (9272, 'ME087',   13.00, 1.5000),
  (9288, 'MP047',    3.00, NULL),
  (9294, 'SW001',    1.00, NULL),
  (9248, '1514008', 95.00, NULL),
  (9258, 'BA306',   22.00, NULL),
  (8912, '1519006', 65.00, NULL);

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Costos restaurados 12/11/2026%') THEN
    RAISE EXCEPTION 'La corrección del 12/11/2026 no está aplicada: no hay nada que revertir.';
  END IF;
END
$$;

\echo '=== Fichas que cambiaron después de la corrección (se dejan como están) ==='
SELECT c.id, c.codigo, c.costo_usd, c.costo_moneda, c.multiplicador
  FROM _fix f
  JOIN catalogo_repuestos c ON c.id = f.repuesto_id
  JOIN repuestos_cambios rc ON rc.repuesto_id = c.id AND rc.nota LIKE '%Costos restaurados 12/11/2026%'
 WHERE c.costo_usd IS DISTINCT FROM f.costo_usd
    OR c.costo_moneda <> 'USD'
    OR c.multiplicador IS DISTINCT FROM f.multiplicador;

WITH rev AS (
  UPDATE catalogo_repuestos c
     SET costo_usd = NULL,
         costo_neto = 0,
         costo_moneda = 'USD',
         multiplicador = NULL,
         updated_at = NOW()
    FROM _fix f
   WHERE c.id = f.repuesto_id
     AND c.costo_usd IS NOT DISTINCT FROM f.costo_usd
     AND c.costo_moneda = 'USD'
     AND c.multiplicador IS NOT DISTINCT FROM f.multiplicador
     AND EXISTS (SELECT 1 FROM repuestos_cambios rc
                  WHERE rc.repuesto_id = c.id AND rc.nota LIKE '%Costos restaurados 12/11/2026%')
  RETURNING c.id
)
DELETE FROM repuestos_cambios rc
 USING rev
 WHERE rc.repuesto_id = rev.id
   AND rc.nota LIKE '%Costos restaurados 12/11/2026%';

\echo '=== Estado después de revertir ==='
SELECT c.id, c.codigo, c.costo_usd, c.costo_neto, c.costo_moneda, c.multiplicador
  FROM _fix f JOIN catalogo_repuestos c ON c.id = f.repuesto_id
 ORDER BY c.codigo;
