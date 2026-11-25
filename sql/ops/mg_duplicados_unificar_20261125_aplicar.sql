-- Unificación de fichas con el MG duplicado (25/11/2026).
--
-- Origen: el índice uq_devices_numint_norm tenía una expresión rota (distinguía mayúsculas y
-- rellenaba la cadena literal «\2»), y entre 2017 y 2026 quedaron fichas repetidas del mismo MG.
-- Cada caso se cruzó con la MADRE 2026, Bejerman y el historial de OS:
--   * 12 pares son el mismo equipo: las OS de la ficha nueva pasan a la vieja, la nueva se borra
--     y la ficha que queda toma la serie (y en dos casos el modelo) que da la MADRE.
--   * 4 fichas son otro equipo con un MG que no es suyo: se les saca el número interno.
--   * La OS 28607 duplica a la 28767 (MG 5120, mismo regreso del 23/10/25, sin remito y con un
--     presupuesto vacío): se borra.
--   * El MG 7274 queda afuera hasta que se aclare (una OS dice «baja por perdido» y otra lo da
--     alquilado a SC PILAR el mismo día). Por eso el índice único nuevo todavía no se crea.
--
-- Ensayo (termina en ROLLBACK): psql -U sepid -d servicio_tecnico < este_archivo
-- Aplicar:                       psql -U sepid -d servicio_tecnico -v confirmar=1 < este_archivo
-- Reversión: mg_duplicados_unificar_20261125_revertir.sql, generada antes con los datos previos.

\set ON_ERROR_STOP on
\if :{?confirmar}
\else
  \set confirmar 0
\endif

BEGIN;
SET LOCAL statement_timeout = '60s';

-- 0. Guardas: todo tiene que estar como se vio el 25/11/2026; si algo cambió, no se toca nada.
DO $$
DECLARE
  -- ficha: [MG esperado (normalizado), OS esperadas]
  esperado CONSTANT jsonb := '{
    "18732": ["MG 0242", [18732]],        "16055": ["MG 0242", [16055]],
    "28625": ["MG 1678", [28575]],        "17681": ["MG 1678", [17681, 17825, 18249, 21161]],
    "28753": ["MG 1716", [28758, 29233]], "15958": ["MG 1716", [15958, 19541, 24798]],
    "29057": ["MG 2245", [29348]],        "15781": ["MG 2245", [15781, 19052, 19544, 27720]],
    "28622": ["MG 2910", [28571]],        "15598": ["MG 2910", [15598, 15833, 15900, 17041, 17284, 20950, 25716, 29830]],
    "28620": ["MG 3089", [28569]],        "17038": ["MG 3089", [17038, 20394, 25483]],
    "28635": ["MG 3474", [28585]],        "15532": ["MG 3474", [15532, 15580, 16144, 16606, 23830, 24736, 24846, 25199, 25437]],
    "28654": ["MG 5120", [28607]],        "28116": ["MG 5120", [28116, 28767]],
    "28639": ["MG 6060", [28589]],        "27811": ["MG 6060", [27811]],
    "28638": ["MG 6269", [28588]],        "25383": ["MG 6269", [25383]],
    "28626": ["MG 6432", [28576]],        "25844": ["MG 6432", [25844, 28081]],
    "28636": ["MG 7103", [28586]],        "26390": ["MG 7103", [26390, 27425]],
    "22696": ["MG 0032", [22696, 22722]], "25576": ["MG 4777", [25576]],
    "26555": ["MG 6535", [26555]],        "28617": ["MG 6646", [28566]]
  }';
  ficha text;
  dato jsonb;
  mg_actual text;
  os_actuales int[];
  os_esperadas int[];
BEGIN
  FOR ficha, dato IN SELECT key, value FROM jsonb_each(esperado) LOOP
    SELECT public.normalize_numero_interno(numero_interno) INTO mg_actual FROM devices WHERE id = ficha::int;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'La ficha % ya no existe: no se aplica nada.', ficha;
    END IF;
    IF mg_actual IS DISTINCT FROM dato->>0 THEN
      RAISE EXCEPTION 'La ficha % tiene el MG % y se esperaba %: no se aplica nada.', ficha, mg_actual, dato->>0;
    END IF;
    SELECT array_agg(id ORDER BY id) INTO os_actuales FROM ingresos WHERE device_id = ficha::int;
    SELECT array_agg(x::int ORDER BY x::int) INTO os_esperadas FROM jsonb_array_elements_text(dato->1) AS x;
    IF os_actuales IS DISTINCT FROM os_esperadas THEN
      RAISE EXCEPTION 'La ficha % tiene las OS % y se esperaban %: no se aplica nada.', ficha, os_actuales, os_esperadas;
    END IF;
  END LOOP;
  IF (SELECT count(*) FROM quotes WHERE ingreso_id = 28607 AND NOT (estado = 'no_aplica' AND subtotal = 0)) > 0
     OR EXISTS (SELECT 1 FROM ingreso_events WHERE ticket_id = 28607)
     OR EXISTS (SELECT 1 FROM quote_items qi JOIN quotes q ON q.id = qi.quote_id WHERE q.ingreso_id = 28607) THEN
    RAISE EXCEPTION 'La OS 28607 ya no es el duplicado vacío que se vio: no se aplica nada.';
  END IF;
END $$;

-- 1. Serie y modelo de la MADRE en las fichas que quedan, donde no choca con la duplicada.
--    Va antes de mover las OS: con la serie «MG ####» el trigger de ingresos trataría la ficha
--    como propia y le cambiaría el cliente.
UPDATE devices SET numero_serie = 'B 396450109' WHERE id = 16055;   -- MG 0242, Puritan Bennett 420
UPDATE devices SET numero_serie = 'G3GL70097'   WHERE id = 15598;   -- MG 2910, Meditech G3G
UPDATE devices SET numero_serie = 'MZJ5S121995' WHERE id = 28116;   -- MG 5120, Longfian JAY-5Q
UPDATE devices SET numero_serie = 'MZJ10S72892' WHERE id = 26390;   -- MG 7103, Longfian JAY-10
UPDATE devices a                                                     -- MG 6060, BMC Auto CPAP G2
   SET numero_serie = 'E2320101179', marca_id = b.marca_id, model_id = b.model_id, tipo_equipo = b.tipo_equipo
  FROM devices b WHERE a.id = 27811 AND b.id = 28639;
UPDATE devices a                                                     -- MG 6269, BMC CPAP G2
   SET marca_id = b.marca_id, model_id = b.model_id, tipo_equipo = b.tipo_equipo
  FROM devices b WHERE a.id = 25383 AND b.id = 28638;

-- 2. Las OS y los procesos de Bejerman pasan a la ficha vieja.
UPDATE ingresos SET device_id = 16055 WHERE device_id = 18732;      -- MG 0242
UPDATE ingresos SET device_id = 17681 WHERE device_id = 28625;      -- MG 1678
UPDATE ingresos SET device_id = 15958 WHERE device_id = 28753;      -- MG 1716
UPDATE ingresos SET device_id = 15781 WHERE device_id = 29057;      -- MG 2245
UPDATE bejerman_sync_jobs SET device_id = 15781 WHERE device_id = 29057;
UPDATE ingresos SET device_id = 15598 WHERE device_id = 28622;      -- MG 2910
UPDATE ingresos SET device_id = 17038 WHERE device_id = 28620;      -- MG 3089
UPDATE ingresos SET device_id = 15532 WHERE device_id = 28635;      -- MG 3474
UPDATE ingresos SET device_id = 27811 WHERE device_id = 28639;      -- MG 6060
UPDATE ingresos SET device_id = 25383 WHERE device_id = 28638;      -- MG 6269
UPDATE ingresos SET device_id = 25844 WHERE device_id = 28626;      -- MG 6432
UPDATE ingresos SET device_id = 26390 WHERE device_id = 28636;      -- MG 7103

-- 3. MG 5120: la OS 28607 duplica a la 28767 (se borran con ella su presupuesto vacío y sus accesorios).
DELETE FROM ingresos WHERE id = 28607;

-- 4. Las fichas duplicadas, que ya no tienen nada colgado.
DELETE FROM devices WHERE id IN (18732, 28625, 28753, 29057, 28622, 28620, 28635, 28654, 28639, 28638, 28626, 28636);

-- 5. Series AirSep con la N adelante, ahora que la ficha que las tenía ya no existe.
UPDATE devices SET numero_serie = 'N5140966' WHERE id = 17681;      -- MG 1678
UPDATE devices SET numero_serie = 'N5140931' WHERE id = 15958;      -- MG 1716
UPDATE devices SET numero_serie = 'N5158062' WHERE id = 15781;      -- MG 2245

-- 6. Otro equipo con un MG que no es suyo (salió de su número de serie o de un error de tipeo).
UPDATE devices SET numero_interno = NULL WHERE id IN (22696, 25576, 26555, 28617);

-- 7. Verificación.
\echo '=== Fichas que quedan'
SELECT d.id, d.numero_interno, d.numero_serie, coalesce(d.tipo_equipo, mo.tipo_equipo) AS tipo,
       coalesce(ma.nombre, '-') || ' / ' || coalesce(mo.nombre, '-') AS modelo, c.razon_social AS cliente,
       (SELECT string_agg(i.id::text || ':' || i.estado::text, ' ' ORDER BY i.id) FROM ingresos i WHERE i.device_id = d.id) AS os
  FROM devices d
  LEFT JOIN models mo ON mo.id = d.model_id
  LEFT JOIN marcas ma ON ma.id = coalesce(d.marca_id, mo.marca_id)
  LEFT JOIN customers c ON c.id = d.customer_id
 WHERE d.id IN (16055, 17681, 15958, 15781, 15598, 17038, 15532, 28116, 27811, 25383, 25844, 26390)
 ORDER BY d.numero_interno;
\echo '=== Fichas a las que se les sacó el MG'
SELECT id, numero_interno, numero_serie, tipo_equipo FROM devices WHERE id IN (22696, 25576, 26555, 28617) ORDER BY id;
\echo '=== Números internos que siguen repetidos (clave de service/mg_codes.py)'
SELECT REGEXP_REPLACE(UPPER(BTRIM(numero_interno)), '^(MG|NM|NV|CE)\s*0*(\d{1,6})$', '\1 \2') AS clave,
       string_agg(id::text || '=' || quote_literal(numero_interno), ', ' ORDER BY id) AS fichas
  FROM devices
 WHERE BTRIM(COALESCE(numero_interno, '')) ~* '^(MG|NM|NV|CE)\s*0*(\d{1,6})$'
 GROUP BY 1 HAVING count(*) > 1 ORDER BY 1;

\if :confirmar
COMMIT;
\echo 'APLICADO'
\else
ROLLBACK;
\echo 'ENSAYO: no quedó nada aplicado (ROLLBACK)'
\endif
