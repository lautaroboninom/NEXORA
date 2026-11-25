-- Reversión operativa por baja lógica. Conserva la ficha y ambas entradas de auditoría.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL search_path=public,pg_catalog;
SELECT pg_advisory_xact_lock(726498301);
LOCK TABLE catalogo_repuestos IN SHARE ROW EXCLUSIVE MODE;
DO $guard$
DECLARE b ops_bkp_20261120_g2s_c20%ROWTYPE;
BEGIN
  SELECT * INTO STRICT b FROM ops_bkp_20261120_g2s_c20 WHERE codigo='1502018';
  IF NOT EXISTS(SELECT 1 FROM catalogo_repuestos c WHERE c.id=b.repuesto_id AND to_jsonb(c)=b.despues)
   OR EXISTS(SELECT 1 FROM repuestos_cambios WHERE repuesto_id=b.repuesto_id AND id<>b.cambio_id)
   OR EXISTS(SELECT 1 FROM quote_items WHERE repuesto_id=b.repuesto_id OR repuesto_codigo=b.codigo)
   OR EXISTS(SELECT 1 FROM technical_intervention_items WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM technical_catalog_requests WHERE tipo='repuesto' AND resolved_catalog_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_movimientos WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_proveedores WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_conteos WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_altas_bejerman WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_compras_historial WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_stock_local WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM production_order_components WHERE repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM preventivo_plan_repuestos WHERE catalogo_repuesto_id=b.repuesto_id)
   OR EXISTS(SELECT 1 FROM preventivo_repuesto_plantillas WHERE catalogo_repuesto_id=b.repuesto_id)
  THEN RAISE EXCEPTION 'La ficha cambió, se vinculó o tiene actividad; revisar antes de revertir'; END IF;
  UPDATE catalogo_repuestos SET activo=false,updated_at=now() WHERE id=b.repuesto_id;
  INSERT INTO repuestos_cambios(repuesto_id,codigo,accion,nombre_prev,nota)
    VALUES(b.repuesto_id,b.codigo,'baja',b.despues->>'nombre','Reversión del alta provisional G2S C20 20/11/2026.');
END $guard$;
COMMIT;
