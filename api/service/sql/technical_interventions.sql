-- El indicador de partida define si la identificación del repuesto instalado es obligatoria.
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_controla_partida BOOLEAN;

CREATE TABLE IF NOT EXISTS technical_work_catalog (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre TEXT NOT NULL CHECK (BTRIM(nombre) <> ''),
  activo BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_technical_work_name ON technical_work_catalog (LOWER(BTRIM(nombre)));
-- Precio de cada trabajo para cobrar por trabajos realizados; los repuestos se cobran aparte.
-- Reemplaza al precio final que cubría toda la reparación y conserva los importes cargados.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema()
             AND table_name='technical_work_catalog' AND column_name='precio_final') THEN
    ALTER TABLE technical_work_catalog RENAME COLUMN precio_final TO precio;
  END IF;
END $$;
ALTER TABLE technical_work_catalog ADD COLUMN IF NOT EXISTS precio NUMERIC(12,2) NULL;
-- Un precio en cero no es un precio: el trabajo queda sin precio y se completa en el presupuesto.
UPDATE technical_work_catalog SET precio=NULL WHERE precio=0;
ALTER TABLE technical_work_catalog DROP CONSTRAINT IF EXISTS technical_work_catalog_precio_final_check;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_technical_work_price') THEN
    ALTER TABLE technical_work_catalog ADD CONSTRAINT ck_technical_work_price CHECK (precio IS NULL OR precio > 0);
  END IF;
END $$;
-- Equipos donde se usó cada trabajo, una línea «Marca | Modelo» por equipo, como los repuestos.
ALTER TABLE technical_work_catalog ADD COLUMN IF NOT EXISTS equipos TEXT NOT NULL DEFAULT '';
INSERT INTO technical_work_catalog(nombre) VALUES
 ('Limpieza y desinfección interna y externa'), ('Revisión técnica') ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS technical_labor_rates (
  tipo_equipo TEXT PRIMARY KEY,
  primera_hora NUMERIC(12,2) NOT NULL CHECK (primera_hora >= 0),
  hora_adicional NUMERIC(12,2) NOT NULL CHECK (hora_adicional >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS technical_billing_config (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  diagnostico_limpieza NUMERIC(12,2) NULL CHECK (diagnostico_limpieza >= 0)
);
ALTER TABLE technical_labor_rates ADD COLUMN IF NOT EXISTS hora_desde_septima NUMERIC(12,2) NULL CHECK (hora_desde_septima >= 0);
ALTER TABLE technical_labor_rates ADD COLUMN IF NOT EXISTS marca TEXT NULL CHECK (marca IS NULL OR BTRIM(marca) <> '');
INSERT INTO technical_billing_config(id) VALUES (1) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS technical_interventions (
  ingreso_id INTEGER PRIMARY KEY REFERENCES ingresos(id) ON DELETE CASCADE,
  revision INTEGER NOT NULL DEFAULT 1,
  scope_revision INTEGER NOT NULL DEFAULT 1,
  submitted_revision INTEGER NULL,
  minutos_estimados INTEGER NOT NULL DEFAULT 0 CHECK (minutos_estimados BETWEEN 0 AND 525600),
  minutos_reales INTEGER NOT NULL DEFAULT 0 CHECK (minutos_reales BETWEEN 0 AND 525600),
  sin_falla BOOLEAN NOT NULL DEFAULT FALSE,
  observaciones TEXT NOT NULL DEFAULT '',
  submitted_at TIMESTAMPTZ NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_by INTEGER NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS technical_intervention_items (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id INTEGER NOT NULL REFERENCES technical_interventions(ingreso_id) ON DELETE CASCADE,
  tipo TEXT NOT NULL CHECK (tipo IN ('trabajo','repuesto')),
  trabajo_id INTEGER NULL REFERENCES technical_work_catalog(id),
  repuesto_id INTEGER NULL REFERENCES catalogo_repuestos(id),
  cantidad_prevista NUMERIC(10,2) NOT NULL CHECK (cantidad_prevista > 0),
  cantidad_realizada NUMERIC(10,2) NOT NULL DEFAULT 0 CHECK (cantidad_realizada >= 0),
  lote_numero_serie TEXT NOT NULL DEFAULT '',
  observaciones TEXT NOT NULL DEFAULT '',
  CHECK ((tipo='trabajo' AND trabajo_id IS NOT NULL AND repuesto_id IS NULL)
      OR (tipo='repuesto' AND repuesto_id IS NOT NULL AND trabajo_id IS NULL))
);
ALTER TABLE technical_intervention_items ADD COLUMN IF NOT EXISTS lote_numero_serie TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS idx_technical_items_ingreso ON technical_intervention_items(ingreso_id);
-- Lo que la migración desde los textos anteriores dejó para revisar; no se imprime en documentos.
ALTER TABLE technical_interventions ADD COLUMN IF NOT EXISTS notas_migracion TEXT NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS technical_catalog_requests (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id INTEGER NOT NULL REFERENCES technical_interventions(ingreso_id) ON DELETE CASCADE,
  tipo TEXT NOT NULL CHECK (tipo IN ('trabajo','repuesto')),
  nombre TEXT NOT NULL CHECK (BTRIM(nombre) <> ''),
  cantidad NUMERIC(10,2) NOT NULL DEFAULT 1 CHECK (cantidad > 0),
  observaciones TEXT NOT NULL DEFAULT '',
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente','aprobada','rechazada')),
  resolved_catalog_id INTEGER NULL,
  respuesta TEXT NOT NULL DEFAULT '',
  created_by INTEGER NOT NULL REFERENCES users(id),
  resolved_by INTEGER NULL REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  resolved_at TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS idx_technical_requests_ingreso ON technical_catalog_requests(ingreso_id,estado);
-- Unidad en que el técnico pide el repuesto: unidades o centímetros de largo.
ALTER TABLE technical_catalog_requests ADD COLUMN IF NOT EXISTS unidad TEXT NOT NULL DEFAULT 'unidad';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='chk_technical_catalog_requests_unidad'
                 AND conrelid='technical_catalog_requests'::regclass) THEN
    ALTER TABLE technical_catalog_requests ADD CONSTRAINT chk_technical_catalog_requests_unidad
      CHECK (unidad IN ('unidad','cm'));
  END IF;
END $$;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS technical_revision INTEGER NULL;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS technical_snapshot JSONB NULL;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS labor_snapshot JSONB NULL;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS supersedes_quote_id INTEGER NULL REFERENCES quotes(id);
CREATE TABLE IF NOT EXISTS technical_quote_documents (
  quote_id INTEGER PRIMARY KEY REFERENCES quotes(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  pdf BYTEA NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS stock_applied BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS technical_item_id INTEGER NULL;
-- Las columnas del precio final que cubría toda la reparación (technical_final_price y
-- precio_u_fuera_precio_final) las retira apply_technical_interventions_schema después de
-- convertir los borradores que las usaban.
CREATE UNIQUE INDEX IF NOT EXISTS uq_quote_technical_item ON quote_items(quote_id,technical_item_id)
  WHERE technical_item_id IS NOT NULL;

-- audit.log_row_change identifica los registros por su columna numérica id.
ALTER TABLE technical_interventions ADD COLUMN IF NOT EXISTS id INTEGER GENERATED ALWAYS AS IDENTITY UNIQUE;
ALTER TABLE technical_labor_rates ADD COLUMN IF NOT EXISTS id INTEGER GENERATED ALWAYS AS IDENTITY UNIQUE;

-- Tarifas por alcance: tipo de equipo, marca (en todos sus tipos o en uno), modelo y
-- variante. Al presupuestar gana la más específica que coincide con el equipo.
ALTER TABLE technical_labor_rates ADD COLUMN IF NOT EXISTS modelo_id INTEGER NULL REFERENCES models(id) ON DELETE CASCADE;
ALTER TABLE technical_labor_rates ADD COLUMN IF NOT EXISTS variante TEXT NULL CHECK (variante IS NULL OR BTRIM(variante) <> '');
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=ANY(c.conkey)
             WHERE c.conrelid='technical_labor_rates'::regclass AND c.contype='p' AND a.attname='tipo_equipo') THEN
    ALTER TABLE technical_labor_rates DROP CONSTRAINT technical_labor_rates_pkey;
    ALTER TABLE technical_labor_rates ALTER COLUMN tipo_equipo DROP NOT NULL;
    -- Hasta acá una tarifa de marca valía para todos los tipos de la marca y su tipo era solo la clave.
    UPDATE technical_labor_rates SET tipo_equipo=NULL WHERE marca IS NOT NULL;
    ALTER TABLE technical_labor_rates ADD CONSTRAINT technical_labor_rates_pkey PRIMARY KEY (id);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_technical_labor_scope') THEN
    ALTER TABLE technical_labor_rates ADD CONSTRAINT ck_technical_labor_scope CHECK (
      (modelo_id IS NULL AND variante IS NULL AND (tipo_equipo IS NOT NULL OR marca IS NOT NULL))
      OR (modelo_id IS NOT NULL AND tipo_equipo IS NULL AND marca IS NULL));
  END IF;
END $$;
DROP INDEX IF EXISTS uq_technical_labor_brand;
CREATE UNIQUE INDEX IF NOT EXISTS uq_technical_labor_scope ON technical_labor_rates
  (COALESCE(tipo_equipo,''),COALESCE(LOWER(BTRIM(marca)),''),COALESCE(modelo_id,0),COALESCE(LOWER(BTRIM(variante)),''));

-- Auditar tiempos, alcance, altas y tarifas con el mismo mecanismo que el resto de NEXORA.
DO $$ DECLARE tabla TEXT; BEGIN
 IF to_regprocedure('audit.log_row_change()') IS NOT NULL THEN
  FOREACH tabla IN ARRAY ARRAY['technical_interventions','technical_intervention_items',
     'technical_work_catalog','technical_labor_rates','technical_billing_config','technical_catalog_requests'] LOOP
   IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_' || tabla) THEN
    EXECUTE format('CREATE TRIGGER %I AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION audit.log_row_change()', 'trg_audit_' || tabla, tabla);
   END IF;
  END LOOP;
 END IF;
END $$;

-- Seed de negocio versionado: se aplica también al actualizar una base existente.
-- No incluye usuarios, órdenes, stock ni otros datos de demostración.
CREATE TABLE IF NOT EXISTS technical_data_seeds (
  nombre TEXT PRIMARY KEY,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
DO $$ BEGIN
  PERFORM pg_advisory_xact_lock(7162026101601);
  IF EXISTS (SELECT 1 FROM technical_data_seeds WHERE nombre='technical_pricing_20261016_v1') THEN
    RETURN;
  END IF;

  -- Valores impresos aumentados una sola vez en un 34 % y redondeados a centavos.
  -- Los alias conservan las denominaciones existentes del catálogo de equipos.
  -- La tarifa de Inogen vale para todos los tipos de equipo de la marca.
  INSERT INTO technical_labor_rates(tipo_equipo,marca,primera_hora,hora_adicional,hora_desde_septima)
  SELECT CASE WHEN rates.marca IS NULL THEN LOWER(item.nombre) END,rates.marca,rates.primera,rates.adicional,rates.septima
  FROM (VALUES
    (24909.21,10073.57,6959.92,NULL::TEXT,ARRAY['Aspirador','Aspirador a baterías']),
    (29539.39,11428.93,9670.63,NULL::TEXT,ARRAY['Bomba de alimentación','Bomba de alimentacion','Bomba de aspiración de drenaje','Bomba de aspiracion de drenaje','Bomba de infusión','Cabezales de bomba']),
    (38829.06,16336.92,12067.05,NULL::TEXT,ARRAY['BPAP','Auto BPAP','BPAP c/AVAPS','BPAP c/BIFLEX','BPAP c/frec.','BPAP c/humidificador']),
    (30770.19,12067.05,10210.57,NULL::TEXT,ARRAY['Concentrador de oxígeno','Concentrador portátil de oxígeno']),
    (30770.19,12067.05,10210.57,NULL::TEXT,ARRAY['CPAP','Auto CPAP','CPAP c/CFLEX','CPAP c/humidif']),
    (29539.39,11428.93,9670.63,NULL::TEXT,ARRAY['Calentador humidificador']),
    (38829.06,16336.92,12067.05,NULL::TEXT,ARRAY['Incubadora','Incubadora de transporte','Grupo motor de incubadora']),
    (38829.06,16336.92,12067.05,NULL::TEXT,ARRAY['Monitor auxiliar','Monitor de apnea','Monitor de presión no invasivo','Monitor multiparamétrico','Central de monitoreo']),
    (38829.06,16336.92,12067.05,NULL::TEXT,ARRAY['Oxímetro de pulso','Oxímetro de pulso c/curva']),
    (47903.06,19165.60,14368.73,NULL::TEXT,ARRAY['Respirador']),
    (80711.44,40355.72,32284.58,'Inogen'::TEXT,ARRAY['Inogen'])
  ) AS rates(primera,adicional,septima,marca,aliases)
  CROSS JOIN LATERAL UNNEST(rates.aliases) AS item(nombre)
  ON CONFLICT DO NOTHING;

  -- Precios de trabajos confirmados, sin el aumento de la tabla de horas.
  -- Una configuración monetaria existente tiene prioridad sobre este valor inicial.
  INSERT INTO technical_work_catalog(nombre,precio) VALUES
    ('Polywatch: cambio de cánula nasal',35000.00),
    ('Polywatch: cambio de pila',30000.00),
    ('Polywatch: cambio de pila y actualización de software',40000.00),
    ('Reparación de compresores en general',140000.00)
  ON CONFLICT (LOWER(BTRIM(nombre))) DO UPDATE
    SET precio=EXCLUDED.precio
    WHERE technical_work_catalog.precio IS NULL;

  INSERT INTO technical_data_seeds(nombre) VALUES ('technical_pricing_20261016_v1');
END $$;
