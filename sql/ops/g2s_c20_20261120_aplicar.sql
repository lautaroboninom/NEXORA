-- Alta local provisional. Verificar antes de ejecutar que 1502018 sigue libre
-- en SBDASEP y SBDAMGBI y que el PN 61210582 no adquirió otro artículo.
-- Ejecutar con psql -X -v ON_ERROR_STOP=1. La transacción es parte del archivo.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '45s';
SET LOCAL search_path = public, pg_catalog;
SELECT pg_advisory_xact_lock(726498301);
LOCK TABLE catalogo_repuestos IN SHARE ROW EXCLUSIVE MODE;

DO $check$
BEGIN
  IF to_regclass('public.ops_bkp_20261120_g2s_c20') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe un respaldo de esta operación';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo='1502018' OR bejerman_codigo='1502018'
     OR concat_ws(' ',nombre,nro_parte,bejerman_descripcion) LIKE '%61210582%'
     OR (concat_ws(' ',nombre,bejerman_descripcion) ~* '(placa|control|pcba|main.?board)'
       AND concat_ws(' ',nombre,bejerman_descripcion) ~* 'g2s' AND concat_ws(' ',nombre,bejerman_descripcion) ~* 'c[ -]?20'))
    OR NOT EXISTS (SELECT 1 FROM repuestos_subrubros WHERE codigo='1502' AND lower(nombre)='placa')
    OR EXISTS (SELECT 1 FROM generate_series(1,17) AS g(i) WHERE NOT EXISTS
       (SELECT 1 FROM catalogo_repuestos WHERE codigo='1502'||lpad(g.i::text,3,'0')))
    OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_codigo='1502018')
    OR EXISTS (SELECT 1 FROM repuestos_altas_bejerman WHERE codigo='1502018')
    OR EXISTS (SELECT 1 FROM repuestos_compras_historial WHERE article_code='1502018')
  THEN RAISE EXCEPTION 'Cambió el catálogo, el subrubro o el uso de este código: recalcular en las tres bases'; END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id=7868 AND codigo='1505002' AND nro_parte='1502018')
    OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id<>7868 AND nro_parte='1502018') THEN
    RAISE EXCEPTION 'Cambió el alias histórico de la placa buzzer PB500';
  END IF;
END $check$;

CREATE TABLE ops_bkp_20261120_g2s_c20 (
  codigo text PRIMARY KEY, antes jsonb, despues jsonb NOT NULL, repuesto_id integer NOT NULL, cambio_id integer NOT NULL
);
WITH nueva AS (
  INSERT INTO catalogo_repuestos
    (codigo,nombre,activo,tipo_articulo,subrubro_codigo,marca_fabricante,nro_parte,estado,costo_moneda,costo_usd,notas)
  VALUES ('1502018','Placa de control G2S C20 BMC (PN 61210582)',true,'nuevo','1502','BMC','61210582',
    'BMC | CPAP G2S | C20','USD',NULL,
    'BMC G2S Series Service Manual V4.0, apéndice 1, ítem 1. Placa principal C20. Costo de compra pendiente de cotización por PN. Código local provisional.')
  RETURNING *
), cambio AS (
  INSERT INTO repuestos_cambios (repuesto_id,codigo,accion,nombre_new,nota)
  SELECT id,codigo,'alta_provisoria',nombre,'Alta provisional G2S C20 20/11/2026. Referencia BMC 61210582. Costo pendiente.'
    FROM nueva RETURNING id,repuesto_id
)
INSERT INTO ops_bkp_20261120_g2s_c20 SELECT n.codigo,NULL,to_jsonb(n),n.id,c.id FROM nueva n JOIN cambio c ON c.repuesto_id=n.id;

DO $verify$
BEGIN
  IF (SELECT count(*) FROM ops_bkp_20261120_g2s_c20 b JOIN catalogo_repuestos c ON c.id=b.repuesto_id
      JOIN repuestos_cambios l ON l.id=b.cambio_id AND l.repuesto_id=c.id
      WHERE c.activo AND c.nro_parte='61210582' AND c.tipo_articulo='nuevo' AND c.bejerman_codigo IS NULL
      AND c.costo_usd IS NULL AND c.stock_on_hand=0 AND b.despues=to_jsonb(c))<>1 THEN
    RAISE EXCEPTION 'El alta no pasó el control de identidad, costo y vinculación'; END IF;
END $verify$;
COMMIT;
