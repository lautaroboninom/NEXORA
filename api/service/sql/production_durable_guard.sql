-- Barrera durable para componentes cuyo envío a Bejerman quedó en conciliación.
-- Debe combinarse con el lock de sesión y aplicarse antes de habilitar producción.
CREATE TABLE IF NOT EXISTS production_guard_epoch (
  id SMALLINT PRIMARY KEY CHECK (id = 1), revision BIGINT NOT NULL DEFAULT 0,
  CONSTRAINT uq_production_guard_epoch_revision UNIQUE (id, revision)
);
INSERT INTO production_guard_epoch(id) VALUES (1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS production_component_guards (
  repuesto_id INTEGER PRIMARY KEY, revision BIGINT NOT NULL DEFAULT 0,
  order_id BIGINT REFERENCES production_orders(id) ON DELETE RESTRICT,
  CONSTRAINT uq_production_guard_component_revision UNIQUE (repuesto_id, revision)
);
INSERT INTO production_component_guards(repuesto_id)
  SELECT id FROM catalogo_repuestos ON CONFLICT DO NOTHING;
CREATE INDEX IF NOT EXISTS idx_production_component_guards_order
  ON production_component_guards(order_id) WHERE order_id IS NOT NULL;

-- Key-share fuerza 40001 bajo REPEATABLE READ si la versión global cambió
-- después del snapshot, incluso si este todavía no ve los ítems del presupuesto.
CREATE OR REPLACE FUNCTION movivac_guard_epoch_check() RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  PERFORM revision FROM production_guard_epoch WHERE id=1 FOR KEY SHARE NOWAIT;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='Falta la barrera global de producción.'; END IF;
EXCEPTION WHEN lock_not_available OR serialization_failure THEN
  RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Hay una orden de producción en conciliación. Volvé a intentarlo.';
END $$;

-- Solo el reconciliador dueño de la orden y del lock de sesión puede tocar
-- sus repuestos mientras el marcador está activo. Las demás sesiones fallan.
CREATE OR REPLACE FUNCTION movivac_guard_component_check(p_id INTEGER) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_order BIGINT; v_owner TEXT; v_exclusive BOOLEAN;
BEGIN
  IF p_id IS NULL THEN RETURN; END IF;
  SELECT order_id INTO v_order FROM production_component_guards WHERE repuesto_id=p_id FOR KEY SHARE NOWAIT;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='Falta la barrera de un repuesto.'; END IF;
  IF v_order IS NULL THEN RETURN; END IF;
  v_owner := current_setting('nexora.production_guard_order_id', true);
  SELECT EXISTS(SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'
    AND classid=0 AND objid=726498302 AND objsubid=1 AND mode='ExclusiveLock' AND granted) INTO v_exclusive;
  IF NOT v_exclusive OR v_owner IS DISTINCT FROM v_order::text THEN
    RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Un repuesto está pendiente de conciliación de producción. Volvé a intentarlo.';
  END IF;
EXCEPTION WHEN lock_not_available OR serialization_failure THEN
  RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Un repuesto está siendo conciliado. Volvé a intentarlo.';
END $$;

CREATE OR REPLACE FUNCTION movivac_guard_components(p_ids INTEGER[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_id INTEGER;
BEGIN
  PERFORM movivac_guard_epoch_check();
  FOR v_id IN SELECT DISTINCT x FROM unnest(p_ids) AS x WHERE x IS NOT NULL ORDER BY x LOOP
    PERFORM movivac_guard_component_check(v_id);
  END LOOP;
END $$;

-- Ítems, catálogo y saldos identifican el repuesto de manera directa.
CREATE OR REPLACE FUNCTION movivac_guard_direct_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ids INTEGER[] := ARRAY[]::INTEGER[];
BEGIN
  IF TG_TABLE_NAME='catalogo_repuestos' THEN
    IF TG_OP='INSERT' THEN
      INSERT INTO production_component_guards(repuesto_id) VALUES(NEW.id) ON CONFLICT DO NOTHING;
    END IF;
    IF TG_OP IN ('UPDATE','DELETE') THEN ids:=array_append(ids,OLD.id); END IF;
    IF TG_OP IN ('UPDATE','INSERT') THEN ids:=array_append(ids,NEW.id); END IF;
  ELSE
    IF TG_OP IN ('UPDATE','DELETE') THEN ids:=array_append(ids,OLD.repuesto_id); END IF;
    IF TG_OP IN ('UPDATE','INSERT') THEN ids:=array_append(ids,NEW.repuesto_id); END IF;
  END IF;
  PERFORM movivac_guard_components(ids);
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;

-- Cambiar el estado o la última versión de una OS puede alterar reservas de
-- cualquiera de sus presupuestos, por eso se consideran todas sus versiones.
CREATE OR REPLACE FUNCTION movivac_guard_quote_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ingresos_ids INTEGER[] := ARRAY[]::INTEGER[]; ids INTEGER[];
BEGIN
  PERFORM movivac_guard_epoch_check();
  IF TG_OP IN ('UPDATE','DELETE') THEN ingresos_ids:=array_append(ingresos_ids,OLD.ingreso_id); END IF;
  IF TG_OP IN ('UPDATE','INSERT') THEN ingresos_ids:=array_append(ingresos_ids,NEW.ingreso_id); END IF;
  SELECT array_agg(DISTINCT qi.repuesto_id ORDER BY qi.repuesto_id) INTO ids
    FROM quotes q JOIN quote_items qi ON qi.quote_id=q.id
   WHERE q.ingreso_id=ANY(ingresos_ids) AND qi.repuesto_id IS NOT NULL;
  PERFORM movivac_guard_components(COALESCE(ids,ARRAY[]::INTEGER[]));
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION movivac_guard_ingreso_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ids INTEGER[]; target_id INTEGER;
BEGIN
  PERFORM movivac_guard_epoch_check();
  IF TG_OP='INSERT' THEN RETURN NEW; END IF;
  target_id:=OLD.id;
  SELECT array_agg(DISTINCT qi.repuesto_id ORDER BY qi.repuesto_id) INTO ids
    FROM quotes q JOIN quote_items qi ON qi.quote_id=q.id
   WHERE q.ingreso_id=target_id AND qi.repuesto_id IS NOT NULL;
  PERFORM movivac_guard_components(COALESCE(ids,ARRAY[]::INTEGER[]));
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;

-- Los movimientos pendientes conservan los ids dentro del JSON congelado.
CREATE OR REPLACE FUNCTION movivac_guard_operation_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE docs JSONB[] := ARRAY[]::JSONB[]; doc JSONB; item JSONB; ids INTEGER[] := ARRAY[]::INTEGER[]; raw TEXT;
BEGIN
  PERFORM movivac_guard_epoch_check();
  IF TG_OP IN ('UPDATE','DELETE') THEN docs:=array_append(docs,OLD.request_payload); END IF;
  IF TG_OP IN ('UPDATE','INSERT') THEN docs:=array_append(docs,NEW.request_payload); END IF;
  FOREACH doc IN ARRAY docs LOOP
    IF doc IS NULL OR doc->'items' IS NULL OR doc->'items'='null'::JSONB THEN CONTINUE; END IF;
    IF jsonb_typeof(doc->'items')<>'array' THEN RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='No se pueden identificar los repuestos del movimiento.'; END IF;
    FOR item IN SELECT value FROM jsonb_array_elements(doc->'items') LOOP
      raw:=NULLIF(item->>'repuesto_id','');
      IF raw IS NOT NULL THEN
        IF raw !~ '^[0-9]+$' THEN RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='El movimiento contiene un repuesto inválido.'; END IF;
        ids:=array_append(ids,raw::INTEGER);
      END IF;
    END LOOP;
  END LOOP;
  PERFORM movivac_guard_components(ids);
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION movivac_guard_order_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ids INTEGER[]; target_id BIGINT;
BEGIN
  PERFORM movivac_guard_epoch_check();
  IF TG_OP='INSERT' THEN RETURN NEW; END IF;
  target_id:=OLD.id;
  SELECT array_agg(DISTINCT repuesto_id ORDER BY repuesto_id) INTO ids
    FROM production_order_components WHERE order_id=target_id;
  PERFORM movivac_guard_components(COALESCE(ids,ARRAY[]::INTEGER[]));
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION movivac_guard_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM movivac_guard_epoch_check();
  IF EXISTS(SELECT 1 FROM production_component_guards WHERE order_id IS NOT NULL) THEN
    RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Hay órdenes de producción pendientes de conciliación.';
  END IF;
  RETURN NULL;
END $$;

DO $$
DECLARE t TEXT; f TEXT; cols TEXT;
BEGIN
  FOR t,f,cols IN SELECT * FROM (VALUES
    ('quote_items','movivac_guard_direct_row','id, quote_id, tipo, qty, repuesto_id, stock_deposito, stock_partida'),
    ('quotes','movivac_guard_quote_row','id, ingreso_id, estado, version_num'),
    ('ingresos','movivac_guard_ingreso_row','id, estado'),
    ('catalogo_repuestos','movivac_guard_direct_row','id, codigo, activo, tipo_articulo, bejerman_codigo, bejerman_controla_stock, bejerman_controla_partida, bejerman_factor_conversion'),
    ('repuestos_presupuesto_operaciones','movivac_guard_operation_row','id, tipo, estado, request_payload, response_payload'),
    ('repuestos_stock_bejerman','movivac_guard_direct_row','repuesto_id, company_key, deposito, partida, stock_real, stock_comprometido, stock_disponible'),
    ('repuestos_partidas_bejerman','movivac_guard_direct_row','repuesto_id, deposito, partida, fecha_vto_ingreso'),
    ('repuestos_stock_local','movivac_guard_direct_row','repuesto_id, deposito, cantidad'),
    ('production_orders','movivac_guard_order_row','id, status, deposit_code'),
    ('production_order_components','movivac_guard_direct_row','id, order_id, repuesto_id, codigo, requerido, controla_stock, controla_partida, factor_conversion')
  ) AS selected(tabla,funcion,columnas) LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS trg_movi_durable_row ON %I',t);
    EXECUTE format('DROP TRIGGER IF EXISTS trg_movi_durable_change ON %I',t);
    EXECUTE format('CREATE TRIGGER trg_movi_durable_change BEFORE INSERT OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION %I()',t,f);
    EXECUTE format('DROP TRIGGER IF EXISTS trg_movi_durable_update ON %I',t);
    EXECUTE format('CREATE TRIGGER trg_movi_durable_update BEFORE UPDATE OF %s ON %I FOR EACH ROW EXECUTE FUNCTION %I()',cols,t,f);
    EXECUTE format('DROP TRIGGER IF EXISTS trg_movi_durable_truncate ON %I',t);
    EXECUTE format('CREATE TRIGGER trg_movi_durable_truncate BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION movivac_guard_truncate()',t);
  END LOOP;
END $$;

-- Ejecutar en la misma transacción durable que marca la orden confirmando.
-- El lock de sesión exclusivo debe haberse adquirido antes de esta función.
CREATE OR REPLACE FUNCTION movivac_guard_mark(p_order BIGINT, p_ids INTEGER[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_id INTEGER; v_order BIGINT; v_ids INTEGER[]; v_actual INTEGER[]; v_exclusive BOOLEAN;
BEGIN
  SELECT EXISTS(SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'
    AND classid=0 AND objid=726498302 AND objsubid=1 AND mode='ExclusiveLock' AND granted) INTO v_exclusive;
  IF NOT v_exclusive THEN RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='Falta el lock de producción.'; END IF;
  IF NOT EXISTS(SELECT 1 FROM production_orders WHERE id=p_order AND status='reservada') OR
     EXISTS(SELECT 1 FROM production_order_components WHERE order_id=p_order AND controla_stock IS NULL) OR
     EXISTS(SELECT 1 FROM production_stock_documents WHERE order_id=p_order) THEN
    RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='La orden no se puede preparar o ya tiene comprobantes registrados.';
  END IF;
  SELECT array_agg(DISTINCT x ORDER BY x) INTO v_ids FROM unnest(p_ids) AS x WHERE x IS NOT NULL;
  SELECT array_agg(DISTINCT repuesto_id ORDER BY repuesto_id) INTO v_actual
    FROM production_order_components WHERE order_id=p_order AND controla_stock IS TRUE;
  IF COALESCE(v_ids,ARRAY[]::INTEGER[]) IS DISTINCT FROM COALESCE(v_actual,ARRAY[]::INTEGER[]) OR v_ids IS NULL THEN
    RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='Los repuestos no coinciden con la orden de producción.';
  END IF;
  PERFORM revision FROM production_guard_epoch WHERE id=1 FOR UPDATE NOWAIT;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='Falta la barrera global de producción.'; END IF;
  UPDATE production_guard_epoch SET revision=revision+1 WHERE id=1;
  FOREACH v_id IN ARRAY v_ids LOOP
    SELECT order_id INTO v_order FROM production_component_guards WHERE repuesto_id=v_id FOR UPDATE NOWAIT;
    IF NOT FOUND OR (v_order IS NOT NULL AND v_order<>p_order) THEN
      RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Un repuesto ya está pendiente de conciliación.';
    END IF;
    UPDATE production_component_guards SET revision=revision+1,order_id=p_order WHERE repuesto_id=v_id;
  END LOOP;
  PERFORM set_config('nexora.production_guard_order_id',p_order::text,true);
EXCEPTION WHEN lock_not_available OR serialization_failure THEN
  RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Hay cambios de stock o presupuestos en curso. Volvé a intentarlo.';
END $$;

-- La liberación se hace solo en la misma transacción que persiste la
-- conciliación documental completa. No invocar al recibir una excepción SDK.
-- Verifica nuevamente, dentro de PostgreSQL, las dos evidencias persistidas.
CREATE OR REPLACE FUNCTION movivac_document_verified(p_order BIGINT, p_kind TEXT) RETURNS BOOLEAN LANGUAGE plpgsql AS $$
DECLARE d RECORD; bad BOOLEAN; headers INTEGER; line_count INTEGER; unique_lines INTEGER;
BEGIN
  SELECT * INTO d FROM production_stock_documents WHERE order_id=p_order AND kind=p_kind;
  IF NOT FOUND OR d.state<>'confirmado' OR d.sent_at IS NULL OR d.confirmed_at IS NULL OR
     jsonb_typeof(d.request_payload) IS DISTINCT FROM 'array' OR
     jsonb_typeof(d.evidence_payload) IS DISTINCT FROM 'array' OR
     jsonb_typeof(d.stock_before) IS DISTINCT FROM 'array' OR
     jsonb_typeof(d.stock_after) IS DISTINCT FROM 'array' THEN RETURN FALSE; END IF;
  IF jsonb_array_length(d.request_payload)=0 OR jsonb_array_length(d.evidence_payload)=0 OR
     jsonb_array_length(d.stock_before)=0 OR jsonb_array_length(d.stock_after)=0 THEN RETURN FALSE; END IF;

  SELECT EXISTS(SELECT 1 FROM jsonb_array_elements(d.request_payload) AS x
    WHERE x->>'Comprobante_IdOrigen' IS DISTINCT FROM d.origin
       OR x->>'Comprobante_Tipo' IS DISTINCT FROM p_kind
       OR x->>'Comprobante_Numero' IS DISTINCT FROM d.document_number
       OR UPPER(BTRIM(COALESCE(x->>'Comprobante_CausaEmisión','')))<>'FAB'
       OR UPPER(BTRIM(COALESCE(x->>'Comprobante_ArtDeposito','')))<>'VAL'
       OR BTRIM(COALESCE(x->>'Comprobante_Art_CodGen',''))=''
       OR COALESCE(x->>'Comprobante_CantidadUM1','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'
       OR COALESCE(x->>'Comprobante_CantidadUM2','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$') INTO bad;
  IF bad THEN RETURN FALSE; END IF;
  SELECT EXISTS(SELECT 1 FROM jsonb_array_elements(d.request_payload) x
    WHERE (x->>'Comprobante_CantidadUM1')::NUMERIC<>(x->>'Comprobante_CantidadUM2')::NUMERIC
       OR (p_kind='SAL' AND (x->>'Comprobante_CantidadUM1')::NUMERIC>=0)
       OR (p_kind='ENT' AND (x->>'Comprobante_CantidadUM1')::NUMERIC<=0)) INTO bad;
  IF bad THEN RETURN FALSE; END IF;
  -- La evidencia también debe corresponder a la orden, no solo coincidir
  -- con un payload que podría contener otro artículo o una serie ajena.
  IF p_kind='SAL' THEN
    WITH expected AS (
      SELECT UPPER(BTRIM(codigo)) code, SUM(requerido) amount
        FROM production_order_components WHERE order_id=p_order AND controla_stock IS TRUE GROUP BY 1
    ), requested AS (
      SELECT UPPER(BTRIM(x->>'Comprobante_Art_CodGen')) code,
             -SUM((x->>'Comprobante_CantidadUM1')::NUMERIC) amount
        FROM jsonb_array_elements(d.request_payload) x GROUP BY 1
    ) SELECT EXISTS(SELECT 1 FROM expected FULL JOIN requested USING(code)
        WHERE expected.code IS NULL OR requested.code IS NULL OR expected.amount<>requested.amount) INTO bad;
    IF bad THEN RETURN FALSE; END IF;
  ELSIF p_kind='ENT' THEN
    IF jsonb_typeof(d.response_payload) IS DISTINCT FROM 'object' OR
       d.response_payload -> 'registrar_ficha_nexora' IS DISTINCT FROM 'false'::JSONB OR
       d.response_payload #>> '{valuacion,tipo}' IS DISTINCT FROM 'costo_cero_provisional' OR
       d.response_payload #>> '{valuacion,costo_unitario_moneda_local}' IS DISTINCT FROM '0.00' OR
       d.response_payload #>> '{valuacion,motivo}' IS DISTINCT FROM 'pendiente_calculo_costo_real_componentes' THEN RETURN FALSE; END IF;
    IF NOT EXISTS(SELECT 1 FROM production_orders o WHERE o.id=p_order
       AND o.product_code IN ('1101003','1101005')
       AND o.quantity=jsonb_array_length(d.request_payload)
       AND o.quantity=(SELECT COUNT(*) FROM production_finished_units u WHERE u.order_id=p_order)
       AND NOT EXISTS(SELECT 1 FROM production_finished_units u WHERE u.order_id=p_order
                      AND UPPER(BTRIM(u.product_code)) IS DISTINCT FROM UPPER(BTRIM(o.product_code)))) THEN RETURN FALSE; END IF;
    SELECT EXISTS(SELECT 1 FROM jsonb_array_elements(d.request_payload) x
       JOIN production_orders o ON o.id=p_order
       WHERE UPPER(BTRIM(x->>'Comprobante_Art_CodGen'))<>UPPER(BTRIM(o.product_code))
          OR (x->>'Comprobante_CantidadUM1')::NUMERIC<>1
          OR (x->>'Comprobante_CantidadUM2')::NUMERIC<>1
          OR COALESCE(x->>'Comprobante_PrecioTotalMonLocal','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'
          OR (x->>'Comprobante_PrecioTotalMonLocal')::NUMERIC<>0) INTO bad;
    IF bad THEN RETURN FALSE; END IF;
    IF EXISTS((SELECT BTRIM(serial) FROM production_finished_units WHERE order_id=p_order
               EXCEPT SELECT BTRIM(COALESCE(x->>'Comprobante_ArtPartida','')) FROM jsonb_array_elements(d.request_payload) x)
              UNION ALL
              (SELECT BTRIM(COALESCE(x->>'Comprobante_ArtPartida','')) FROM jsonb_array_elements(d.request_payload) x
               EXCEPT SELECT BTRIM(serial) FROM production_finished_units WHERE order_id=p_order)) OR
       (SELECT COUNT(DISTINCT BTRIM(COALESCE(x->>'Comprobante_ArtPartida',''))) FROM jsonb_array_elements(d.request_payload) x)
         <>jsonb_array_length(d.request_payload) THEN RETURN FALSE; END IF;
  ELSE
    RETURN FALSE;
  END IF;
  SELECT EXISTS(SELECT 1 FROM jsonb_array_elements(d.evidence_payload) AS x
    WHERE x->>'origin' IS DISTINCT FROM d.origin OR x->>'document_type' IS DISTINCT FROM p_kind
       OR BTRIM(COALESCE(x->>'document_number','')) IS DISTINCT FROM BTRIM(d.document_number)
       OR UPPER(BTRIM(COALESCE(x->>'circuit',''))) NOT IN ('STOCK','S')
       OR UPPER(BTRIM(COALESCE(x->>'cause','')))<>'FAB'
       OR UPPER(BTRIM(COALESCE(x->>'deposit_code','')))<>'VAL'
       OR BTRIM(COALESCE(x->>'article_code',''))=''
       OR BTRIM(COALESCE(x->>'remote_company',''))=''
       OR BTRIM(COALESCE(x->>'remote_document_id',''))=''
       OR BTRIM(COALESCE(x->>'remote_line_id',''))=''
       OR COALESCE(x->>'quantity','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'
       OR COALESCE(x->>'quantity_um2','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$') INTO bad;
  IF bad THEN RETURN FALSE; END IF;
  SELECT count(DISTINCT ROW(x->>'remote_company',COALESCE(x->>'remote_branch',''),x->>'remote_document_id')),
         count(*), count(DISTINCT x->>'remote_line_id')
    INTO headers,line_count,unique_lines FROM jsonb_array_elements(d.evidence_payload) AS x;
  IF headers<>1 OR line_count<>unique_lines THEN RETURN FALSE; END IF;
  SELECT EXISTS(SELECT 1 FROM (SELECT x FROM jsonb_array_elements(d.stock_before) x
                               UNION ALL SELECT x FROM jsonb_array_elements(d.stock_after) x) snapshots
    WHERE BTRIM(COALESCE(x->>'codigo',''))='' OR
          COALESCE(x->>'stock_real','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$' OR
          COALESCE(x->>'stock_real_um2','') !~ '^[+-]?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$') INTO bad;
  IF bad THEN RETURN FALSE; END IF;
  -- Los saldos deben ser únicos por artículo y partida; se cotejan todos los
  -- renglones y ambas unidades, sin aceptar faltantes ni duplicados.
  WITH p AS (
    SELECT UPPER(BTRIM(x->>'Comprobante_Art_CodGen')) code,
           BTRIM(COALESCE(x->>'Comprobante_ArtPartida','')) part,
           SUM((x->>'Comprobante_CantidadUM1')::NUMERIC) q1,
           SUM((x->>'Comprobante_CantidadUM2')::NUMERIC) q2
      FROM jsonb_array_elements(d.request_payload) x GROUP BY 1,2
  ), e AS (
    SELECT UPPER(BTRIM(x->>'article_code')) code, BTRIM(COALESCE(x->>'partida','')) part,
           SUM((x->>'quantity')::NUMERIC) q1, SUM((x->>'quantity_um2')::NUMERIC) q2
      FROM jsonb_array_elements(d.evidence_payload) x GROUP BY 1,2
  ), b AS (
    SELECT UPPER(BTRIM(x->>'codigo')) code, BTRIM(COALESCE(x->>'partida','')) part,
           MIN((x->>'stock_real')::NUMERIC) amount, MIN((x->>'stock_real_um2')::NUMERIC) amount_um2, COUNT(*) n
      FROM jsonb_array_elements(d.stock_before) x GROUP BY 1,2
  ), a AS (
    SELECT UPPER(BTRIM(x->>'codigo')) code, BTRIM(COALESCE(x->>'partida','')) part,
           MIN((x->>'stock_real')::NUMERIC) amount, MIN((x->>'stock_real_um2')::NUMERIC) amount_um2, COUNT(*) n
      FROM jsonb_array_elements(d.stock_after) x GROUP BY 1,2
  )
  SELECT EXISTS(SELECT 1 FROM p FULL JOIN e USING(code,part)
      FULL JOIN b USING(code,part) FULL JOIN a USING(code,part)
    WHERE p.code IS NULL OR e.code IS NULL OR b.code IS NULL OR a.code IS NULL
       OR b.n<>1 OR a.n<>1 OR b.amount<0 OR a.amount<0 OR b.amount_um2<0 OR a.amount_um2<0
       OR p.q1<>e.q1 OR p.q2<>e.q2 OR p.q1<>p.q2
       OR a.amount<>b.amount+p.q1 OR a.amount_um2<>b.amount_um2+p.q2
       OR (p_kind='SAL' AND p.q1>=0)
       OR (p_kind='ENT' AND p.q1<=0)) INTO bad;
  RETURN NOT bad;
EXCEPTION WHEN invalid_text_representation OR numeric_value_out_of_range THEN RETURN FALSE;
END $$;

CREATE OR REPLACE FUNCTION movivac_guard_release(p_order BIGINT) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_exclusive BOOLEAN; v_status TEXT;
BEGIN
  SELECT EXISTS(SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'
    AND classid=0 AND objid=726498302 AND objsubid=1 AND mode='ExclusiveLock' AND granted) INTO v_exclusive;
  IF NOT v_exclusive OR current_setting('nexora.production_guard_order_id',true) IS DISTINCT FROM p_order::text THEN
    RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='No se posee la barrera de esta orden.';
  END IF;
  SELECT status INTO v_status FROM production_orders WHERE id=p_order FOR UPDATE NOWAIT;
  -- Impide modificar o borrar las pruebas y series entre verificación y commit.
  -- El lock de la orden además impide insertar filas nuevas por sus FK.
  PERFORM 1 FROM production_stock_documents WHERE order_id=p_order FOR SHARE NOWAIT;
  PERFORM 1 FROM production_finished_units WHERE order_id=p_order FOR SHARE NOWAIT;
  IF v_status IS DISTINCT FROM 'confirmada' OR
     EXISTS((SELECT repuesto_id FROM production_order_components WHERE order_id=p_order AND controla_stock IS TRUE
             EXCEPT SELECT repuesto_id FROM production_component_guards WHERE order_id=p_order)
            UNION ALL
            (SELECT repuesto_id FROM production_component_guards WHERE order_id=p_order
             EXCEPT SELECT repuesto_id FROM production_order_components WHERE order_id=p_order AND controla_stock IS TRUE)) OR
     NOT movivac_document_verified(p_order, 'SAL') OR
     NOT movivac_document_verified(p_order, 'ENT') THEN
    RAISE EXCEPTION USING ERRCODE='NXP02', MESSAGE='La orden requiere evidencias verificadas de salida e ingreso antes de liberar los repuestos.';
  END IF;
  PERFORM revision FROM production_guard_epoch WHERE id=1 FOR UPDATE NOWAIT;
  UPDATE production_guard_epoch SET revision=revision+1 WHERE id=1;
  UPDATE production_component_guards SET revision=revision+1,order_id=NULL WHERE order_id=p_order;
EXCEPTION WHEN lock_not_available OR serialization_failure THEN
  RAISE EXCEPTION USING ERRCODE='NXP01', MESSAGE='Hay cambios de stock o presupuestos en curso. Volvé a intentarlo.';
END $$;
