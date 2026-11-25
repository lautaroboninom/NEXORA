-- Revierte camisas_compresor_20261119_aplicar.sql: las fichas vuelven a sus nombres, códigos, vínculos, costos,
-- equipos y notas del 19/11/2026; los renglones abiertos vuelven a sus fichas; se borran las tres fichas nuevas
-- (1514005, 1514006 y SP818, con su stock y sus compras devueltos a las fichas de antes) y los 15 registros de
-- repuestos_cambios. La «revision» de las cargas no se baja: un número más alto sólo obliga a recargar la pantalla.
-- Sólo revierte si las fichas siguen como las dejó el script y si nadie usó todavía las fichas nuevas; si no, aborta.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  nuevo record;
  fk record;
  usado boolean;
BEGIN
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Camisas de compresor 19/11/2026%') <> 15 THEN
    RAISE EXCEPTION 'No están los 15 registros del 19/11: no hay nada que revertir o ya se revirtió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3843 AND codigo = '1514002' AND nombre = 'Camisa para compresor LONGFIAN JAY-5 / JAY-10')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 3844 AND codigo = '1514003' AND nombre = 'Camisa para compresor LONGFIAN JAY-5Q / JAY-5AW')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 7900 AND codigo = '1510004' AND NOT activo)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9239 AND codigo = '1514007' AND nombre = 'Camisa para compresor KONSUNG KSOC-5')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8914 AND codigo = '1514004' AND nombre = 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW')
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9140 AND codigo = '1514017' AND bejerman_codigo IS NULL)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 8919 AND codigo = '1510009' AND bejerman_codigo IS NULL)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 156 AND codigo = '1514018' AND bejerman_codigo IS NULL)
     OR NOT EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id = 9312 AND costo_usd = 72.30 AND estado = 'Movi-vac | A-550') THEN
    RAISE EXCEPTION 'Alguna ficha cambió después del 19/11: revisar a mano antes de revertir.';
  END IF;

  FOR nuevo IN SELECT id, codigo FROM catalogo_repuestos WHERE codigo IN ('1514005','1514006','SP818') LOOP
    FOR fk IN
      SELECT c.conrelid::regclass AS tabla, a.attname AS columna
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
       WHERE c.contype = 'f' AND c.confrelid = 'catalogo_repuestos'::regclass
         AND c.conrelid NOT IN ('repuestos_cambios'::regclass, 'repuestos_stock_bejerman'::regclass,
                                'repuestos_compras_historial'::regclass, 'repuestos_partidas_bejerman'::regclass)
    LOOP
      EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE %I = $1)', fk.tabla, fk.columna) INTO usado USING nuevo.id;
      IF usado THEN
        RAISE EXCEPTION 'La ficha nueva % ya se usa en %.%: no se revierte.', nuevo.codigo, fk.tabla, fk.columna;
      END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = nuevo.id)
       OR EXISTS (SELECT 1 FROM technical_catalog_requests WHERE tipo = 'repuesto' AND resolved_catalog_id = nuevo.id) THEN
      RAISE EXCEPTION 'La ficha nueva % ya está en un presupuesto o una solicitud: no se revierte.', nuevo.codigo;
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o JOIN quotes q ON q.id = o.quote_id
              WHERE q.id IN (16060, 16116)) THEN
    RAISE EXCEPTION 'Los presupuestos 16060 o 16116 ya tienen operaciones de stock: revisar a mano.';
  END IF;
END
$$;

-- Stock y compras de Bejerman vuelven a las fichas de antes; se borran las fichas nuevas y el registro.
DELETE FROM repuestos_stock_bejerman WHERE repuesto_id IN (9140, 8919, 156);
DELETE FROM repuestos_partidas_bejerman WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1514005','1514006','SP818'));
UPDATE repuestos_stock_bejerman SET repuesto_id = 9140 WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514006');
UPDATE repuestos_stock_bejerman SET repuesto_id = 8919 WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514005');
UPDATE repuestos_stock_bejerman SET repuesto_id = 156 WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = 'SP818');
UPDATE repuestos_compras_historial SET repuesto_id = 9140 WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514006');
UPDATE repuestos_compras_historial SET repuesto_id = 8919 WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1514005');
UPDATE repuestos_compras_historial SET repuesto_id = 156 WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = 'SP818');
DELETE FROM repuestos_cambios WHERE nota LIKE '%Camisas de compresor 19/11/2026%';
DELETE FROM catalogo_repuestos WHERE codigo IN ('1514005','1514006','SP818') AND bejerman_codigo = codigo
   AND notas LIKE 'Ficha del artículo % de Bejerman, que hasta el 19/11/2026 %';

-- Fichas.
UPDATE catalogo_repuestos SET nombre = 'Cilindro para compresor LONGFIAN JAY-5', estado = NULL, notas = NULL, updated_at = NOW() WHERE id = 3843;
UPDATE catalogo_repuestos SET nombre = 'Cilindro para compresor LONGFIAN JAY-5AW', estado = NULL, notas = NULL, updated_at = NOW() WHERE id = 3844;
UPDATE catalogo_repuestos SET activo = TRUE, notas = NULL, updated_at = NOW() WHERE id = 7900;
UPDATE catalogo_repuestos SET costo_usd = NULL, costo_neto = 0, estado = NULL, updated_at = NOW() WHERE id = 9312;
UPDATE catalogo_repuestos SET nombre = 'COMPRESOR MOVIVAC - WA70DCB12V(CHINO)', estado = 'Movi-vac | A-550',
       costo_usd = 72.30, costo_neto = 109896.00, notas = NULL, updated_at = NOW() WHERE id = 9239;
UPDATE catalogo_repuestos SET estado = NULL, updated_at = NOW() WHERE id = 9251;
UPDATE catalogo_repuestos SET nombre = 'COMPRESOR COMPLETO LONGFIAN JAY-10', estado = 'Longfian | JAY-10', notas = NULL, updated_at = NOW() WHERE id = 8914;
UPDATE catalogo_repuestos
   SET codigo = '1514006', bejerman_codigo = '1514006', bejerman_descripcion = 'Labio sello de compresor KONSUNG KSOC-5',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, bejerman_factor_conversion = 1.000000,
       stock_on_hand = 0, notas = NULL, updated_at = NOW()
 WHERE id = 9140;
UPDATE catalogo_repuestos
   SET codigo = '1514005', bejerman_codigo = '1514005', bejerman_descripcion = 'Labio sello de compresor de 72 MM JAY-5',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, bejerman_factor_conversion = 1.000000,
       subrubro_codigo = '1514', stock_on_hand = 102, costo_usd = 17.00, costo_neto = 24820.00, notas = NULL, updated_at = NOW()
 WHERE id = 8919;
UPDATE catalogo_repuestos
   SET codigo = 'SP818', bejerman_codigo = 'SP818', bejerman_descripcion = 'Kit de caja de compresor G5',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, bejerman_factor_conversion = 1.000000,
       subrubro_codigo = '1408', estado = NULL, notas = NULL, updated_at = NOW()
 WHERE id = 156;
UPDATE catalogo_repuestos SET estado = NULL, updated_at = NOW() WHERE id IN (157, 158);

-- Renglones abiertos.
UPDATE technical_intervention_items SET repuesto_id = 7900
 WHERE id IN (114,315,330,370,384,394,405,421,428,451,558,613,631,716,765,775,790,799) AND repuesto_id IN (3843, 3844);
UPDATE technical_intervention_items SET repuesto_id = 9239 WHERE id = 933 AND repuesto_id = 9312;
UPDATE technical_intervention_items SET repuesto_id = 8914 WHERE id = 902 AND repuesto_id = 9251;
UPDATE quote_items SET repuesto_id = 9239, repuesto_codigo = '1514007' WHERE id = 4668 AND repuesto_id = 9312;
UPDATE quote_items SET repuesto_codigo = '1514006' WHERE id = 4897 AND repuesto_id = 9140;
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '9140'
                                         THEN e || jsonb_build_object('codigo', '1514006') ELSE e END ORDER BY o), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, o)))
 WHERE q.id = 16116 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';

SELECT id, codigo, bejerman_codigo, nombre, activo, costo_usd, stock_on_hand, replace(COALESCE(estado,''), E'\n', ' // ') AS equipos
  FROM catalogo_repuestos WHERE id IN (3843,3844,7900,8914,8919,9140,9239,156,157,158,9312,9251) ORDER BY id;
