-- Revisión de la cola "Pendientes general" (204 OS) contra Bejerman (SEPID, MG BIO y NOVAMED), el sistema
-- anterior, la MADRE 2026 y los HISTÓRICOS DE BAJAS. Pedido del usuario 20/10/2026: "este mismo chequeo
-- habría que hacer con todos los equipos que están en Pendientes general; si encontrás algo que indique que
-- ya se fueron, que está alquilado o que está dado de baja, indicalo".
--
-- Se aplica sólo lo que tiene un comprobante o un registro concreto:
-- 1) OS 28273 (S224D611008, DIAGNOSTIC MEDIC): FC A 00002-00007995 del 22/08/2025 "Por la reparación de Orden de
--    Servicio N° 28273" y remito de salida impreso en el sistema anterior el 20/08/2025 -> entregado; el
--    presupuesto queda aprobado, como en el sistema anterior.
-- 2) OS 29600 (MG 7360, respirador 3670, ALCLA): ALCLA lo devolvió con el RDA R 00001-00026261 y el mismo día
--    salió de nuevo con el RTA R 00001-00026361 del 07/08/2026; el balance de alquileres lo da en ALCLA ->
--    alquilado, presupuesto no_aplica.
-- 3) OS 28727 (CPAP M003693482): el HISTÓRICO DE BAJAS lo da de baja el 25/11/2025, IRREPARABLE (para repuesto),
--    como MG 1620 -> baja, presupuesto no_aplica, y el equipo pasa de MG 0160 (que es un regulador vendido en
--    2011) a MG 1620.
-- 4) OS 29490 a 29495 (seis Longfian de INTHERMED): la MADRE 2026 los da de baja el 30/06/2026 como PERDIDOS en
--    INTHERMED; cinco ya tienen su OS en baja (29457 a 29461) y la sexta, MG 6873, está en otra ficha con la
--    serie mal tipeada (29113, OS 29456 en baja por extravío). El RDA R 00004-00004789 sólo cerró el alquiler y
--    la SAL 00000273 sacó el stock -> baja, presupuesto no_aplica.
-- 5) Ventas que registra el HISTÓRICO DE BAJAS y NEXORA no tenía: MG 4715 (LANCET, 12/08/2021), MG 4785 (ARIEL,
--    28/05/2024), MG 4497 (ARIEL, 27/06/2024), MG 6789 (ARIEL, 15/05/2024) y MZJ5S121816 = MG 4797 (ARIEL,
--    19/06/2024; NEXORA no tenía el MG). Como DeviceMgVentaView, sin tocar sus OS actuales: son reparaciones
--    posteriores que mandó el cliente. La OS 26053 del MG 4797, en vendido_pendiente_entrega desde 2024, pasa a
--    vendido_entregado.
-- 6) OS 28951: la fecha de ingreso decía 08/01/2025 y el equipo volvió el 08/01/2026 (RDN 00001-00025890; la OS
--    se creó el 09/01/2026).
--
-- Los eventos van con la hora de la corrida; la fecha real queda en fecha_entrega, en la venta y en el
-- comentario. No dispara movimientos en Bejerman: el stock de las OS 29600 y 28727 se corrige aparte con
-- scripts/ops/regularizar_pendientes_general_bejerman_20261021.py.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_pendientes_general_20261021_aplicar.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).
-- Para deshacer: regularizar_pendientes_general_20261021_revertir.sql

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE baja (ingreso_id integer PRIMARY KEY, device_id integer NOT NULL, serie text NOT NULL, comentario text NOT NULL) ON COMMIT DROP;
INSERT INTO baja VALUES
  (28727, 28732, 'M003693482',
   'Baja regularizada el 21/10/2026: el HISTÓRICO DE BAJAS de MG BIO da de baja este CPAP (MG 1620, serie M003693482) '
   || 'el 25/11/2025 como IRREPARABLE, para repuesto. En NEXORA figuraba con el MG 0160, que es otro equipo.'),
  (29490, 29114, 'MZJ5S416924', 'Baja regularizada el 21/10/2026: la MADRE 2026 da de baja el MG 6935 el 30/06/2026 como PERDIDO en INTHERMED (la OS 29457 ya estaba en baja). El RDA R 00004-00004789 sólo cerró el alquiler.'),
  (29491, 29116, 'MZJ5S416933', 'Baja regularizada el 21/10/2026: la MADRE 2026 da de baja el MG 6932 el 30/06/2026 como PERDIDO en INTHERMED (la OS 29459 ya estaba en baja). El RDA R 00004-00004789 sólo cerró el alquiler.'),
  (29492, 29141, 'MZJ5S416960', 'Baja regularizada el 21/10/2026: la MADRE 2026 da de baja este equipo (MG 6873) el 30/06/2026 como PERDIDO en INTHERMED. En NEXORA el MG 6873 está en otra ficha con la serie mal tipeada (MZJ5S416950, OS 29456 en baja por extravío).'),
  (29493, 29117, 'MZJ5S416967', 'Baja regularizada el 21/10/2026: la MADRE 2026 da de baja el MG 6931 el 30/06/2026 como PERDIDO en INTHERMED (la OS 29460 ya estaba en baja). El RDA R 00004-00004789 sólo cerró el alquiler.'),
  (29494, 29118, 'MZJ5S416976', 'Baja regularizada el 21/10/2026: la MADRE 2026 da de baja el MG 6930 el 30/06/2026 como PERDIDO en INTHERMED (la OS 29461 ya estaba en baja). El RDA R 00004-00004789 sólo cerró el alquiler.'),
  (29495, 29115, 'MZJ5S416984', 'Baja regularizada el 21/10/2026: la MADRE 2026 da de baja el MG 6933 el 30/06/2026 como PERDIDO en INTHERMED (la OS 29458 ya estaba en baja). El RDA R 00004-00004789 sólo cerró el alquiler.');

CREATE TEMP TABLE venta (device_id integer PRIMARY KEY, serie text NOT NULL, mg_actual text, mg text NOT NULL,
                         fecha date NOT NULL, comprador integer NOT NULL, comprador_txt text NOT NULL) ON COMMIT DROP;
INSERT INTO venta VALUES
  (22987, 'MZJ5S121932', 'MG 4715', 'MG 4715', DATE '2021-08-12', 118, 'LANCET'),
  (28957, 'MZJ5S121795', 'MG 4785', 'MG 4785', DATE '2024-05-28', 18, 'ARIEL'),
  (21289, 'MZJ5S121844', 'MG 4497', 'MG 4497', DATE '2024-06-27', 18, 'ARIEL'),
  (23936, 'MZJ5S416978', 'MG 6789', 'MG 6789', DATE '2024-05-15', 18, 'ARIEL'),
  (29340, 'MZJ5S121816', NULL, 'MG 4797', DATE '2024-06-19', 18, 'ARIEL');

-- ============================================================================
-- Guardas: si algo cambió desde el relevamiento, no se aplica nada.
-- ============================================================================
DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 28273 AND d.numero_serie = 'S224D611008' AND t.estado = 'reparado' AND t.presupuesto_estado = 'presupuestado'
     AND COALESCE(t.remito_salida,'') = '' AND COALESCE(t.factura_numero,'') = '' AND t.fecha_entrega IS NULL
     AND (SELECT COUNT(*) FROM quotes q WHERE q.ingreso_id = 28273) = 1
     AND EXISTS (SELECT 1 FROM quotes q WHERE q.id = 4163 AND q.ingreso_id = 28273 AND q.estado = 'presupuestado');
  IF v <> 1 THEN RAISE EXCEPTION 'OS 28273 cambió'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos t JOIN devices d ON d.id = t.device_id
   WHERE t.id = 29600 AND d.id = 28142 AND d.numero_serie = '3670' AND d.numero_interno = 'MG 7360' AND t.estado = 'ingresado'
     AND COALESCE(t.alquiler_remito,'') = '' AND NOT EXISTS (SELECT 1 FROM quotes q WHERE q.ingreso_id = 29600);
  IF v <> 1 THEN RAISE EXCEPTION 'OS 29600 cambió'; END IF;

  SELECT COUNT(*) INTO v FROM baja b JOIN ingresos t ON t.id = b.ingreso_id AND t.device_id = b.device_id
    JOIN devices d ON d.id = t.device_id
   WHERE t.estado = 'ingresado' AND d.numero_serie = b.serie AND NOT EXISTS (SELECT 1 FROM quotes q WHERE q.ingreso_id = t.id);
  IF v <> 7 THEN RAISE EXCEPTION 'Bajas: se esperaban 7 OS en condiciones y hay %', v; END IF;
  SELECT COUNT(*) INTO v FROM devices WHERE id = 28732 AND numero_interno = 'MG 0160';
  IF v <> 1 THEN RAISE EXCEPTION 'El equipo 28732 cambió'; END IF;
  SELECT COUNT(*) INTO v FROM devices WHERE normalize_numero_interno(numero_interno) IN ('MG 1620', 'MG 4797');
  IF v <> 0 THEN RAISE EXCEPTION 'Ya hay un equipo con MG 1620 o MG 4797'; END IF;

  SELECT COUNT(*) INTO v FROM venta x JOIN devices d ON d.id = x.device_id
   WHERE UPPER(REPLACE(d.numero_serie,' ','')) = x.serie AND COALESCE(d.mg_estado,'activo') = 'activo'
     AND COALESCE(d.numero_interno,'') = COALESCE(x.mg_actual,'');
  IF v <> 5 THEN RAISE EXCEPTION 'Ventas: se esperaban 5 equipos en condiciones y hay %', v; END IF;
  SELECT COUNT(*) INTO v FROM ingresos WHERE id = 26053 AND device_id = 29340 AND estado = 'vendido_pendiente_entrega';
  IF v <> 1 THEN RAISE EXCEPTION 'OS 26053 cambió'; END IF;

  SELECT COUNT(*) INTO v FROM ingresos WHERE id = 28951 AND fecha_ingreso::date = DATE '2025-01-08'
     AND fecha_creacion::date = DATE '2026-01-09' AND remito_ingreso = '25890';
  IF v <> 1 THEN RAISE EXCEPTION 'OS 28951 cambió'; END IF;
END $$;

-- ============================================================================
-- 1) OS 28273 entregada
-- ============================================================================
\echo == 1) OS 28273 -> entregado (esperado: UPDATE 1, INSERT 0 1, UPDATE 1) ==
UPDATE ingresos
   SET estado = 'entregado',
       fecha_entrega = TIMESTAMPTZ '2025-08-20 12:00-03',
       remito_salida = 'Remito sistema anterior 20/08/2025',
       factura_numero = 'FC A 00002-00007995',
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 28273;
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (28273, 'reparado', 'entregado', 2,
        'Entrega regularizada el 21/10/2026: remito de salida impreso en el sistema anterior el 20/08/2025; reparación '
        || 'facturada con la FC A 00002-00007995 del 22/08/2025 ("Por la reparación de Orden de Servicio N° 28273"). '
        || 'Presupuesto aprobado en el sistema anterior. No se emitió RSS.');
UPDATE quotes SET estado = 'aprobado', autorizado_por = COALESCE(NULLIF(autorizado_por, ''), 'Aprobado en el sistema anterior')
 WHERE id = 4163;

-- ============================================================================
-- 2) OS 29600 alquilada a ALCLA
-- ============================================================================
\echo == 2) OS 29600 -> alquilado (esperado: INSERT 0 1, UPDATE 1, INSERT 0 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (29600, 'ingresado', 'alquilado', 2,
        'Alquiler regularizado el 21/10/2026: ALCLA devolvió el equipo con el RDA R 00001-00026261 y el mismo día volvió '
        || 'a salir alquilado con el RTA R 00001-00026361 del 07/08/2026, emitido fuera de NEXORA. El balance de '
        || 'alquileres de Bejerman lo da en poder de ALCLA.');
UPDATE ingresos
   SET estado = 'alquilado', alquilado = TRUE, alquiler_a = 'ALCLA S.A.C.I.F.I.Y.A.',
       alquiler_remito = 'RTA R 00001-00026361', alquiler_fecha = DATE '2026-08-07',
       remito_salida = COALESCE(NULLIF(remito_salida, ''), 'RTA R 00001-00026361'),
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 29600;
INSERT INTO quotes (ingreso_id, version_num, estado) VALUES (29600, 1, 'no_aplica');

-- ============================================================================
-- 3) y 4) Bajas
-- ============================================================================
\echo == 3-4) Bajas (esperado: INSERT 0 7, UPDATE 7, INSERT 0 7, UPDATE 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
SELECT b.ingreso_id, 'ingresado', 'baja', 2, b.comentario FROM baja b;
UPDATE ingresos t
   SET estado = 'baja', ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
  FROM baja b WHERE t.id = b.ingreso_id;
INSERT INTO quotes (ingreso_id, version_num, estado) SELECT b.ingreso_id, 1, 'no_aplica' FROM baja b;
UPDATE devices SET numero_interno = 'MG 1620' WHERE id = 28732 AND numero_interno = 'MG 0160';

-- ============================================================================
-- 5) Ventas del HISTÓRICO DE BAJAS
-- ============================================================================
\echo == 5) Ventas de MG (esperado: UPDATE 5, INSERT 0 5, INSERT 0 1, UPDATE 1) ==
UPDATE devices d
   SET numero_interno = x.mg,
       mg_estado = 'inactivo_venta',
       mg_inactivo_desde = (x.fecha + TIME '12:00') AT TIME ZONE 'America/Argentina/Buenos_Aires',
       mg_venta_fecha = (x.fecha + TIME '12:00') AT TIME ZONE 'America/Argentina/Buenos_Aires',
       mg_venta_factura_numero = NULL,
       mg_venta_remito_numero = NULL,
       mg_venta_observaciones = 'Regularización 21/10/2026: HISTÓRICO DE BAJAS de MG BIO, venta del '
         || to_char(x.fecha, 'DD/MM/YYYY') || ' a ' || x.comprador_txt || ', sin remito ni factura en Bejerman.',
       mg_venta_usuario_id = 2,
       mg_venta_customer_id = x.comprador,
       alquilado = FALSE,
       alquiler_a = NULL
  FROM venta x WHERE d.id = x.device_id;
INSERT INTO device_mg_events (device_id, accion, numero_interno_snapshot, fecha_evento, factura_numero, remito_numero,
                              observaciones, usuario_id, ingreso_id, venta_customer_id, source)
SELECT x.device_id, 'venta', x.mg, (x.fecha + TIME '12:00') AT TIME ZONE 'America/Argentina/Buenos_Aires', NULL, NULL,
       d.mg_venta_observaciones, 2, CASE WHEN x.device_id = 29340 THEN 26053 END, x.comprador, 'equipos'
  FROM venta x JOIN devices d ON d.id = x.device_id;
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (26053, 'vendido_pendiente_entrega', 'vendido_entregado', 2,
        'Venta regularizada el 21/10/2026: el HISTÓRICO DE BAJAS de MG BIO registra la venta del MG 4797 a ARIEL el '
        || '19/06/2024; esta OS seguía como pendiente de entrega.');
UPDATE ingresos
   SET estado = 'vendido_entregado',
       fecha_entrega = COALESCE(fecha_entrega, TIMESTAMPTZ '2024-06-19 12:00-03'),
       alquilado = FALSE, alquiler_a = NULL, alquiler_remito = NULL, alquiler_fecha = NULL,
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-' LIMIT 1)
 WHERE id = 26053;

-- ============================================================================
-- 6) Fecha de ingreso mal tipeada
-- ============================================================================
\echo == 6) OS 28951: ingreso 08/01/2025 -> 08/01/2026 (esperado: UPDATE 1) ==
UPDATE ingresos SET fecha_ingreso = fecha_ingreso + INTERVAL '1 year'
 WHERE id = 28951 AND fecha_ingreso::date = DATE '2025-01-08';

-- ============================================================================
-- Controles
-- ============================================================================
\echo == Control: OS ==
SELECT t.id, t.device_id, t.estado::text, t.presupuesto_estado::text AS presu, to_char(t.fecha_ingreso,'YYYY-MM-DD') AS f_ing,
       to_char(t.fecha_entrega,'YYYY-MM-DD') AS f_ent, COALESCE(t.remito_salida,'') AS remito, COALESCE(t.factura_numero,'') AS fc,
       COALESCE(t.alquiler_a,'') AS alq_a, t.ubicacion_id
  FROM ingresos t WHERE t.id IN (28273, 29600, 28727, 29490, 29491, 29492, 29493, 29494, 29495, 26053, 28951) ORDER BY t.id;
\echo == Control: equipos ==
SELECT d.id, d.numero_serie, COALESCE(d.numero_interno,'') AS mg, d.mg_estado, to_char(d.mg_venta_fecha,'YYYY-MM-DD') AS venta,
       COALESCE(d.mg_venta_customer_id::text,'') AS comprador
  FROM devices d WHERE d.id IN (28732, 22987, 28957, 21289, 23936, 29340) ORDER BY d.id;
\echo == Control: la cola Pendientes general después (antes 204) ==
SELECT COUNT(*) FROM ingresos t LEFT JOIN locations loc ON loc.id = t.ubicacion_id
 WHERE LOWER(loc.nombre) = 'taller'
   AND t.estado NOT IN ('liberado','entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado');
\echo == Control: mojibake en lo escrito (esperado: 0) ==
SELECT COUNT(*) FROM (
  SELECT comentario AS txt FROM ingreso_events WHERE ts >= now() - INTERVAL '1 minute'
  UNION ALL SELECT mg_venta_observaciones FROM devices WHERE id IN (22987, 28957, 21289, 23936, 29340)
) x WHERE x.txt ~ '(Ã|Â|â€|\?\?)';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
