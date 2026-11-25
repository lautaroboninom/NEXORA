-- Reversión de articulos_bejerman_20261119_aplicar.sql (sólo NEXORA). Hay que correrla ANTES del alta en Bejerman: si alguna
-- ficha ya quedó vinculada a un artículo nuevo, se niega (ese artículo hay que resolverlo a mano en Bejerman).
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
BEGIN
  IF to_regclass('public.ops_bkp_20261119_articulos') IS NULL THEN
    RAISE EXCEPTION 'No está el respaldo ops_bkp_20261119_articulos: no hay nada que revertir.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Artículos en Bejerman 19/11/2026%') <> 253 THEN
    RAISE EXCEPTION 'No están los 253 registros de la corrección.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (9152,3897,3898,8165,8160,3929,3986,3994,3995,3996,4038,4039,194,4077,4078,9371,2199,9372,9373,4096,4100,4102,4103,9374,4110,4111,4115,4118,21,4125,9378,4143,9375,4145,4146,4147,4149,4150,4152,4153,4154,4155,4156,4157,4158,4159,4160,4161,4163,4171,9376,9377,8164,8161,8158,8167,8163,8166,4189,4232,4233,4234,4235,4236,4237,4238,2191,4240,4241,4242,4243,4244,4245,4246,4247,2184,4251,9379,4253,2201,4255,4260,4261,8168,9339,9340,82,83,7892,7872,3579,7899,3874,8550,3896,7898,9142,9145,7876,9236,9240,7881,9331,7861,9133,7863,33,7,8,2198,9157,7859,7874,9148,9336,9338,9150,9242,9137,9151,9335,9238,7885,8917,8918,9158,8919,9135,9153,9149,9154,9155,9341,9140,156,157,158,9138,7864,7867,7870,7880,7894,7897,9132,9147,9241,9243,9327,9328,9332,9333,9334,9337,9342,9344,122,2200,190,149,2202,9131,9134,9136,9343,7877,7912,7908,7910,7902,7891,7904,7906,7875,9329,9330) AND bejerman_codigo IS NOT NULL) THEN
    RAISE EXCEPTION 'Alguna ficha ya se dio de alta en Bejerman: revertir a mano.';
  END IF;
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_articulos b LEFT JOIN quote_items x ON x.id = b.fila_id WHERE b.tabla = 'quote_items' AND x.id IS NULL)
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_articulos b LEFT JOIN technical_intervention_items x ON x.id = b.fila_id WHERE b.tabla = 'technical_intervention_items' AND x.id IS NULL)
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_articulos b LEFT JOIN repuestos_movimientos x ON x.id = b.fila_id WHERE b.tabla = 'repuestos_movimientos' AND x.id IS NULL) THEN
    RAISE EXCEPTION 'Algún renglón movido ya no existe: revertir a mano.';
  END IF;
END
$$;

UPDATE quote_items x SET repuesto_id = (b.datos->>'repuesto_id')::int, repuesto_codigo = b.datos->>'repuesto_codigo'
  FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'quote_items' AND x.id = b.fila_id;
UPDATE technical_intervention_items x SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'technical_intervention_items' AND x.id = b.fila_id;
UPDATE repuestos_movimientos x SET repuesto_id = (b.datos->>'repuesto_id')::int
  FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'repuestos_movimientos' AND x.id = b.fila_id;
UPDATE repuestos_proveedores x SET repuesto_id = (b.datos->>'repuesto_id')::int, updated_at = (b.datos->>'updated_at')::timestamptz
  FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'repuestos_proveedores' AND x.id = b.fila_id;
UPDATE quotes x SET technical_snapshot = b.datos->'technical_snapshot'
  FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'quotes' AND x.id = b.fila_id;
UPDATE technical_interventions SET revision = revision + 1
 WHERE ingreso_id IN (SELECT fila_id FROM ops_bkp_20261119_articulos WHERE tabla = 'technical_interventions');
DELETE FROM repuestos_cambios WHERE nota LIKE '%Artículos en Bejerman 19/11/2026%';
-- Los códigos se restauran en dos pasos para no chocar entre sí.
UPDATE catalogo_repuestos c SET codigo = 'TMP-' || c.id
  FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'catalogo_repuestos' AND c.id = b.fila_id AND c.codigo <> b.datos->>'codigo';
UPDATE catalogo_repuestos c
   SET codigo = r.codigo, nombre = r.nombre, estado = r.estado, notas = r.notas, activo = r.activo, nro_parte = r.nro_parte,
       bejerman_codigo = r.bejerman_codigo, bejerman_descripcion = r.bejerman_descripcion,
       bejerman_controla_stock = r.bejerman_controla_stock, bejerman_controla_partida = r.bejerman_controla_partida,
       bejerman_factor_conversion = r.bejerman_factor_conversion, subrubro_codigo = r.subrubro_codigo,
       stock_on_hand = r.stock_on_hand, costo_moneda = r.costo_moneda, costo_usd = r.costo_usd, costo_neto = r.costo_neto,
       multiplicador = r.multiplicador, updated_at = r.updated_at
  FROM (SELECT (jsonb_populate_record(NULL::catalogo_repuestos, b.datos)).* FROM ops_bkp_20261119_articulos b WHERE b.tabla = 'catalogo_repuestos') r
 WHERE c.id = r.id;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM ops_bkp_20261119_articulos b JOIN catalogo_repuestos c ON c.id = b.fila_id
              WHERE b.tabla = 'catalogo_repuestos' AND (c.codigo <> b.datos->>'codigo' OR c.nombre <> b.datos->>'nombre'
                    OR c.activo <> (b.datos->>'activo')::boolean OR c.bejerman_codigo IS DISTINCT FROM b.datos->>'bejerman_codigo'))
     OR EXISTS (SELECT 1 FROM ops_bkp_20261119_articulos b JOIN quote_items x ON x.id = b.fila_id
              WHERE b.tabla = 'quote_items' AND (x.repuesto_id <> (b.datos->>'repuesto_id')::int OR x.repuesto_codigo IS DISTINCT FROM b.datos->>'repuesto_codigo')) THEN
    RAISE EXCEPTION 'Postcheck de la reversión: algo no volvió como estaba.';
  END IF;
END
$$;

DROP TABLE ops_bkp_20261119_articulos;
