-- Reversión de regularizar_entrega_os28538_20261027_aplicar.sql: la OS 28538 vuelve a 'liberado'.
-- Correr ANTES de la reversión de Bejerman (scripts/ops/regularizar_entrega_os28538_bejerman_20261027.py
-- con APPLY=1 REVERTIR=1), que exige la OS abierta otra vez.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f regularizar_entrega_os28538_20261027_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM ingresos
   WHERE id = 28538 AND device_id = 28584 AND estado = 'entregado'
     AND remito_salida = 'Sin RSS: salió con la OS 28537' AND factura_numero = 'A2-8260'
     AND (fecha_entrega AT TIME ZONE 'America/Argentina/Buenos_Aires') = TIMESTAMP '2025-10-21 12:00';
  IF v <> 1 THEN RAISE EXCEPTION 'La OS 28538 no está como la dejó la regularización: no se revierte'; END IF;
END $$;

\echo == OS 28538 -> liberado (esperado: UPDATE 1) ==
UPDATE ingresos
   SET estado = 'liberado',
       fecha_entrega = NULL,
       remito_salida = NULL,
       factura_numero = NULL,
       ubicacion_id = (SELECT id FROM locations WHERE nombre = 'Taller' LIMIT 1)
 WHERE id = 28538;

\echo == Historial (esperado: INSERT 0 1) ==
INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (28538, 'entregado', 'liberado', 2,
        'Reversión de la entrega regularizada el 27/10/2026 (sql/ops/regularizar_entrega_os28538_20261027_aplicar.sql).');

SELECT t.id, t.estado::text, t.fecha_entrega, t.remito_salida, t.factura_numero, t.ubicacion_id
  FROM ingresos t WHERE t.id = 28538;

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
