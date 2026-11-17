-- Restaura el costo de los repuestos que quedaron sin costo cuando se creó su ficha nueva
-- (vinculada a Bejerman) y el costo siguió en la ficha anterior.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Para deshacerlo: restaurar_costos_repuestos_20261112_revertir.sql
-- Probado el 12/11/2026 sobre el backup de producción de esa madrugada: aplica 7 fichas, no se
-- puede aplicar dos veces y la reversión deja el catálogo exactamente como estaba.
SET client_encoding = 'UTF8';
\pset pager off

CREATE TEMP TABLE _fix (
  repuesto_id   integer PRIMARY KEY,
  codigo        text NOT NULL,
  costo_usd     numeric(12,2) NOT NULL,
  multiplicador numeric(10,4),
  fuente_id     integer,          -- ficha anterior que todavía existe (se controla que conserve el costo)
  nota          text NOT NULL
) ON COMMIT DROP;

INSERT INTO _fix (repuesto_id, codigo, costo_usd, multiplicador, fuente_id, nota) VALUES
  (9269, 'ME061',   16.89, NULL,   8405, 'Costo restaurado: USD 16,89, de la ficha anterior ME-061 (id 8405). Costos restaurados 12/11/2026'),
  (9272, 'ME087',   13.00, 1.5000, 8380, 'Costo restaurado: USD 13,00 y multiplicador 1,50, de la ficha anterior ME-087 (id 8380). Costos restaurados 12/11/2026'),
  (9288, 'MP047',    3.00, NULL,   2193, 'Costo restaurado: USD 3,00, de la ficha anterior MP-047 (id 2193). Costos restaurados 12/11/2026'),
  (9294, 'SW001',    1.00, NULL,    124, 'Costo restaurado: USD 1,00, de la ficha SC-108 (id 124), dada de baja el 27/10 como duplicado de SW001. Costos restaurados 12/11/2026'),
  (9248, '1514008', 95.00, NULL,   9156, 'Costo restaurado: USD 95,00, de la ficha 1510007 (id 9156), el mismo compresor sin vínculo con Bejerman. Costos restaurados 12/11/2026'),
  (9258, 'BA306',   22.00, NULL,   NULL, 'Costo restaurado: USD 22,00, del presupuesto aprobado del 20/01/2026 (ficha anterior id 117, ya no existe). Costos restaurados 12/11/2026'),
  (8912, '1519006', 65.00, NULL,   NULL, 'Costo restaurado: USD 65,00, del presupuesto aprobado del 26/01/2026 (ficha anterior id 7843, ya no existe). Costos restaurados 12/11/2026');

-- Controles previos: si algo no coincide, se aborta todo.
DO $$
DECLARE
  r record;
  dolar numeric;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Costos restaurados 12/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;

  SELECT dolar_ars INTO dolar FROM repuestos_config ORDER BY id LIMIT 1;
  IF COALESCE(dolar, 0) <= 0 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config no es válido (%).', dolar;
  END IF;

  FOR r IN SELECT f.*, c.codigo AS cod_actual, c.activo FROM _fix f LEFT JOIN catalogo_repuestos c ON c.id = f.repuesto_id LOOP
    IF r.cod_actual IS NULL THEN
      RAISE EXCEPTION 'No existe la ficha % (%).', r.repuesto_id, r.codigo;
    END IF;
    IF r.cod_actual <> r.codigo THEN
      RAISE EXCEPTION 'La ficha % tiene el código % y se esperaba %.', r.repuesto_id, r.cod_actual, r.codigo;
    END IF;
    IF NOT r.activo THEN
      RAISE EXCEPTION 'La ficha % (%) está inactiva.', r.repuesto_id, r.codigo;
    END IF;
  END LOOP;

  -- Las fichas anteriores tienen que seguir con el mismo costo que se va a copiar.
  FOR r IN SELECT f.*, c.costo_usd AS usd_fuente, c.costo_moneda AS moneda_fuente
             FROM _fix f JOIN catalogo_repuestos c ON c.id = f.fuente_id
            WHERE f.fuente_id IS NOT NULL LOOP
    IF r.usd_fuente IS DISTINCT FROM r.costo_usd OR r.moneda_fuente <> 'USD' THEN
      RAISE EXCEPTION 'La ficha anterior % ahora tiene % %, distinto de USD %.', r.fuente_id, r.moneda_fuente, r.usd_fuente, r.costo_usd;
    END IF;
  END LOOP;
END
$$;

-- Fichas que ya tienen costo (alguien lo cargó a mano): no se tocan.
\echo '=== Fichas que ya tienen costo y se dejan como están ==='
SELECT c.id, c.codigo, c.costo_usd, c.costo_neto, c.costo_moneda, c.multiplicador
  FROM _fix f JOIN catalogo_repuestos c ON c.id = f.repuesto_id
 WHERE COALESCE(c.costo_usd, 0) <> 0 OR COALESCE(c.costo_neto, 0) <> 0 OR c.precio_venta IS NOT NULL;

-- Se escribe como lo hace la pantalla de Repuestos: costo en USD y costo neto al dólar vigente.
WITH cfg AS (
  SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1
), upd AS (
  UPDATE catalogo_repuestos c
     SET costo_usd = f.costo_usd,
         costo_moneda = 'USD',
         costo_neto = round(f.costo_usd * cfg.dolar_ars, 2),
         multiplicador = COALESCE(f.multiplicador, c.multiplicador),
         updated_at = NOW()
    FROM _fix f, cfg
   WHERE c.id = f.repuesto_id
     AND COALESCE(c.costo_usd, 0) = 0
     AND COALESCE(c.costo_neto, 0) = 0
     AND c.precio_venta IS NULL
  RETURNING c.id, c.codigo
)
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nota)
SELECT u.id, u.codigo, 'costo', f.nota
  FROM upd u JOIN _fix f ON f.repuesto_id = u.id;

\echo '=== Resultado (costo y precio sugerido con la configuración vigente) ==='
SELECT c.id, c.codigo, left(c.nombre, 45) AS nombre, c.costo_moneda, c.costo_usd, c.costo_neto,
       COALESCE(c.multiplicador, cfg.multiplicador_general) AS multiplicador_aplicado,
       round(c.costo_neto * COALESCE(c.multiplicador, cfg.multiplicador_general), 2) AS precio_sugerido
  FROM _fix f
  JOIN catalogo_repuestos c ON c.id = f.repuesto_id
  CROSS JOIN (SELECT multiplicador_general FROM repuestos_config ORDER BY id LIMIT 1) cfg
 ORDER BY c.codigo;

\echo '=== Registro en repuestos_cambios ==='
SELECT accion, count(*) FROM repuestos_cambios WHERE nota LIKE '%Costos restaurados 12/11/2026%' GROUP BY accion;
