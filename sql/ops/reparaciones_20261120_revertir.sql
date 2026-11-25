-- Auditoría del catálogo operativo del 20/11/2026. Ejecución manual con psql -X.
-- La transacción y las guardas están incluidas en el archivo.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='45s';
SET LOCAL search_path=public,pg_catalog;
SET LOCAL client_encoding='UTF8';
SELECT pg_advisory_xact_lock(726498301);

DO $inicio$
BEGIN
  IF to_regclass('public.ops_bkp_20261120_reparaciones') IS NULL THEN
    RAISE EXCEPTION 'No existe el respaldo de catálogo operativo del 20/11/2026';
  END IF;
END $inicio$;
LOCK TABLE ops_bkp_20261120_reparaciones IN SHARE ROW EXCLUSIVE MODE;
SELECT c.id FROM catalogo_repuestos c JOIN ops_bkp_20261120_reparaciones b
  ON b.entidad='catalogo_repuestos' AND c.id=b.fila_id ORDER BY c.id FOR UPDATE OF c;
SELECT id FROM technical_catalog_requests WHERE id=81 FOR UPDATE;

DO $revertir$
DECLARE
  b record; actual jsonb; restaurado jsonb; clave text; registro integer;
  esperado catalogo_repuestos%ROWTYPE;
BEGIN
  IF (SELECT count(*) FROM ops_bkp_20261120_reparaciones)<>12
      OR (SELECT count(*) FROM ops_bkp_20261120_reparaciones WHERE entidad='catalogo_repuestos')<>11
      OR NOT EXISTS (SELECT 1 FROM ops_bkp_20261120_reparaciones WHERE entidad='technical_catalog_requests' AND fila_id=81)
      OR EXISTS (SELECT 1 FROM ops_bkp_20261120_reparaciones AS respaldo LEFT JOIN repuestos_cambios AS l ON l.id=respaldo.cambio_id
          WHERE respaldo.revertido_at IS NOT NULL OR respaldo.reversion_id IS NOT NULL OR l.id IS NULL
             OR l.nota IS DISTINCT FROM ('Catálogo operativo 20/11/2026. '||respaldo.motivo)) THEN
    RAISE EXCEPTION 'Respaldo incompleto, registro ausente/modificado o reversión ya efectuada';
  END IF;
  FOR b IN SELECT * FROM ops_bkp_20261120_reparaciones ORDER BY entidad,fila_id LOOP
    IF b.entidad='catalogo_repuestos' THEN
      SELECT to_jsonb(c) INTO STRICT actual FROM catalogo_repuestos c WHERE id=b.fila_id AND codigo=b.codigo;
    ELSE
      SELECT to_jsonb(r) INTO STRICT actual FROM technical_catalog_requests r
       WHERE id=b.fila_id AND tipo='trabajo' AND estado='aprobada' AND ingreso_id=29949;
    END IF;
    restaurado=actual;
    FOREACH clave IN ARRAY b.campos LOOP
      IF (actual->clave) IS DISTINCT FROM (b.despues->clave) THEN
        RAISE EXCEPTION '% % campo % cambió luego de la aplicación. No se revirtió ninguna fila.',b.entidad,b.fila_id,clave;
      END IF;
      restaurado=jsonb_set(restaurado,ARRAY[clave],b.antes->clave);
    END LOOP;
    IF b.entidad='catalogo_repuestos' THEN
      esperado=jsonb_populate_record(NULL::catalogo_repuestos,restaurado);
      UPDATE catalogo_repuestos SET costo_moneda=esperado.costo_moneda,costo_neto=esperado.costo_neto,
        costo_usd=esperado.costo_usd,nro_parte=esperado.nro_parte,estado=esperado.estado,
        notas=esperado.notas,updated_at=now() WHERE id=b.fila_id;
      SELECT to_jsonb(c) INTO STRICT actual FROM catalogo_repuestos c WHERE id=b.fila_id;
    ELSE
      UPDATE technical_catalog_requests SET resolved_catalog_id=(restaurado->>'resolved_catalog_id')::integer
       WHERE id=b.fila_id;
      SELECT to_jsonb(r) INTO STRICT actual FROM technical_catalog_requests r WHERE id=b.fila_id;
    END IF;
    FOREACH clave IN ARRAY b.campos LOOP
      IF (actual->clave) IS DISTINCT FROM (b.antes->clave) THEN
        RAISE EXCEPTION 'La reversión no restauró % % campo %',b.entidad,b.fila_id,clave;
      END IF;
    END LOOP;
    INSERT INTO repuestos_cambios (repuesto_id,codigo,accion,nombre_prev,nombre_new,nota)
    VALUES (CASE WHEN b.entidad='catalogo_repuestos' THEN b.fila_id END,b.codigo,'reversion',
            actual->>'nombre',actual->>'nombre','Reversión catálogo operativo 20/11/2026. Registro '||b.cambio_id||'. '||b.motivo)
    RETURNING id INTO registro;
    UPDATE ops_bkp_20261120_reparaciones SET reversion_id=registro,revertido_at=clock_timestamp()
      WHERE entidad=b.entidad AND fila_id=b.fila_id;
  END LOOP;
END $revertir$;
COMMIT;
