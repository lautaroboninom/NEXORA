-- Reversión de: Alta de producción MoviVac 27/10/2026 (alta_repuestos_produccion_movivac_aplicar_20261027.sql, v2)
-- Deshace sólo lo marcado por el alta; corta si las fichas nuevas ya se usaron.
-- Ojo: vuelve a dejar las fichas 7 y 124 vinculadas a los artículos MoviVac 1416018 y 1416025.
\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';
BEGIN;
SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Alta de producción MoviVac 27/10/2026%') THEN
    RAISE EXCEPTION 'No hay rastros del alta: nada que revertir.';
  END IF;
  IF EXISTS (
    SELECT 1 FROM repuestos_cambios rc
     WHERE rc.accion = 'alta' AND rc.nota LIKE '%Alta de producción MoviVac 27/10/2026%'
       AND (EXISTS (SELECT 1 FROM quote_items qi WHERE qi.repuesto_id = rc.repuesto_id)
            OR EXISTS (SELECT 1 FROM repuestos_movimientos m WHERE m.repuesto_id = rc.repuesto_id)
            OR EXISTS (SELECT 1 FROM repuestos_compras_historial h WHERE h.repuesto_id = rc.repuesto_id)
            OR EXISTS (SELECT 1 FROM repuestos_conteos ct WHERE ct.repuesto_id = rc.repuesto_id))
  ) THEN
    RAISE EXCEPTION 'Alguna ficha nueva ya tiene uso (presupuesto, movimiento, compra o conteo): revertir a mano.';
  END IF;
END
$$;

-- 3) Reactivaciones
UPDATE catalogo_repuestos SET activo = FALSE, updated_at = NOW()
 WHERE id IN (SELECT repuesto_id FROM repuestos_cambios WHERE accion = 'reactivacion' AND nota LIKE '%Alta de producción MoviVac 27/10/2026%');

-- 2) Altas
DELETE FROM repuestos_stock_bejerman
 WHERE repuesto_id IN (SELECT repuesto_id FROM repuestos_cambios WHERE accion = 'alta' AND nota LIKE '%Alta de producción MoviVac 27/10/2026%');
DELETE FROM catalogo_repuestos
 WHERE id IN (SELECT repuesto_id FROM repuestos_cambios WHERE accion = 'alta' AND nota LIKE '%Alta de producción MoviVac 27/10/2026%');

-- 1) Fichas 7 y 124
UPDATE catalogo_repuestos
   SET codigo = '1416018', bejerman_codigo = '1416018', bejerman_descripcion = 'PLACA ELECTRONICA ARMADA MOVI VAC',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, subrubro_codigo = '1416', updated_at = NOW()
 WHERE id = 7 AND codigo = 'SC-101';
UPDATE catalogo_repuestos
   SET codigo = '1416025', bejerman_codigo = '1416025', bejerman_descripcion = 'CABLEADO LLAVE DE ENCENDIDO',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, subrubro_codigo = '1416',
       activo = TRUE, updated_at = NOW()
 WHERE id = 124 AND codigo = 'SC-108';
UPDATE quote_items SET repuesto_codigo = '1416018' WHERE repuesto_id = 7 AND repuesto_codigo = 'SC-101';
UPDATE quote_items SET repuesto_codigo = '1416025' WHERE repuesto_id = 124 AND repuesto_codigo = 'SC-108';

DELETE FROM repuestos_cambios WHERE nota LIKE '%Alta de producción MoviVac 27/10/2026%';

SELECT id, codigo, nombre, activo, bejerman_codigo FROM catalogo_repuestos WHERE id IN (7, 124) ORDER BY id;
COMMIT;
