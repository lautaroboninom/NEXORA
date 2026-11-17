-- Deshace cancelar_ordenes_portal_20261116_aplicar.sql: las 29 órdenes del portal vuelven a
-- «armado_pendiente_entrega» y se borran los eventos de la cancelación. No toca Bejerman.
--
-- Uso:     psql ... -v ON_ERROR_STOP=1 -f cancelar_ordenes_portal_20261116_revertir.sql
-- Ensayo:  agregar -v ensayo=1 (termina con ROLLBACK).

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('app.user_id', '2', true);
SELECT set_config('app.user_role', 'jefe', true);

CREATE TEMP TABLE portal_canceladas ON COMMIT DROP AS
SELECT DISTINCT e.order_id AS id
  FROM delivery_order_events e
 WHERE e.metadata->>'regularizationId' = 'portal-cancelado-20261116';

DO $$
DECLARE v integer;
BEGIN
  SELECT COUNT(*) INTO v FROM portal_canceladas c JOIN delivery_orders o ON o.id = c.id
   WHERE o.source_system = 'portal' AND o.status = 'cancelado' AND o.cancelled_by_user_id = 2;
  IF v <> 29 THEN RAISE EXCEPTION 'Se esperaban 29 órdenes del portal canceladas por el script y hay %', v; END IF;
END $$;

\echo == Órdenes (esperado: UPDATE 29, DELETE 29) ==
UPDATE delivery_orders o
   SET status = 'armado_pendiente_entrega', cancelled_by_user_id = NULL, cancelled_at = NULL
  FROM portal_canceladas c
 WHERE o.id = c.id;
DELETE FROM delivery_order_events WHERE metadata->>'regularizationId' = 'portal-cancelado-20261116';

\if :{?ensayo}
  \echo == ENSAYO: ROLLBACK ==
  ROLLBACK;
\else
  COMMIT;
\endif
