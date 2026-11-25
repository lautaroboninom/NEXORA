-- MG 1855 (M006005598): cierra la OS 29828, que lo seguía ofreciendo en la Estantería de Alquiler (25/11/2026).
--
-- El 03/11 se unificó la serie en la ficha del MG 1855 (device 29333) y el 11/11 la OS 29901, de la misma
-- ficha, pasó a baja: la MADRE da al MG 1855 de BAJA el 11/11/2026 por obsoleto y Bejerman lo tiene en DES.
-- La OS 29828 es el regreso anterior del mismo equipo (RDA 5045 del 14/08) y quedó «controlado_sin_defecto»
-- en la estantería. Se cierra como lo hace la hoja de servicio (estado baja y ubicación «-»), pero sin
-- encolar el pase STR -> DES ni repetir el aviso patrimonial: los dos ya se hicieron con la 29901.
--
-- Ensayo (termina en ROLLBACK): psql -U sepid -d servicio_tecnico < este_archivo
-- Aplicar:                       psql -U sepid -d servicio_tecnico -v confirmar=1 < este_archivo
-- Reversión: mg1855_cerrar_os29828_20261125_revertir.sql

\set ON_ERROR_STOP on
\if :{?confirmar}
\else
  \set confirmar 0
\endif

BEGIN;
SET LOCAL statement_timeout = '30s';

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ingresos WHERE id = 29828 AND device_id = 29333 AND estado = 'controlado_sin_defecto')
     OR NOT EXISTS (SELECT 1 FROM ingresos WHERE id = 29901 AND device_id = 29333 AND estado = 'baja') THEN
    RAISE EXCEPTION 'Las OS 29828 y 29901 ya no están como se vieron el 25/11/2026: no se aplica nada.';
  END IF;
END $$;

UPDATE ingresos
   SET estado = 'baja',
       ubicacion_id = (SELECT id FROM locations WHERE nombre = '-')
 WHERE id = 29828;

DO $$
BEGIN
  IF to_regclass('public.ingreso_baja_requests') IS NOT NULL THEN
    UPDATE ingreso_baja_requests
       SET accepted_at = COALESCE(accepted_at, NOW())
     WHERE ingreso_id = 29828 AND accepted_at IS NULL AND canceled_at IS NULL;
  END IF;
END $$;

INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
VALUES (29828, 'controlado_sin_defecto', 'baja', 2,
        'Regularización 25/11/2026: es el mismo MG 1855 que la OS 29901, dado de baja por obsoleto el 11/11/2026. Sin movimiento en Bejerman: ya está en DES.');

\echo '=== OS del MG 1855'
SELECT i.id, i.estado, l.nombre AS ubicacion FROM ingresos i LEFT JOIN locations l ON l.id = i.ubicacion_id
 WHERE i.device_id = 29333 ORDER BY i.id;

\if :confirmar
COMMIT;
\echo 'APLICADO'
\else
ROLLBACK;
\echo 'ENSAYO: no quedó nada aplicado (ROLLBACK)'
\endif
