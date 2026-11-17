-- Borra las OS 29899 y 29900 de ETICA S.A. (19/10/2026) y devuelve esos dos números a la
-- secuencia, para que el próximo ingreso vuelva a ser la 29899.
--
-- Qué pasó: el 15/10/2026 11:08 recepción ingresó el Auto CPAP YAMIND DM26A y su calentador
-- humidificador DM26 (serie compartida Y662125180022) y se emitió el RIS R 00004-00005492:
-- OS 29880 (CPAP, device 29370) y 29881 (calentador, device 29371). El 19/10 se repararon, se
-- liberaron y a las 14:47 se entregaron por RSS.
-- El 19/10/2026 13:37 el mismo usuario (1152) volvió a cargar los mismos dos equipos, con fecha
-- de ingreso 15/10 y el remito manual RIS R 00001-00026500 en modo "registrar": salieron las OS
-- 29899 y 29900, sobre los MISMOS device_id. NEXORA anotó el choque (ingreso_open_conflicts 14 y
-- 15, pendientes) pero no frenó la carga porque la OS anterior no era "de hoy".
--
-- 29899 y 29900 no se duplican entre sí: son el CPAP y su calentador, que comparten serie y son
-- dos equipos distintos (identidad = N/S + tipo). Lo que está repetido es el par entero.
--
-- Bejerman (SBDASEP, verificado 19/10): la partida Y662125180022 tiene 1 en STR por artículo
-- (1105013 y 1111009), movida por el RIS 00004-00005492. El RIS 00001-00026500 NO existe en
-- Bejerman y no hay movimientos NEXORA-OS-29899/29900. No hay nada que anular allá.
--
-- Lo que arrastra el DELETE por FK ON DELETE CASCADE:
--   * bejerman_ingreso_remitos  -> 2 filas (844, 845) del registro del RIS R 00001-00026500
--   * ingreso_accesorios        -> 3 filas (1019, 1020, 1021) de la OS 29899
--   * ingreso_open_conflicts    -> 2 filas (14, 15)
-- Los equipos NO se tocan: son los de las OS 29880/29881, que quedan.
--
-- Reutilización de números: como las OS 29899/29900 van a volver a existir con otro equipo, su
-- rastro en audit.change_log (alta, accesorios y el propio borrado) se borra; si no, la hoja de
-- servicio de la nueva 29899 mostraría el historial de ésta. audit_log no se puede tocar
-- (append-only): queda un GET a /api/ingresos/29899/ del 19/10 14:00. Queda una sola nota
-- 'correccion_operativa' por OS con ingreso_id NULL (no aparece en ninguna OS ni en el Histórico
-- de eliminados) que explica el borrado. El volcado completo de lo borrado queda en la salida
-- de la sección ANTES.
--
-- La tabla ingresos se bloquea en modo EXCLUSIVE durante la transacción: un ingreso que se
-- emita en ese momento espera y, al confirmar, toma la 29899. Sin el bloqueo podría tomar la
-- 29901 y chocar después contra la secuencia rebobinada.
--
-- Correr con:  psql -v ON_ERROR_STOP=1 -1 -f borrar_ingresos_duplicados_etica_20261019.sql
-- (o "-1 -f -" leyendo de stdin). El -1 envuelve todo en una transacción: si una guarda falla,
-- no se borra nada. Sin -1 el SET LOCAL y el LOCK no tienen efecto: no correrlo así.

SET LOCAL lock_timeout = '5s';
LOCK TABLE ingresos IN EXCLUSIVE MODE;

\echo '=== ANTES: las cuatro OS de la serie ==='
SELECT t.id AS os, t.estado::text, t.device_id, d.tipo_equipo, t.fecha_creacion, t.fecha_ingreso,
       t.remito_ingreso, r.document_mode
  FROM ingresos t
  JOIN devices d ON d.id = t.device_id
  LEFT JOIN bejerman_ingreso_remitos r ON r.ingreso_id = t.id
 WHERE t.id IN (29880, 29881, 29899, 29900)
 ORDER BY t.id;

\echo '=== ANTES: eventos de las originales desde el 19/10 ==='
SELECT e.ticket_id, e.de_estado::text, e.a_estado::text, e.usuario_id, u.nombre, e.ts, e.comentario
  FROM ingreso_events e
  LEFT JOIN users u ON u.id = e.usuario_id
 WHERE e.ticket_id IN (29880, 29881) AND e.ts >= '2026-10-19'
 ORDER BY e.ts;

\echo '=== ANTES: accesorios de las cuatro OS ==='
SELECT ia.ingreso_id, ia.id, ca.nombre, ia.referencia
  FROM ingreso_accesorios ia
  LEFT JOIN catalogo_accesorios ca ON ca.id = ia.accesorio_id
 WHERE ia.ingreso_id IN (29880, 29881, 29899, 29900)
 ORDER BY ia.ingreso_id, ia.id;

\echo '=== ANTES: respaldo de lo que se borra (filas completas) ==='
SELECT 'ingresos' AS tabla, to_jsonb(t) AS fila FROM ingresos t WHERE t.id IN (29899, 29900)
UNION ALL
SELECT 'bejerman_ingreso_remitos', to_jsonb(r) FROM bejerman_ingreso_remitos r WHERE r.ingreso_id IN (29899, 29900)
UNION ALL
SELECT 'ingreso_accesorios', to_jsonb(a) FROM ingreso_accesorios a WHERE a.ingreso_id IN (29899, 29900)
UNION ALL
SELECT 'ingreso_open_conflicts', to_jsonb(c) FROM ingreso_open_conflicts c WHERE c.ingreso_id IN (29899, 29900)
UNION ALL
SELECT 'audit_log', to_jsonb(l) FROM audit_log l
 WHERE l.path LIKE '/api/ingresos/29899/%' OR l.path LIKE '/api/ingresos/29900/%'
    OR l.path LIKE '/api/quotes/29899/%'   OR l.path LIKE '/api/quotes/29900/%';

\echo '=== ANTES: audit.change_log de las dos OS (se borra) ==='
SELECT id, ts, user_id, user_role, table_name, record_id, column_name, old_value, new_value, ingreso_id
  FROM audit.change_log WHERE ingreso_id IN (29899, 29900) ORDER BY id;

-- Guardas: si la base se movió desde el análisis, esto aborta la transacción entera.
DO $guardas$
DECLARE
  n int;
  esperado jsonb := '{"bejerman_ingreso_remitos": 2, "ingreso_accesorios": 3, "ingreso_open_conflicts": 2}'::jsonb;
  encontrado jsonb := '{}'::jsonb;
  fk record;
  cnt bigint;
  ultimo bigint;
BEGIN
  -- 1. Las dos duplicadas siguen siendo las que creemos: sin tocar, con el registro manual.
  SELECT count(*) INTO n
    FROM ingresos t
    JOIN bejerman_ingreso_remitos r ON r.ingreso_id = t.id
   WHERE (t.id, t.device_id) IN ((29899, 29370), (29900, 29371))
     AND t.estado::text = 'ingresado'
     AND t.remito_ingreso = 'RIS R 00001-00026500'
     AND r.document_mode = 'register'
     AND r.remito_number = 'RIS R 00001-00026500';
  IF n <> 2 THEN
    RAISE EXCEPTION 'Abortado: coinciden % de 2 OS duplicadas. Alguna cambió de estado, de equipo o de remito desde el análisis.', n;
  END IF;

  -- 2. Las originales siguen vivas, sobre los mismos equipos y con el RIS electrónico.
  SELECT count(*) INTO n
    FROM ingresos t
   WHERE (t.id, t.device_id) IN ((29880, 29370), (29881, 29371))
     AND t.remito_ingreso = 'RIS R 00004-00005492';
  IF n <> 2 THEN
    RAISE EXCEPTION 'Abortado: no están las OS 29880/29881 con el RIS R 00004-00005492 (hay %).', n;
  END IF;

  -- 3. Nadie trabajó sobre las duplicadas: de todas las FK a ingresos, sólo cuelga lo esperado.
  FOR fk IN
    SELECT con.conrelid::regclass AS tbl, a.attname AS col
      FROM pg_constraint con
      JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = con.conkey[1]
     WHERE con.contype = 'f' AND con.confrelid = 'ingresos'::regclass
  LOOP
    EXECUTE format('SELECT count(*) FROM %s WHERE %I IN (29899, 29900)', fk.tbl, fk.col) INTO cnt;
    IF cnt > 0 THEN
      encontrado := encontrado || jsonb_build_object(fk.tbl::text, COALESCE((encontrado ->> fk.tbl::text)::bigint, 0) + cnt);
    END IF;
  END LOOP;
  IF encontrado <> esperado THEN
    RAISE EXCEPTION 'Abortado: las OS duplicadas tienen registros asociados distintos de lo esperado: %', encontrado;
  END IF;

  -- 4. Siguen siendo las últimas: nadie emitió un ingreso después.
  SELECT last_value INTO ultimo FROM ingresos_id_seq;
  SELECT max(id) INTO n FROM ingresos;
  IF n <> 29900 OR ultimo <> 29900 THEN
    RAISE EXCEPTION 'Abortado: ya hay ingresos posteriores (max id %, secuencia %). No se puede devolver la numeración.', n, ultimo;
  END IF;
END
$guardas$;

DELETE FROM ingresos WHERE id IN (29899, 29900);

-- Rastro de la OS borrada: alta, accesorios y el log del propio DELETE (el trigger de auditoría
-- recién escribió las filas del borrado con ingreso_id 29899/29900).
-- audit_log (pedidos HTTP) NO se toca: es append-only por trigger (audit_log_no_update). Tiene un
-- solo GET /api/ingresos/29899/ del 19/10 14:00, que sólo se ve con include_audit.
DELETE FROM audit.change_log WHERE ingreso_id IN (29899, 29900);

-- La nota del motivo, desenganchada de la OS (ingreso_id NULL) para que la nueva 29899/29900 no
-- la herede.
INSERT INTO audit.change_log (user_role, table_name, record_id, column_name, old_value, new_value, ingreso_id)
VALUES
  ('claude', 'ingresos', 29899, 'correccion_operativa', NULL,
   'El 19/10/2026 se borró una primera OS 29899 por carga duplicada: era el Auto CPAP YAMIND DM26A '
   || 'de ETICA S.A., serie Y662125180022 (device 29370), ya ingresado el 15/10/2026 como OS 29880 con '
   || 'el RIS R 00004-00005492. La segunda carga registró el remito manual RIS R 00001-00026500, que no '
   || 'existe en Bejerman. Su historial de auditoría se borró y el número volvió a la secuencia.', NULL),
  ('claude', 'ingresos', 29900, 'correccion_operativa', NULL,
   'El 19/10/2026 se borró una primera OS 29900 por carga duplicada: era el calentador humidificador '
   || 'YAMIND DM26 de ETICA S.A., serie Y662125180022 (device 29371), ya ingresado el 15/10/2026 como OS '
   || '29881 con el RIS R 00004-00005492. La segunda carga registró el remito manual RIS R 00001-00026500, '
   || 'que no existe en Bejerman. Su historial de auditoría se borró y el número volvió a la secuencia.', NULL);

-- El próximo nextval devuelve 29899.
SELECT setval('public.ingresos_id_seq', 29898, true) AS secuencia_rebobinada_a;

\echo '=== DESPUÉS: tienen que quedar sólo 29880 y 29881 ==='
SELECT t.id AS os, t.estado::text, t.device_id, d.tipo_equipo, t.remito_ingreso
  FROM ingresos t
  JOIN devices d ON d.id = t.device_id
 WHERE t.device_id IN (29370, 29371)
 ORDER BY t.id;

\echo '=== DESPUÉS: secuencia (last_value 29898, is_called t) y máximo id (29898) ==='
SELECT last_value, is_called FROM ingresos_id_seq;
SELECT max(id) AS max_id FROM ingresos;

\echo '=== DESPUÉS: restos con ingreso_id 29899/29900 (todo en 0) ==='
SELECT
  (SELECT count(*) FROM audit.change_log         WHERE ingreso_id IN (29899, 29900)) AS change_log,
  (SELECT count(*) FROM bejerman_ingreso_remitos WHERE ingreso_id IN (29899, 29900)) AS remitos,
  (SELECT count(*) FROM ingreso_accesorios       WHERE ingreso_id IN (29899, 29900)) AS accesorios,
  (SELECT count(*) FROM ingreso_open_conflicts
    WHERE ingreso_id IN (29899, 29900) OR conflicting_ingreso_id IN (29899, 29900)) AS conflictos;
