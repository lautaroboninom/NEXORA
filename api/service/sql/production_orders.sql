-- Órdenes de producción MoviVac y reserva de componentes.
CREATE TABLE IF NOT EXISTS production_orders (
  id                         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  product_code               TEXT NOT NULL,
  version_code               TEXT NOT NULL,
  valve_variant_code         TEXT NULL,
  power_variant_code         TEXT NULL,
  quantity                   INTEGER NOT NULL CHECK (quantity > 0),
  company_key                TEXT NOT NULL DEFAULT 'SEPID' CHECK (company_key = 'SEPID'),
  deposit_code               TEXT NOT NULL DEFAULT 'VAL' CHECK (deposit_code = 'VAL'),
  status                     TEXT NOT NULL DEFAULT 'reservada'
                             CHECK (status IN ('reservada', 'confirmando', 'confirmada', 'anulada', 'requiere_revision')),
  comment                    TEXT NULL,
  created_by                 INTEGER NOT NULL REFERENCES users(id),
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  confirmed_at               TIMESTAMPTZ NULL,
  cancelled_at               TIMESTAMPTZ NULL,
  bejerman_document_number   TEXT NULL,
  bejerman_request           JSONB NOT NULL DEFAULT '{}'::jsonb,
  bejerman_response          JSONB NOT NULL DEFAULT '{}'::jsonb,
  bejerman_before            JSONB NOT NULL DEFAULT '{}'::jsonb,
  bejerman_error             TEXT NULL
);

CREATE INDEX IF NOT EXISTS idx_production_orders_status_created
  ON production_orders(status, created_at DESC);

CREATE TABLE IF NOT EXISTS production_order_components (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  order_id     BIGINT NOT NULL REFERENCES production_orders(id) ON DELETE CASCADE,
  repuesto_id  INTEGER NOT NULL REFERENCES catalogo_repuestos(id) ON DELETE RESTRICT,
  codigo       TEXT NOT NULL,
  nombre       TEXT NOT NULL,
  por_unidad   NUMERIC(14,2) NOT NULL CHECK (por_unidad > 0),
  requerido    NUMERIC(14,2) NOT NULL CHECK (requerido > 0),
  controla_stock BOOLEAN,
  controla_partida BOOLEAN,
  factor_conversion NUMERIC(18,6),
  CONSTRAINT uq_production_order_component_code UNIQUE (order_id, codigo)
);
-- Las columnas quedan nulas para registros anteriores: requieren revisión,
-- sin atribuirles controles del catálogo actual de forma silenciosa.
ALTER TABLE production_order_components ADD COLUMN IF NOT EXISTS controla_stock BOOLEAN;
ALTER TABLE production_order_components ADD COLUMN IF NOT EXISTS controla_partida BOOLEAN;
ALTER TABLE production_order_components ADD COLUMN IF NOT EXISTS factor_conversion NUMERIC(18,6);

CREATE INDEX IF NOT EXISTS idx_production_order_components_repuesto
  ON production_order_components(repuesto_id);

-- El saldo de catalogo_repuestos es un espejo de Bejerman VAL+SAR. Las reservas
-- se proyectan por depósito y se protegen en el emisor, no sobre ese espejo.
DROP TRIGGER IF EXISTS trg_production_guard_reserved_stock ON catalogo_repuestos;
DROP FUNCTION IF EXISTS production_guard_reserved_stock();

-- Cambios que afectan disponibilidad: transacciones simultáneas comparten el
-- lock. Una emisión de producción lo adquiere en exclusivo, sin espera, antes
-- del lock de stock y hasta conciliar el comprobante. Se falla sin esperar si
-- el lock no está disponible, incluso si la transacción ya tomó otras filas.
CREATE OR REPLACE FUNCTION movivac_guardar_reservas() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT pg_try_advisory_xact_lock_shared(726498302::bigint) THEN
    RAISE EXCEPTION USING ERRCODE = 'NXP01',
      MESSAGE = 'Se está conciliando una orden de producción. Volvé a intentarlo.';
  END IF;
  RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_movi_res_quote_items_cambio ON quote_items;
CREATE TRIGGER trg_movi_res_quote_items_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON quote_items
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_quote_items_actualizacion ON quote_items;
CREATE TRIGGER trg_movi_res_quote_items_actualizacion BEFORE UPDATE OF id, quote_id, tipo, qty, repuesto_id, stock_deposito, stock_partida ON quote_items
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_quotes_cambio ON quotes;
CREATE TRIGGER trg_movi_res_quotes_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON quotes
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_quotes_actualizacion ON quotes;
CREATE TRIGGER trg_movi_res_quotes_actualizacion BEFORE UPDATE OF id, ingreso_id, estado, version_num ON quotes
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_ingresos_cambio ON ingresos;
CREATE TRIGGER trg_movi_res_ingresos_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON ingresos
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_ingresos_actualizacion ON ingresos;
CREATE TRIGGER trg_movi_res_ingresos_actualizacion BEFORE UPDATE OF id, estado ON ingresos
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_catalogo_repuestos_cambio ON catalogo_repuestos;
CREATE TRIGGER trg_movi_res_catalogo_repuestos_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON catalogo_repuestos
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_catalogo_repuestos_actualizacion ON catalogo_repuestos;
CREATE TRIGGER trg_movi_res_catalogo_repuestos_actualizacion BEFORE UPDATE OF id, codigo, activo, tipo_articulo, bejerman_codigo, bejerman_controla_stock, bejerman_controla_partida, bejerman_factor_conversion ON catalogo_repuestos
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_repuestos_presupuesto_operaciones_cambio ON repuestos_presupuesto_operaciones;
CREATE TRIGGER trg_movi_res_repuestos_presupuesto_operaciones_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON repuestos_presupuesto_operaciones
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_repuestos_presupuesto_operaciones_actualizacion ON repuestos_presupuesto_operaciones;
CREATE TRIGGER trg_movi_res_repuestos_presupuesto_operaciones_actualizacion BEFORE UPDATE OF id, tipo, estado, request_payload, response_payload ON repuestos_presupuesto_operaciones
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_repuestos_stock_bejerman_cambio ON repuestos_stock_bejerman;
CREATE TRIGGER trg_movi_res_repuestos_stock_bejerman_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON repuestos_stock_bejerman
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_repuestos_stock_bejerman_actualizacion ON repuestos_stock_bejerman;
CREATE TRIGGER trg_movi_res_repuestos_stock_bejerman_actualizacion BEFORE UPDATE OF repuesto_id, company_key, deposito, partida, stock_real, stock_comprometido, stock_disponible ON repuestos_stock_bejerman
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_repuestos_partidas_bejerman_cambio ON repuestos_partidas_bejerman;
CREATE TRIGGER trg_movi_res_repuestos_partidas_bejerman_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON repuestos_partidas_bejerman
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_repuestos_partidas_bejerman_actualizacion ON repuestos_partidas_bejerman;
CREATE TRIGGER trg_movi_res_repuestos_partidas_bejerman_actualizacion BEFORE UPDATE OF repuesto_id, deposito, partida, fecha_vto_ingreso ON repuestos_partidas_bejerman
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_repuestos_stock_local_cambio ON repuestos_stock_local;
CREATE TRIGGER trg_movi_res_repuestos_stock_local_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON repuestos_stock_local
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_repuestos_stock_local_actualizacion ON repuestos_stock_local;
CREATE TRIGGER trg_movi_res_repuestos_stock_local_actualizacion BEFORE UPDATE OF repuesto_id, deposito, cantidad ON repuestos_stock_local
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_production_orders_cambio ON production_orders;
CREATE TRIGGER trg_movi_res_production_orders_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON production_orders
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_production_orders_actualizacion ON production_orders;
CREATE TRIGGER trg_movi_res_production_orders_actualizacion BEFORE UPDATE OF id, status, deposit_code ON production_orders
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();

DROP TRIGGER IF EXISTS trg_movi_res_production_order_components_cambio ON production_order_components;
CREATE TRIGGER trg_movi_res_production_order_components_cambio BEFORE INSERT OR DELETE OR TRUNCATE ON production_order_components
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
DROP TRIGGER IF EXISTS trg_movi_res_production_order_components_actualizacion ON production_order_components;
CREATE TRIGGER trg_movi_res_production_order_components_actualizacion BEFORE UPDATE OF id, order_id, repuesto_id, codigo, requerido, controla_stock, controla_partida, factor_conversion ON production_order_components
  FOR EACH STATEMENT EXECUTE FUNCTION movivac_guardar_reservas();
