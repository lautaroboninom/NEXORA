-- Auditoría del catálogo operativo del 20/11/2026. Ejecución manual con psql -X.
-- La transacción y las guardas están incluidas en el archivo.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='45s';
SET LOCAL search_path=public,pg_catalog;
SET LOCAL client_encoding='UTF8';
SELECT pg_advisory_xact_lock(726498301);

CREATE TEMP TABLE cambios_preparados (
  id integer PRIMARY KEY, codigo text UNIQUE NOT NULL, condiciones jsonb NOT NULL,
  cambios jsonb NOT NULL, motivo text NOT NULL
) ON COMMIT DROP;
INSERT INTO cambios_preparados (id,codigo,condiciones,cambios,motivo) VALUES
(3524, '1208015', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nro_parte":null,"estado":null,"nombre":"Filtro de aire externo PB560 10028771","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1208015","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":1897.74,"costo_moneda":"ARS","costo_usd":null,"nro_parte":"10028771","estado":"Covidien | PB 560"}'::jsonb, 'Filtro externo PB560, PN 10028771. Fuente del costo por filtro: SBDASEP ArtProv COVI, tarifa ARS 1.897,74 por unidad, bonificación cero, modificada 04/06/2025. Medtronic identifica el PN como paquete de seis. FC A 00004-00170062 de COVI del 28/03/2025: ARS 409.913,39 netos y ARS 86.081,81 de IVA por 36 unidades comerciales; ARS 11.386,48 por unidad comercial, equivalente aproximado ARS 1.897,75 por filtro. La lista 1023 de 2026 en Insumos fila 161 muestra precio de venta unitario Home Care ARS 2.561,95.'),
(8262, '1208014', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nombre":"Filtro de aire externo LONGFIAN JAY-5Q / KONSUNG KSOC-5","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1208014","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":1913.0,"costo_moneda":"ARS","costo_usd":null}'::jsonb, 'Referencia de TSD del 2025-02-17. SBDASEP ArtProv, artículo 1208014, apr_PrProv=1913, aprmon_CodigoPrProv=1, bonificación 0. Lista 1023 Insumos fila 96, venta Home Care $2.582,55. La tarifa es de TSD. La única FC en el código es interempresa a cero y la lista Home Care identifica un precio de venta.'),
(8337, '1409045', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"estado":"Movi-vac | A-600","nombre":"Fusible minificha 3 A","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1409045","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":59.06,"costo_moneda":"ARS","costo_usd":null,"estado":"Movi-vac | A-600\nMovi-vac | A-550"}'::jsonb, 'Referencia de MELFUS del 2025-09-23. SBDASEP ItemComp/CabCompra. FC A 00003-00012807, renglón 1. ME052 «Fusible minificha 3 A». Neto -29529,5 en moneda de cuenta 1, cantidad 500. Maestro, fila 162, ME-052 = fusible minificha 3 A. ArtProv ME052 confirma $59,059. El importe $228,334 repetido en 223 referencias de ArtProv requiere validación y se excluye. Se mantiene A-600 y se agrega A-550 según el maestro ME-052, fusible minificha 3 A.'),
(8782, '1416031', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nombre":"Valvula reguladora de vacio 1/4","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1416031","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":5000.0,"costo_moneda":"ARS","costo_usd":null}'::jsonb, 'Referencia de PLAS del 2026-09-04. SBDASEP ArtProv 1416031 PLAS $5.000, bonificación 0. Última FC A 00003-00000532, 12/08/2026, $3.400 netos por unidad, 193 unidades. Tarifa posterior a la compra de la válvula reguladora de vacío 1/4. Si se usa estrictamente último costo de adquisición, tomar $3.400.'),
(8841, '1413001', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nombre":"Pata de goma C-500","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1413001","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":231.41,"costo_moneda":"ARS","costo_usd":null}'::jsonb, 'Referencia de DGA del 2026-05-15. SBDASEP ItemComp/CabCompra. FC A 00007-00017904, renglón 1. PS001 «Pata de goma C-500». Neto -87933,9 en moneda de cuenta 1, cantidad 380. Maestro, fila 268, PS-001 = pata de goma C-500. ArtProv 1413001 confirma $231,405 por pieza. Redondeo comercial a centavos. El costo corresponde al SKU de la pata C-500, maestro PS-001 y tarifa de DGA para 1413001; la asociación existente con A-550 requiere confirmación de la pieza física.'),
(8910, '1208017', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nombre":"Filtro de aire interno para JAY-5/5Q/10 Longfian","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1208017","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":1490.5,"costo_moneda":"ARS","costo_usd":null}'::jsonb, 'Referencia de TSD del 2025-09-26. SBDASEP ItemComp/CabCompra. FC A 00002-00001687, renglón 1. 1208017 «Filtro de aire interno JAY5 / JAY10 / JAY5Q». Neto -459074 en moneda de cuenta 1, cantidad 308. ArtProv concuerda. La factura interempresa de importe cero no se usó.'),
(9259, 'BI001', '{"nro_parte":null,"estado":"Medix | PC-305","nombre":"Bisagra portillo Incubadora Medix PC307","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"BI001"}'::jsonb, '{"nro_parte":"R12116","estado":"Medix | PC-305\nMedix | PC-307"}'::jsonb, 'PN R12116 de la bisagra de portillo Medix. Se conserva PC-305 y se incorpora PC-307, modelo que consta en la ficha y en las facturas de Intramédica.'),
(9275, 'ME090', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nombre":"Pila botón CR1220","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"ME090","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":1115.0,"costo_moneda":"ARS","costo_usd":null}'::jsonb, 'Referencia de SANTOS del 2026-10-28. SBDASEP ItemComp/CabCompra. FC A 00008-00011038, renglón 1. ME090 «Pila botón CR1220». Neto -11150 en moneda de cuenta 1, cantidad 10. Última factura externa onerosa localizada para esta pieza. Valor histórico neto de IVA.'),
(9298, 'VN001', '{"estado":"Longfian | JAY-5\nLongfian | JAY-10","notas":"Desde el 19/11/2026 reúne la ficha local 1519011 «ELECTROVÁLVULA LONGFIAN JAY-5/JAY-10» (id 8911): La electroválvula del JAY-5 / JAY-10 es la válvula neumática VN001 de Bejerman (VN-001 del maestro); la VN003 es la del JAY-10 con otro código: se unifica en el inventario.","nombre":"Válvula neumática JAY-5","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"VN001"}'::jsonb, '{"estado":"Longfian | JAY-5","notas":"La ficha 8911 se había unido a VN001 el 19/11/2026. La FCI LONG 00230053 distingue VN001 para JAY-5 y VN003 para JAY-10. Para seleccionar la válvula del JAY-10 corresponde VN003. El historial anterior se conserva."}'::jsonb, 'Quitar JAY-10 de VN001 y conservar JAY-5. La factura de importación LONG distingue las referencias de los dos modelos.'),
(9300, 'VN003', '{"estado":null,"notas":"Válvula neumática del JAY-10: en NEXORA la misma electroválvula sirve al JAY-5 y al JAY-10 y se usa la VN001. Tiene stock en Bejerman (10 al 19/11/2026): se unifica con el conteo, si los técnicos confirman que es la misma.","nombre":"Valvula neumatica JAY-10","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"VN003"}'::jsonb, '{"estado":"Longfian | JAY-10","notas":"Válvula neumática para Longfian JAY-10. La FCI LONG 00230053 distingue este artículo de VN001 para JAY-5. Se usa VN003 para seleccionar el repuesto del JAY-10."}'::jsonb, 'Asociar VN003 a JAY-10 y corregir la indicación anterior de usar VN001. La lista de Longfian cotiza la válvula en USD 22. Falta costeo nacionalizado propio.'),
(9370, '1208056', '{"costo_neto":0.0,"costo_moneda":"USD","costo_usd":null,"nombre":"Filtro interno KONSUNG KSOC-5","tipo_articulo":"nuevo","activo":true,"bejerman_codigo":"1208056","precio_venta":null,"multiplicador":null,"bejerman_factor_conversion":1.0}'::jsonb, '{"costo_neto":19270.0,"costo_moneda":"ARS","costo_usd":null}'::jsonb, 'Referencia de MEDICA del 2026-10-01. SBDASEP ItemComp/CabCompra. FC A 00002-00006991, renglón 2. 1208056 «Filtro interno p/KSOC-5 KONSUNG». Neto -578100 en moneda de cuenta 1, cantidad 30. La FC por el código 1208056 de OXIHC/MG BIO describe un filtro Inogen G5. Se usa la FC nacional de MEDICA en SEPID, coincidente con ArtProv. La FCI KONSUN por USD 2 es FOB anterior.');

-- Bloquear las fichas en orden fijo antes de comparar o registrar cualquier valor.
SELECT c.id FROM catalogo_repuestos c JOIN cambios_preparados p ON p.id=c.id ORDER BY c.id FOR UPDATE OF c;
SELECT id FROM technical_catalog_requests WHERE id=81 FOR UPDATE;
SELECT id FROM technical_work_catalog WHERE id=68 FOR SHARE;
SELECT id FROM technical_intervention_items WHERE id=1096 FOR SHARE;

DO $guardas$
BEGIN
  IF to_regclass('public.ops_bkp_20261120_reparaciones') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo de catálogo operativo del 20/11/2026';
  END IF;
  IF (SELECT COUNT(*) FROM cambios_preparados)<>11 OR EXISTS (
    SELECT 1 FROM cambios_preparados p LEFT JOIN catalogo_repuestos c ON c.id=p.id
      WHERE c.id IS NULL OR c.codigo IS DISTINCT FROM p.codigo OR NOT (to_jsonb(c) @> p.condiciones)
  ) THEN RAISE EXCEPTION 'Cambió alguna ficha, asociación, precio o parámetro de costo revisado; relevar de nuevo'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM technical_catalog_requests r JOIN technical_work_catalog w ON w.id=68 AND w.activo
      JOIN technical_intervention_items i ON i.id=1096 AND i.ingreso_id=r.ingreso_id AND i.trabajo_id=w.id AND i.tipo='trabajo'
     WHERE r.id=81 AND r.ingreso_id=29949 AND r.tipo='trabajo' AND r.estado='aprobada'
       AND r.resolved_catalog_id=2113 AND lower(r.nombre)='ajuste de tecla on/off'
       AND lower(w.nombre)=lower(r.nombre) AND i.observaciones=r.observaciones
  ) THEN RAISE EXCEPTION 'La solicitud 81 o el trabajo aprobado 68 cambiaron'; END IF;
END $guardas$;

CREATE TABLE ops_bkp_20261120_reparaciones (
  entidad text NOT NULL CHECK (entidad IN ('catalogo_repuestos','technical_catalog_requests')),
  fila_id integer NOT NULL, codigo text, antes jsonb NOT NULL, despues jsonb NOT NULL,
  campos text[] NOT NULL, motivo text NOT NULL, cambio_id integer UNIQUE, reversion_id integer UNIQUE,
  aplicado_at timestamptz NOT NULL DEFAULT clock_timestamp(), revertido_at timestamptz,
  PRIMARY KEY(entidad,fila_id)
);

-- Las imágenes completas permiten auditar el estado; la reversión sólo compara y restaura los campos editados.
INSERT INTO ops_bkp_20261120_reparaciones (entidad,fila_id,codigo,antes,despues,campos,motivo)
SELECT 'catalogo_repuestos',c.id,c.codigo,to_jsonb(c),to_jsonb(c)||p.cambios,
       ARRAY(SELECT jsonb_object_keys(p.cambios) ORDER BY 1),p.motivo
  FROM catalogo_repuestos c JOIN cambios_preparados p ON p.id=c.id;
INSERT INTO ops_bkp_20261120_reparaciones (entidad,fila_id,codigo,antes,despues,campos,motivo)
SELECT 'technical_catalog_requests',r.id,NULL,to_jsonb(r),to_jsonb(r)||jsonb_build_object('resolved_catalog_id',68),
       ARRAY['resolved_catalog_id'],'Solicitud 81, OS 29949. El trabajo aprobado es el 68, ajuste de tecla ON/OFF. El 2113 correspondía a una ficha de repuesto.'
  FROM technical_catalog_requests r WHERE r.id=81;

UPDATE catalogo_repuestos c
   SET costo_moneda=v.costo_moneda,costo_neto=v.costo_neto,costo_usd=v.costo_usd,
       nro_parte=v.nro_parte,estado=v.estado,notas=v.notas,updated_at=now()
  FROM ops_bkp_20261120_reparaciones b
  CROSS JOIN LATERAL jsonb_populate_record(NULL::catalogo_repuestos,b.despues) v
 WHERE b.entidad='catalogo_repuestos' AND c.id=b.fila_id;
UPDATE technical_catalog_requests SET resolved_catalog_id=68 WHERE id=81 AND tipo='trabajo';

DO $registro$
DECLARE
  b record; actual jsonb; clave text; registro integer;
BEGIN
  FOR b IN SELECT * FROM ops_bkp_20261120_reparaciones ORDER BY entidad,fila_id LOOP
    IF b.entidad='catalogo_repuestos' THEN
      SELECT to_jsonb(c) INTO STRICT actual FROM catalogo_repuestos c WHERE id=b.fila_id;
    ELSE
      SELECT to_jsonb(r) INTO STRICT actual FROM technical_catalog_requests r WHERE id=b.fila_id;
    END IF;
    FOREACH clave IN ARRAY b.campos LOOP
      IF (actual->clave) IS DISTINCT FROM (b.despues->clave) THEN
        RAISE EXCEPTION 'Verificación fallida en % % campo %',b.entidad,b.fila_id,clave;
      END IF;
    END LOOP;
    INSERT INTO repuestos_cambios (repuesto_id,codigo,accion,nombre_prev,nombre_new,nota)
    VALUES (CASE WHEN b.entidad='catalogo_repuestos' THEN b.fila_id END,b.codigo,
            CASE WHEN b.entidad='technical_catalog_requests' THEN 'correccion_solicitud_trabajo'
                 WHEN 'costo_neto'=ANY(b.campos) THEN 'costo' ELSE 'edicion' END,
            b.antes->>'nombre',actual->>'nombre','Catálogo operativo 20/11/2026. '||b.motivo)
    RETURNING id INTO registro;
    UPDATE ops_bkp_20261120_reparaciones SET despues=actual,cambio_id=registro
     WHERE entidad=b.entidad AND fila_id=b.fila_id;
  END LOOP;
  IF (SELECT count(*) FROM ops_bkp_20261120_reparaciones WHERE cambio_id IS NOT NULL)<>12 THEN
    RAISE EXCEPTION 'Número inesperado de filas auditadas';
  END IF;
END $registro$;
COMMIT;
