\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
SET LOCAL client_encoding='UTF8';
SET LOCAL search_path=public,pg_catalog;
SELECT pg_advisory_xact_lock(726498301);
LOCK TABLE catalogo_repuestos IN SHARE ROW EXCLUSIVE MODE;

DO $revertir$
DECLARE
 b record;
 actual jsonb;
 registro integer;
BEGIN
 IF (SELECT count(*) FROM ops_bkp_20261124_faltantes)<>36
 OR EXISTS (SELECT FROM ops_bkp_20261124_faltantes WHERE reversion_id IS NOT NULL) THEN
  RAISE EXCEPTION 'Respaldo incompleto o ya revertido';
 END IF;
 FOR b IN SELECT * FROM ops_bkp_20261124_faltantes ORDER BY repuesto_id LOOP
  SELECT to_jsonb(c) INTO STRICT actual FROM catalogo_repuestos c WHERE c.id=b.repuesto_id;
  IF actual IS DISTINCT FROM b.despues
     OR EXISTS (SELECT FROM repuestos_cambios WHERE repuesto_id=b.repuesto_id AND id>b.cambio_id)
     OR (b.antes IS NULL AND (
       EXISTS(SELECT FROM quote_items WHERE repuesto_id=b.repuesto_id OR repuesto_codigo=b.codigo)
       OR EXISTS(SELECT FROM technical_intervention_items WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM technical_catalog_requests WHERE tipo='repuesto' AND resolved_catalog_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_movimientos WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_proveedores WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_conteos WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_altas_bejerman WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_compras_historial WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_stock_local WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM repuestos_stock_bejerman WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM production_order_components WHERE repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM preventivo_plan_repuestos WHERE catalogo_repuesto_id=b.repuesto_id)
       OR EXISTS(SELECT FROM preventivo_repuesto_plantillas WHERE catalogo_repuesto_id=b.repuesto_id)
     )) THEN
   RAISE EXCEPTION 'La ficha % cambio o tiene actividad. Revisar antes de revertir.',b.codigo;
  END IF;
  UPDATE catalogo_repuestos SET activo=false,updated_at=now() WHERE id=b.repuesto_id;
  INSERT INTO repuestos_cambios(repuesto_id,codigo,accion,nombre_prev,nota)
  VALUES(b.repuesto_id,b.codigo,'reversion',actual->>'nombre','Reversion catalogo de taller 24/11/2026. Registro '||b.cambio_id)
  RETURNING id INTO registro;
  UPDATE ops_bkp_20261124_faltantes SET reversion_id=registro,revertido_at=clock_timestamp() WHERE repuesto_id=b.repuesto_id;
 END LOOP;
END $revertir$;
COMMIT;
