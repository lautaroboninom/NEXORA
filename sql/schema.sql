-- schema/postgres.sql
-- Esquema consolidado para PostgreSQL (12+)
-- Unifica DDL, índices, vistas y triggers necesarios para la app.
-- Objetivo: base prolija y mínima sin parches adicionales.
-- Permisos individuales y último acceso: prepare_production_schema ejecuta
-- apply_user_permissions_schema y apply_users_admin_schema también al actualizar.
-- Las definiciones de users y user_permission_overrides de este archivo son
-- la referencia para instalaciones nuevas y deben conservar paridad con ambos apply.
-- Configuración externa Bejerman (08/09/2026): copia NS x cliente SEP -> SEPP.
-- Aplicación: python scripts/apply_ns_cliente_sepp.py --apply.
-- SQL: sql/ops/copy_ns_cliente_sep_sepp_20260908.sql. Sólo datos de configuración
-- en manager; no agrega ni cambia objetos del esquema PostgreSQL o SQL Server.

SET TIME ZONE 'America/Argentina/Buenos_Aires';
CREATE EXTENSION IF NOT EXISTS citext;

-- =============================
-- Tipos enumerados (dominios)
-- =============================
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ticket_state') THEN
    -- `derivado` se conserva sólo por compatibilidad con el historial. Las nuevas
    -- operaciones representan la condición de derivado en `equipos_derivados`.
    CREATE TYPE ticket_state AS ENUM (
      'ingresado','diagnosticado','presupuestado','reparar','controlado_sin_defecto','no_se_repara','reparado','entregado','baja','derivado','liberado','alquilado','vendido_pendiente_entrega','vendido_entregado'
    );
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'motivo_ingreso') THEN
    CREATE TYPE motivo_ingreso AS ENUM (
      'reparación','service preventivo','baja alquiler','reparación alquiler','urgente control','devolución demo','cotización de equipo','Revisión Técnica','otros'
    );
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'disposicion_type') THEN
    CREATE TYPE disposicion_type AS ENUM ('normal','para_repuesto');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'quote_estado') THEN
    CREATE TYPE quote_estado AS ENUM ('pendiente','emitido','aprobado','rechazado','presupuestado','no_aplica','anulado','sustituido');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'quote_item_tipo') THEN
    CREATE TYPE quote_item_tipo AS ENUM ('repuesto','mano_obra','servicio');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'deriv_estado') THEN
    CREATE TYPE deriv_estado AS ENUM ('derivado','en_servicio','devuelto','entregado_cliente');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'preventivo_scope_type') THEN
    CREATE TYPE preventivo_scope_type AS ENUM ('device','customer');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'preventivo_period_unit') THEN
    CREATE TYPE preventivo_period_unit AS ENUM ('dias','meses','anios');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'preventivo_revision_state') THEN
    CREATE TYPE preventivo_revision_state AS ENUM ('borrador','cerrada','cancelada');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'preventivo_item_state') THEN
    CREATE TYPE preventivo_item_state AS ENUM ('pendiente','ok','retirado','no_controlado');
  END IF;
END $$;

-- 2026-09-09: corrección externa de datos, sin DDL de PostgreSQL ni del ERP.
-- SBDASEP.SegDetV: sólo sdvstp_Partida en los renglones 111088, 110836 y 110843.
-- Aplicación y reversión guardadas: scripts/apply_ns_historicos_20260909.py.
-- Respaldo: docs/reportes/ns_historico_cinco_casos_antes_20260909.json.
-- Aclaración posterior del usuario: NATIVA usa MZJ2P, no MZJP.
-- Segunda etapa: scripts/apply_ns_nativa_prefijo_20260909.py; modifica sólo
-- partidas comerciales 46171, 110836, 85357, 110843, 47953 y 95207.
-- Respaldo: docs/reportes/ns_historico_nativa_prefijo_antes_20260909.json.

-- Agregar motivo de revisión técnica en bases ya existentes.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'motivo_ingreso') THEN
    IF NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'motivo_ingreso'
         AND e.enumlabel = 'Revisión Técnica'
    ) THEN
      ALTER TYPE motivo_ingreso ADD VALUE 'Revisión Técnica';
    END IF;
  END IF;
END $$;

-- Estado final de reparación: no se repara.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ticket_state') THEN
    IF NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'ticket_state'
         AND e.enumlabel = 'no_se_repara'
    ) THEN
      ALTER TYPE ticket_state ADD VALUE 'no_se_repara' AFTER 'controlado_sin_defecto';
    END IF;
  END IF;
END $$;

-- Estados de venta de equipos propios MG.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ticket_state') THEN
    IF NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'ticket_state'
         AND e.enumlabel = 'vendido_pendiente_entrega'
    ) THEN
      ALTER TYPE ticket_state ADD VALUE 'vendido_pendiente_entrega' AFTER 'alquilado';
    END IF;

    IF NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'ticket_state'
         AND e.enumlabel = 'vendido_entregado'
    ) THEN
      ALTER TYPE ticket_state ADD VALUE 'vendido_entregado' AFTER 'vendido_pendiente_entrega';
    END IF;
  END IF;
END $$;

-- Presupuesto anulado: la versión anulada queda como histórica y se genera una versión nueva.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'quote_estado') THEN
    IF NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'quote_estado'
         AND e.enumlabel = 'anulado'
    ) THEN
      ALTER TYPE quote_estado ADD VALUE 'anulado';
    END IF;
  END IF;
END $$;

-- Presupuesto sustituido: la versión aprobada o emitida que reemplaza una ampliación de la carga técnica.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'quote_estado') THEN
    IF NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'quote_estado'
         AND e.enumlabel = 'sustituido'
    ) THEN
      ALTER TYPE quote_estado ADD VALUE 'sustituido';
    END IF;
  END IF;
END $$;

-- Corrección idempotente para bases existentes creadas con etiquetas de enum mal codificadas.
DO $$
DECLARE
  bad_reparacion TEXT := convert_from(decode('7265706172616369c383c2b36e', 'hex'), 'UTF8');
  bad_reparacion_alquiler TEXT := convert_from(decode('7265706172616369c383c2b36e20616c7175696c6572', 'hex'), 'UTF8');
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'motivo_ingreso') THEN
    IF EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'motivo_ingreso'
         AND e.enumlabel = bad_reparacion
    ) AND NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'motivo_ingreso'
         AND e.enumlabel = 'reparación'
    ) THEN
      EXECUTE format('ALTER TYPE motivo_ingreso RENAME VALUE %L TO %L', bad_reparacion, 'reparación');
    END IF;

    IF EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'motivo_ingreso'
         AND e.enumlabel = bad_reparacion_alquiler
    ) AND NOT EXISTS (
      SELECT 1
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
       WHERE t.typname = 'motivo_ingreso'
         AND e.enumlabel = 'reparación alquiler'
    ) THEN
      EXECUTE format('ALTER TYPE motivo_ingreso RENAME VALUE %L TO %L', bad_reparacion_alquiler, 'reparación alquiler');
    END IF;
  END IF;
END $$;

-- =============================
-- Funciones utilitarias / triggers
-- =============================
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at := CURRENT_TIMESTAMP;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION audit_log_no_update()
RETURNS TRIGGER AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION sync_quote_with_ingreso()
RETURNS TRIGGER AS $$
DECLARE
  v_ingreso_id INTEGER;
  v_cur_estado ticket_state;
  v_quote_estado quote_estado := 'pendiente'::quote_estado;
  v_permite_reparacion BOOLEAN := TRUE;
  v_motivo TEXT := '';
BEGIN
  IF TG_OP = 'DELETE' THEN
    v_ingreso_id := OLD.ingreso_id;
  ELSE
    v_ingreso_id := NEW.ingreso_id;
  END IF;
  SELECT
    estado,
    COALESCE(permite_reparacion, TRUE),
    COALESCE(CAST(motivo AS TEXT), '')
  INTO v_cur_estado, v_permite_reparacion, v_motivo
  FROM ingresos
  WHERE id = v_ingreso_id;

  SELECT q.estado
  INTO v_quote_estado
  FROM quotes q
  WHERE q.ingreso_id = v_ingreso_id
  ORDER BY COALESCE(q.version_num, 1) DESC, q.id DESC
  LIMIT 1;

  v_quote_estado := COALESCE(v_quote_estado, 'pendiente'::quote_estado);
  UPDATE ingresos
     SET presupuesto_estado = (
            CASE v_quote_estado
              WHEN 'emitido' THEN 'presupuestado'::quote_estado
              WHEN 'presupuestado' THEN 'presupuestado'::quote_estado
              WHEN 'aprobado' THEN 'aprobado'::quote_estado
              WHEN 'rechazado' THEN 'rechazado'::quote_estado
              WHEN 'no_aplica' THEN 'no_aplica'::quote_estado
              ELSE 'pendiente'::quote_estado
            END
         ),
         estado = (
            CASE
              WHEN v_quote_estado = 'aprobado'
                   AND v_cur_estado IN ('ingresado','diagnosticado','presupuestado')
                   AND NOT (
                     LOWER(v_motivo) IN ('cotización de equipo', 'cotizacion de equipo')
                     AND NOT COALESCE(v_permite_reparacion, TRUE)
                   )
              THEN 'reparar'::ticket_state
              ELSE v_cur_estado
            END
         )
   WHERE id = v_ingreso_id;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- =============================
-- Tablas base
-- =============================
CREATE TABLE IF NOT EXISTS users (
  id               INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre           TEXT        NOT NULL,
  email            CITEXT NOT NULL UNIQUE,
  hash_pw          TEXT,
  rol              TEXT NOT NULL,
  activo           BOOLEAN     NOT NULL DEFAULT TRUE,
  bejerman_workstation TEXT NULL,
  bejerman_credentials_prompt_dismissed BOOLEAN NOT NULL DEFAULT FALSE,
  last_login_at    TIMESTAMPTZ NULL,
  last_login_ip    INET NULL,
  last_login_user_agent TEXT NULL,
  creado_en        TIMESTAMPTZ   NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE users ADD COLUMN IF NOT EXISTS bejerman_workstation TEXT NULL;
ALTER TABLE users
  ADD COLUMN IF NOT EXISTS bejerman_credentials_prompt_dismissed
    BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_ip INET NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_user_agent TEXT NULL;

CREATE TABLE IF NOT EXISTS user_bejerman_credentials (
  user_id             INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  bejerman_username   TEXT NOT NULL,
  encrypted_password  TEXT NOT NULL,
  is_valid            BOOLEAN NOT NULL DEFAULT FALSE,
  validated_at        TIMESTAMPTZ NULL,
  last_error          TEXT NULL,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_user_bejerman_credentials_username
    CHECK (NULLIF(TRIM(bejerman_username), '') IS NOT NULL),
  CONSTRAINT chk_user_bejerman_credentials_password
    CHECK (NULLIF(TRIM(encrypted_password), '') IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS user_permission_overrides (
  id               INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  permission_code  TEXT    NOT NULL,
  effect           TEXT    NOT NULL,
  updated_by       INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_user_permission_overrides UNIQUE (user_id, permission_code),
  CONSTRAINT chk_user_permission_effect CHECK (effect IN ('allow','deny'))
);

CREATE INDEX IF NOT EXISTS idx_user_permission_overrides_user_id
  ON user_permission_overrides(user_id);
CREATE INDEX IF NOT EXISTS idx_user_permission_overrides_permission_code
  ON user_permission_overrides(permission_code);
CREATE OR REPLACE FUNCTION trg_set_updated_at_user_permission_overrides()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at := NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS set_updated_at_user_permission_overrides ON user_permission_overrides;
CREATE TRIGGER set_updated_at_user_permission_overrides
BEFORE UPDATE ON user_permission_overrides
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at_user_permission_overrides();

CREATE TABLE IF NOT EXISTS marcas (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre      TEXT NOT NULL,
  tecnico_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT uq_marcas_nombre UNIQUE (nombre)
);

-- Un modelo se identifica por marca + nombre + tipo de equipo. Dos equipos distintos
-- pueden compartir el nombre de modelo (ej. el CPAP "DM26" y el calentador humidificador
-- "DM26" que va con él): son cosas diferentes y conviven como filas separadas.
-- La unicidad real la impone uq_models_marca_nombre_tipo_ci (más abajo).
CREATE TABLE IF NOT EXISTS models (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  marca_id    INTEGER NOT NULL REFERENCES marcas(id) ON DELETE RESTRICT,
  nombre      TEXT NOT NULL,
  tecnico_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  tipo_equipo TEXT NULL,
  variante    TEXT NULL
);

CREATE TABLE IF NOT EXISTS locations (
  id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre  TEXT NOT NULL UNIQUE
);

-- Seed mínimo indispensable
INSERT INTO locations(nombre) VALUES
  ('Taller'),
  ('Sarmiento'),
  ('Estantería de Alquiler'),
  ('Sepid'),
  ('-')
ON CONFLICT DO NOTHING;

-- Consolidación de aliases históricos de ubicaciones (ej. Depósito SEPID -> Sepid)
DO $$
DECLARE
  v_id_sepid INTEGER;
  r RECORD;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM locations WHERE nombre = 'Sepid') THEN
    SELECT id INTO v_id_sepid
      FROM locations
     WHERE LOWER(TRIM(nombre)) IN (
       'deposito sepid', 'depósito sepid', 'deposito sepid s.a.', 'depósito sepid s.a.',
       'deposito sepid sa', 'depósito sepid sa', 'sepid s.a.', 'sepid sa',
       'deposito sepid (val)', 'depósito sepid (val)', 'deposito sepid val', 'depósito sepid val',
       'sepid (val)', 'sepid val',
       'deposito central', 'depósito central', 'deposito central sepid', 'depósito central sepid',
       'valdenegro', 'deposito valdenegro', 'depósito valdenegro', 'valdenegro 4578'
     )
     ORDER BY id
     LIMIT 1;

    IF v_id_sepid IS NOT NULL THEN
      UPDATE locations SET nombre = 'Sepid' WHERE id = v_id_sepid;
    ELSE
      INSERT INTO locations(nombre) VALUES ('Sepid') ON CONFLICT (nombre) DO NOTHING;
    END IF;
  END IF;

  SELECT id INTO v_id_sepid FROM locations WHERE nombre = 'Sepid' LIMIT 1;

  IF v_id_sepid IS NOT NULL THEN
    FOR r IN
      SELECT id, nombre
        FROM locations
       WHERE id <> v_id_sepid
         AND LOWER(TRIM(nombre)) IN (
           'deposito sepid', 'depósito sepid', 'deposito sepid s.a.', 'depósito sepid s.a.',
           'deposito sepid sa', 'depósito sepid sa', 'sepid s.a.', 'sepid sa',
           'deposito sepid (val)', 'depósito sepid (val)', 'deposito sepid val', 'depósito sepid val',
           'sepid (val)', 'sepid val',
           'deposito central', 'depósito central', 'deposito central sepid', 'depósito central sepid',
           'valdenegro', 'deposito valdenegro', 'depósito valdenegro', 'valdenegro 4578'
         )
    LOOP
      UPDATE ingresos SET ubicacion_id = v_id_sepid WHERE ubicacion_id = r.id;
      UPDATE devices SET ubicacion_id = v_id_sepid WHERE ubicacion_id = r.id;
      DELETE FROM locations WHERE id = r.id;
    END LOOP;
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS customers (
  id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  cod_empresa   TEXT,
  alias_interno TEXT,
  razon_social  TEXT NOT NULL,
  cuit          TEXT,
  contacto      TEXT,
  telefono      TEXT,
  telefono_2    TEXT,
  email         TEXT,
  bejerman_cod_empresa    TEXT,
  bejerman_company_key    TEXT,
  bejerman_nombre_fantasia TEXT,
  bejerman_tipo_documento  TEXT,
  bejerman_domicilio       TEXT,
  bejerman_localidad       TEXT,
  bejerman_provincia       TEXT,
  bejerman_codigo_postal   TEXT,
  bejerman_pais            TEXT,
  bejerman_condicion_iva   TEXT,
  bejerman_numero_iibb     TEXT,
  bejerman_condicion_venta TEXT,
  bejerman_vendedor        TEXT,
  bejerman_lista_precio    TEXT,
  bejerman_contacto        TEXT,
  bejerman_telefono        TEXT,
  bejerman_telefono_2      TEXT,
  bejerman_email           TEXT,
  bejerman_synced_at       TIMESTAMPTZ,
  bejerman_raw             JSONB NOT NULL DEFAULT '{}'::jsonb
);

ALTER TABLE customers ADD COLUMN IF NOT EXISTS bejerman_cod_empresa TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS bejerman_company_key TEXT;
CREATE INDEX IF NOT EXISTS ix_customers_bejerman_condicion_iva
  ON customers(bejerman_condicion_iva);
CREATE INDEX IF NOT EXISTS ix_customers_bejerman_synced_at
  ON customers(bejerman_synced_at);
CREATE INDEX IF NOT EXISTS ix_customers_bejerman_code_company
  ON customers(bejerman_company_key, bejerman_cod_empresa);
CREATE UNIQUE INDEX IF NOT EXISTS ux_customers_alias_interno_ci
  ON customers (LOWER(BTRIM(alias_interno)))
  WHERE alias_interno IS NOT NULL
    AND BTRIM(alias_interno) <> '';

-- Códigos de Bejerman de clientes que se unificaron en otro. Bejerman puede tener dos
-- fichas del mismo cliente (p. ej. `ALC` y `ALCLA`): el código del cliente borrado queda
-- apuntando al que se conservó, y la sincronización no vuelve a crear el duplicado.
CREATE TABLE IF NOT EXISTS customer_bejerman_absorbed_codes (
  id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  customer_id         INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  company_key         TEXT NOT NULL DEFAULT '',
  cod_empresa         TEXT NOT NULL,
  source_customer_id  INTEGER NULL,
  source_razon_social TEXT NULL,
  created_by          INTEGER NULL,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_bejerman_absorbed_codes
  ON customer_bejerman_absorbed_codes(company_key, cod_empresa);
CREATE INDEX IF NOT EXISTS ix_customer_bejerman_absorbed_codes_customer
  ON customer_bejerman_absorbed_codes(customer_id);

-- Seed minimo para flujos de equipos particulares
INSERT INTO customers(cod_empresa, razon_social)
SELECT NULL, 'Particular'
WHERE NOT EXISTS (
  SELECT 1 FROM customers WHERE LOWER(razon_social) = 'particular'
);

-- TODO agregar etiq_garantia_ok a NuevoIgreso
CREATE TABLE IF NOT EXISTS devices (
  id               INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  customer_id      INTEGER  NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
  marca_id         INTEGER  NULL REFERENCES marcas(id) ON DELETE SET NULL,
  model_id         INTEGER  NULL REFERENCES models(id) ON DELETE SET NULL,
  numero_serie     TEXT,
  numero_interno   TEXT,    -- MG|NM|NV|CE #### (normalizado)
  mg_estado        TEXT NOT NULL DEFAULT 'activo' CHECK (mg_estado IN ('activo','inactivo_venta')),
  mg_inactivo_desde TIMESTAMPTZ,
  mg_venta_fecha   TIMESTAMPTZ,
  mg_venta_factura_numero TEXT,
  mg_venta_remito_numero TEXT,
  mg_venta_observaciones TEXT,
  mg_venta_usuario_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  mg_venta_customer_id INTEGER NULL REFERENCES customers(id) ON DELETE SET NULL,
  mg_venta_numero_alternativo TEXT,
  tipo_equipo      TEXT,
  variante         TEXT,
  garantia_vence   DATE,
  ubicacion_id     INTEGER NULL REFERENCES locations(id) ON DELETE SET NULL,
  propietario      TEXT,
  propietario_nombre   TEXT,
  propietario_contacto TEXT,
  propietario_doc      TEXT,
  n_de_control     TEXT,    -- N° faja garantía (snapshot del último ingreso)
  alquilado        BOOLEAN NOT NULL DEFAULT FALSE,
  alquiler_a       TEXT
);

-- índices funcionales y unicidad (normalizados)
-- Unicidad por número de serie normalizado (UPPER, sin espacios ni guiones) + tipo de equipo.
-- El tipo entra en la clave porque hay equipos distintos que comparten la serie del equipo
-- principal: el calentador humidificador no trae serie propia y se carga con la del CPAP.
-- Ver apply_devices_ns_tipo_unique_schema (y su par apply_models_tipo_equipo_unique_schema).
CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_ns_tipo_norm
  ON devices (
    (UPPER(REPLACE(REPLACE(numero_serie, ' ', ''), '-', ''))),
    (LOWER(COALESCE(TRIM(tipo_equipo), '')))
  )
  WHERE NULLIF(TRIM(numero_serie), '') IS NOT NULL;

-- Unicidad por número interno normalizado a 'XX ####' (MG|NM|NV|CE)
-- OJO: esta expresión distingue mayúsculas (la regex corre antes del UPPER) y LPAD('\2',4,'0')
-- rellena la cadena literal «\2», no los dígitos: 'mg 7359' y 'MG 7359' dan claves distintas. Con
-- el trigger trg_devices_normalize_numero_interno (abajo) los valores guardados ya son canónicos;
-- el índice se rehace con la clave de service/mg_codes.py cuando se unifiquen los MG duplicados.
DO $$
BEGIN
  BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_numint_norm
      ON devices ((UPPER(REGEXP_REPLACE(numero_interno,
           '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0')))))
      WHERE numero_interno ~* '^(MG|NM|NV|CE)\s*\d{1,4}$';
  EXCEPTION WHEN OTHERS THEN
    -- Si hay duplicados en bases legacy, mantener al menos indice no-unico.
    CREATE INDEX IF NOT EXISTS idx_devices_numint_norm
      ON devices ((UPPER(REGEXP_REPLACE(numero_interno,
           '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0')))))
      WHERE numero_interno ~* '^(MG|NM|NV|CE)\s*\d{1,4}$';
  END;
END $$;

-- Regla del 14/10/2026: el número interno no distingue mayúsculas. Cualquier escritura de
-- devices.numero_interno se guarda canónica: 'mg 7359', 'MG7359' y 'MG 007359' -> 'MG 7359';
-- 'MG 42' -> 'MG 0042'. Lo que no es código numérico ('mg sm-004') sólo sube el prefijo. Los
-- espacios duros (NBSP) cuentan como espacio. Misma regla que service/mg_codes.py
-- (normalize_mg_input / NORMALIZE_NUMERO_INTERNO_FUNCTION_SQL); la aplica
-- apply_devices_numero_interno_schema, que además normaliza lo ya guardado.
CREATE OR REPLACE FUNCTION public.normalize_numero_interno(valor text)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
  limpio text;
  partes text[];
BEGIN
  IF valor IS NULL THEN
    RETURN NULL;
  END IF;
  limpio := regexp_replace(translate(valor, chr(160) || chr(8199) || chr(8239), '   '), '^\s+|\s+$', '', 'g');
  partes := regexp_match(UPPER(limpio), '^(MG|NM|NV|CE)\s*0*(\d{1,6})$');
  IF partes IS NOT NULL THEN
    RETURN partes[1] || ' ' || CASE WHEN length(partes[2]) < 4 THEN lpad(partes[2], 4, '0') ELSE partes[2] END;
  END IF;
  IF UPPER(limpio) ~ '^(MG|NM|NV|CE)' THEN
    RETURN UPPER(left(limpio, 2)) || substr(limpio, 3);
  END IF;
  RETURN valor;
END;
$$;

CREATE OR REPLACE FUNCTION public.normalize_device_numero_interno()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.numero_interno := public.normalize_numero_interno(NEW.numero_interno);
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_devices_normalize_numero_interno ON devices;
CREATE TRIGGER trg_devices_normalize_numero_interno
BEFORE INSERT OR UPDATE OF numero_interno ON devices
FOR EACH ROW EXECUTE FUNCTION public.normalize_device_numero_interno();

CREATE TABLE IF NOT EXISTS ingresos (
  id                   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  device_id            INTEGER NOT NULL REFERENCES devices(id) ON DELETE RESTRICT,
  estado               ticket_state NOT NULL DEFAULT 'ingresado',
  motivo               motivo_ingreso NOT NULL,
  empresa_bejerman     TEXT NOT NULL DEFAULT 'SEPID',
  empresa_facturar     TEXT NOT NULL DEFAULT 'SEPID',
  permite_reparacion   BOOLEAN NOT NULL DEFAULT TRUE,
  fecha_ingreso        TIMESTAMPTZ NULL,
  fecha_creacion       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  fecha_servicio       TIMESTAMPTZ NULL,
  fecha_entrega        TIMESTAMPTZ NULL,
  ubicacion_id         INTEGER NULL REFERENCES locations(id) ON DELETE SET NULL,
  disposicion          disposicion_type NOT NULL DEFAULT 'normal',
  informe_preliminar   TEXT,
  accesorios           TEXT,
  equipo_variante      TEXT,
  remito_ingreso       TEXT,
  remito_salida        TEXT,
  factura_numero       TEXT,
  recibido_por         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  comentarios          TEXT,
  garantia_reparacion  BOOLEAN,
  garantia_fabrica     BOOLEAN,
  faja_garantia        TEXT,
  etiq_garantia_ok     BOOLEAN,
  presupuesto_estado   quote_estado NOT NULL DEFAULT 'pendiente',
  presupuesto_rechazado_cobro_neto NUMERIC(12,2) NULL,
  presupuesto_rechazado_quote_id INTEGER NULL,
  asignado_a           INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  etiqueta_qr          TEXT NULL,
  alquilado            BOOLEAN,
  alquiler_a           TEXT,
  alquiler_remito      TEXT,
  alquiler_fecha       DATE,
  propietario_nombre   TEXT,
  propietario_contacto TEXT,
  propietario_doc      TEXT,
  descripcion_problema  TEXT,
  trabajos_realizados   TEXT,
  -- Snapshot de texto de la serie entregada en un cambio de equipo. La relación real
  -- es `device_cambio_id`; esta columna se mantiene sincronizada porque el PDF, la
  -- verificación de entrega y los cambios históricos (anteriores a la FK) la leen.
  serial_cambio         TEXT,
  resolucion           TEXT NULL
);

ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS presupuesto_rechazado_cobro_neto NUMERIC(12,2);
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS presupuesto_rechazado_quote_id INTEGER;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS empresa_bejerman TEXT NOT NULL DEFAULT 'SEPID';
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS empresa_facturar TEXT NOT NULL DEFAULT 'SEPID';

-- Cambio de equipo (permuta / parte de pago): el cliente trae un equipo, se le entrega
-- otro y el suyo queda para SEPID. `device_id` sigue siendo el equipo que INGRESÓ;
-- `device_cambio_id` es el que SALIÓ. Ver apply_device_swap_schema.
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS device_cambio_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS cambio_destino_viejo TEXT NULL;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS cambio_fecha TIMESTAMPTZ NULL;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS cambio_registrado_por INTEGER NULL REFERENCES users(id) ON DELETE SET NULL;
-- Parte de pago sin permuta: tomamos el equipo y no entregamos ninguno. Va acá y no sólo
-- en el comando porque `_has_device_swap_schema()` exige las dos columnas: si falta, el
-- circuito del cambio queda apagado y la entrega deja de verificar la serie.
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS cambio_sin_entrega BOOLEAN NOT NULL DEFAULT FALSE;
-- El cliente que tenía el equipo antes de que pasara a ser nuestro. Los papeles de la OS
-- resuelven el cliente por `devices.customer_id`, y al tomar el equipo en parte de pago ese
-- campo pasa a MG BIO: sin este snapshot, la orden de salida que firma el cliente salía a
-- nombre de MG BIO. Lo escriben el cambio de equipo y la conversión manual a propio.
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS cliente_original_id INTEGER NULL REFERENCES customers(id) ON DELETE SET NULL;
-- El destino dice qué se hace con el equipo que queda: 'pendiente' no define nada y los
-- otros tres son razones por las que pasa a propiedad de SEPID ('venta' lo manda al
-- depósito VAL, 'desguace' a DES). Se recrea siempre: agregar un destino cambia la lista
-- y un IF NOT EXISTS dejaría la constraint vieja rechazando el valor nuevo.
ALTER TABLE ingresos DROP CONSTRAINT IF EXISTS chk_ingresos_cambio_destino_viejo;
ALTER TABLE ingresos
  ADD CONSTRAINT chk_ingresos_cambio_destino_viejo
  CHECK (cambio_destino_viejo IS NULL
         OR cambio_destino_viejo IN ('pendiente','mg','venta','desguace'));
CREATE INDEX IF NOT EXISTS idx_ingresos_device_cambio ON ingresos(device_cambio_id)
  WHERE device_cambio_id IS NOT NULL;

-- Compat de schema para bases legacy (evita parches manuales fase 1/2)
ALTER TABLE devices ADD COLUMN IF NOT EXISTS numero_interno TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_estado TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_inactivo_desde TIMESTAMPTZ;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_fecha TIMESTAMPTZ;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_factura_numero TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_remito_numero TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_observaciones TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_usuario_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_customer_id INTEGER NULL REFERENCES customers(id) ON DELETE SET NULL;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_numero_alternativo TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS tipo_equipo TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS variante TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS garantia_vence DATE;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS ubicacion_id INTEGER NULL REFERENCES locations(id) ON DELETE SET NULL;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS propietario_nombre TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS propietario_contacto TEXT;
ALTER TABLE devices ADD COLUMN IF NOT EXISTS propietario_doc TEXT;
UPDATE devices SET mg_estado = 'activo' WHERE mg_estado IS NULL OR TRIM(mg_estado) = '';
UPDATE devices SET mg_estado = 'activo' WHERE mg_estado NOT IN ('activo','inactivo_venta');
ALTER TABLE devices ALTER COLUMN mg_estado SET DEFAULT 'activo';
ALTER TABLE devices ALTER COLUMN mg_estado SET NOT NULL;
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conname = 'chk_devices_mg_estado'
       AND conrelid = 'devices'::regclass
  ) THEN
    ALTER TABLE devices
      ADD CONSTRAINT chk_devices_mg_estado
      CHECK (mg_estado IN ('activo','inactivo_venta'));
  END IF;
END
$$;

ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS etiq_garantia_ok BOOLEAN;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS garantia_fabrica BOOLEAN;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS propietario_nombre TEXT;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS propietario_contacto TEXT;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS propietario_doc TEXT;
ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS permite_reparacion BOOLEAN NOT NULL DEFAULT TRUE;
UPDATE ingresos
   SET permite_reparacion = FALSE
 WHERE LOWER(CAST(motivo AS TEXT)) IN ('cotización de equipo', 'cotizacion de equipo');

CREATE TABLE IF NOT EXISTS device_mg_events (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  accion TEXT NOT NULL CHECK (accion IN ('venta', 'reactivacion')),
  numero_interno_snapshot TEXT,
  fecha_evento TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  factura_numero TEXT,
  remito_numero TEXT,
  observaciones TEXT,
  usuario_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL,
  venta_customer_id INTEGER NULL REFERENCES customers(id) ON DELETE SET NULL,
  venta_numero_alternativo TEXT,
  source TEXT NOT NULL DEFAULT 'equipos' CHECK (source IN ('equipos', 'service_sheet', 'orden_entrega'))
);
ALTER TABLE device_mg_events ADD COLUMN IF NOT EXISTS venta_customer_id INTEGER NULL REFERENCES customers(id) ON DELETE SET NULL;
ALTER TABLE device_mg_events ADD COLUMN IF NOT EXISTS venta_numero_alternativo TEXT;
-- 'orden_entrega': la venta de un equipo propio entregado en una orden de cambio de equipos.
ALTER TABLE device_mg_events DROP CONSTRAINT IF EXISTS device_mg_events_source_check;
ALTER TABLE device_mg_events
  ADD CONSTRAINT device_mg_events_source_check
  CHECK (source IN ('equipos', 'service_sheet', 'orden_entrega'));
CREATE INDEX IF NOT EXISTS idx_device_mg_events_device_fecha_desc
  ON device_mg_events (device_id, fecha_evento DESC);
CREATE INDEX IF NOT EXISTS idx_device_mg_events_fecha_desc
  ON device_mg_events (fecha_evento DESC);

-- Backfill minimo para bases antiguas
WITH cand AS (
  SELECT d.id,
         UPPER(REGEXP_REPLACE(NULLIF(d.n_de_control,''),
           '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0'))) AS norm
    FROM devices d
   WHERE (d.numero_interno IS NULL OR d.numero_interno = '')
     AND NULLIF(d.n_de_control,'') IS NOT NULL
)
UPDATE devices d
   SET numero_interno = c.norm
  FROM cand c
 WHERE d.id = c.id
   AND c.norm IS NOT NULL
   AND NOT EXISTS (
     SELECT 1
       FROM devices x
      WHERE x.id <> d.id
        AND UPPER(REGEXP_REPLACE(x.numero_interno,
            '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0'))) = c.norm
   );

UPDATE devices d
   SET numero_interno = UPPER(REGEXP_REPLACE(d.numero_serie, '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0')))
 WHERE d.numero_serie ~* '^(MG|NM|NV|CE)\s*\d{1,4}$'
   AND (d.numero_interno IS NULL OR d.numero_interno = '')
   AND NOT EXISTS (
     SELECT 1
       FROM devices x
      WHERE x.id <> d.id
        AND UPPER(REGEXP_REPLACE(x.numero_interno,
            '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0'))) =
            UPPER(REGEXP_REPLACE(d.numero_serie, '^(MG|NM|NV|CE)\s*(\d{1,4})$', '\1 ' || LPAD('\2',4,'0')))
   );

UPDATE devices d
   SET tipo_equipo = COALESCE(d.tipo_equipo, m.tipo_equipo),
       variante    = COALESCE(d.variante, m.variante)
  FROM models m
 WHERE m.id = d.model_id
   AND (d.tipo_equipo IS NULL OR d.variante IS NULL);

WITH last_ingreso AS (
  SELECT DISTINCT ON (t.device_id)
         t.device_id,
         NULLIF(t.faja_garantia,'') AS faja
    FROM ingresos t
   ORDER BY t.device_id, COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
)
UPDATE devices d
   SET n_de_control = COALESCE(last_ingreso.faja, d.n_de_control)
  FROM last_ingreso
 WHERE d.id = last_ingreso.device_id;

WITH last_i AS (
  SELECT d.id AS device_id,
         (
           SELECT t.propietario_nombre
             FROM ingresos t
            WHERE t.device_id = d.id
            ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
            LIMIT 1
         ) AS p_nombre,
         (
           SELECT t.propietario_contacto
             FROM ingresos t
            WHERE t.device_id = d.id
            ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
            LIMIT 1
         ) AS p_contacto,
         (
           SELECT t.propietario_doc
             FROM ingresos t
            WHERE t.device_id = d.id
            ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
            LIMIT 1
         ) AS p_doc
    FROM devices d
)
UPDATE devices d
   SET propietario = COALESCE(NULLIF(last_i.p_nombre,''), d.propietario),
       propietario_nombre = COALESCE(NULLIF(last_i.p_nombre,''), d.propietario_nombre),
       propietario_contacto = COALESCE(NULLIF(last_i.p_contacto,''), d.propietario_contacto),
       propietario_doc = COALESCE(NULLIF(last_i.p_doc,''), d.propietario_doc)
  FROM last_i
 WHERE d.id = last_i.device_id;

UPDATE devices
   SET propietario_nombre = COALESCE(propietario_nombre, propietario)
 WHERE propietario_nombre IS NULL
   AND NULLIF(COALESCE(propietario,''),'') <> '';

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = ANY(current_schemas(true))
      AND table_name='devices'
      AND column_name='etiq_garantia_ok'
  ) THEN
    WITH last_ingreso AS (
      SELECT d.id AS device_id,
             (
               SELECT t.id
               FROM ingresos t
               WHERE t.device_id = d.id
               ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
               LIMIT 1
             ) AS ingreso_id
      FROM devices d
    )
    UPDATE ingresos t
       SET etiq_garantia_ok = d.etiq_garantia_ok
      FROM devices d
      JOIN last_ingreso li ON li.device_id = d.id
     WHERE t.id = li.ingreso_id
       AND d.etiq_garantia_ok IS NOT NULL
       AND (t.etiq_garantia_ok IS DISTINCT FROM d.etiq_garantia_ok);
  END IF;

  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = ANY(current_schemas(true))
      AND table_name='devices'
      AND column_name='garantia_bool'
  ) THEN
    UPDATE ingresos i
       SET garantia_fabrica = COALESCE(d.garantia_bool, FALSE)
      FROM devices d
     WHERE d.id = i.device_id
       AND i.garantia_fabrica IS NULL;
  END IF;
END $$;

ALTER TABLE devices DROP COLUMN IF EXISTS etiq_garantia_ok;
ALTER TABLE devices DROP COLUMN IF EXISTS garantia_bool;

DO $$
DECLARE
  v_id_dash INTEGER;
  v_id_desguace INTEGER;
  v_id_alquilado INTEGER;
BEGIN
  INSERT INTO locations(nombre) VALUES ('-')
    ON CONFLICT (nombre) DO NOTHING;

  SELECT id INTO v_id_dash FROM locations WHERE nombre = '-' LIMIT 1;
  SELECT id INTO v_id_desguace FROM locations WHERE LOWER(nombre) = LOWER('Desguace') LIMIT 1;
  SELECT id INTO v_id_alquilado FROM locations WHERE LOWER(nombre) = LOWER('Alquilado') LIMIT 1;

  IF v_id_dash IS NOT NULL THEN
    IF v_id_desguace IS NOT NULL THEN
      UPDATE ingresos SET estado='baja', ubicacion_id = v_id_dash WHERE ubicacion_id = v_id_desguace;
      UPDATE devices SET ubicacion_id = v_id_dash WHERE ubicacion_id = v_id_desguace;
      DELETE FROM locations WHERE id = v_id_desguace;
    END IF;
    IF v_id_alquilado IS NOT NULL THEN
      UPDATE ingresos SET estado='alquilado', ubicacion_id = v_id_dash WHERE ubicacion_id = v_id_alquilado;
      UPDATE devices SET ubicacion_id = v_id_dash WHERE ubicacion_id = v_id_alquilado;
      DELETE FROM locations WHERE id = v_id_alquilado;
    END IF;
  END IF;
END $$;

DO $$
DECLARE
  v_id_sepid INTEGER;
  r RECORD;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM locations WHERE nombre = 'Sepid') THEN
    SELECT id INTO v_id_sepid
      FROM locations
     WHERE LOWER(TRIM(nombre)) IN (
       'deposito sepid', 'depósito sepid', 'deposito sepid s.a.', 'depósito sepid s.a.',
       'deposito sepid sa', 'depósito sepid sa', 'sepid s.a.', 'sepid sa',
       'deposito sepid (val)', 'depósito sepid (val)', 'deposito sepid val', 'depósito sepid val',
       'sepid (val)', 'sepid val',
       'deposito central', 'depósito central', 'deposito central sepid', 'depósito central sepid',
       'valdenegro', 'deposito valdenegro', 'depósito valdenegro', 'valdenegro 4578'
     )
     ORDER BY id
     LIMIT 1;

    IF v_id_sepid IS NOT NULL THEN
      UPDATE locations SET nombre = 'Sepid' WHERE id = v_id_sepid;
    ELSE
      INSERT INTO locations(nombre) VALUES ('Sepid') ON CONFLICT (nombre) DO NOTHING;
    END IF;
  END IF;

  SELECT id INTO v_id_sepid FROM locations WHERE nombre = 'Sepid' LIMIT 1;

  IF v_id_sepid IS NOT NULL THEN
    FOR r IN
      SELECT id, nombre
        FROM locations
       WHERE id <> v_id_sepid
         AND LOWER(TRIM(nombre)) IN (
           'deposito sepid', 'depósito sepid', 'deposito sepid s.a.', 'depósito sepid s.a.',
           'deposito sepid sa', 'depósito sepid sa', 'sepid s.a.', 'sepid sa',
           'deposito sepid (val)', 'depósito sepid (val)', 'deposito sepid val', 'depósito sepid val',
           'sepid (val)', 'sepid val',
           'deposito central', 'depósito central', 'deposito central sepid', 'depósito central sepid',
           'valdenegro', 'deposito valdenegro', 'depósito valdenegro', 'valdenegro 4578'
         )
    LOOP
      UPDATE ingresos SET ubicacion_id = v_id_sepid WHERE ubicacion_id = r.id;
      UPDATE devices SET ubicacion_id = v_id_sepid WHERE ubicacion_id = r.id;
      DELETE FROM locations WHERE id = r.id;
    END LOOP;
  END IF;
END $$;

-- Reglas de garantía (excepciones administrables) - Parte 2 editará, Parte 1 solo lectura
CREATE TABLE IF NOT EXISTS warranty_rules (
  id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  brand_id      INTEGER NULL REFERENCES marcas(id) ON DELETE SET NULL,
  model_id      INTEGER NULL REFERENCES models(id) ON DELETE SET NULL,
  serial_prefix TEXT,
  days          INTEGER NOT NULL,
  notas         TEXT,
  activo        BOOLEAN NOT NULL DEFAULT TRUE,
  created_by    INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_by    INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_at    TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS idx_wr_brand ON warranty_rules(brand_id);
CREATE INDEX IF NOT EXISTS idx_wr_model ON warranty_rules(model_id);
CREATE INDEX IF NOT EXISTS idx_wr_activo ON warranty_rules(activo);

-- =============================
-- Sincronización snapshot devices <- último ingreso
-- =============================
CREATE OR REPLACE FUNCTION sync_device_snapshot()
RETURNS TRIGGER AS $$
DECLARE
  v_device_id INTEGER;
  v_last_id INTEGER;
  v_alquilado BOOLEAN;
  v_alquiler_a TEXT;
  v_propietario_nombre TEXT;
  v_propietario_contacto TEXT;
  v_propietario_doc TEXT;
  v_faja TEXT;
  v_ubic_id INTEGER;
  v_is_own BOOLEAN;
  v_mgbio_id INTEGER;
BEGIN
  v_device_id := COALESCE(NEW.device_id, OLD.device_id);

  -- último ingreso del equipo afectado
  SELECT t.id, t.alquilado, t.alquiler_a, t.propietario_nombre, t.propietario_contacto, t.propietario_doc, t.faja_garantia, t.ubicacion_id
    INTO v_last_id, v_alquilado, v_alquiler_a, v_propietario_nombre, v_propietario_contacto, v_propietario_doc, v_faja, v_ubic_id
    FROM ingresos t
   WHERE t.device_id = v_device_id
   ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
   LIMIT 1;

  -- Determinar si es equipo propio por patrón del número de serie
  SELECT (CASE WHEN d.numero_serie ~* '^(MG|NM|NV)\s*\d{1,4}$' THEN TRUE ELSE FALSE END)
    INTO v_is_own
    FROM devices d
   WHERE d.id = v_device_id;

  -- Buscar id de MGBIO si aplica (heurístico por nombre)
  IF v_is_own THEN
    SELECT id INTO v_mgbio_id FROM customers
     WHERE LOWER(razon_social) LIKE '%mg%bio%'
     ORDER BY id ASC LIMIT 1;
  END IF;

  -- Actualizar snapshot en devices
  UPDATE devices d
     SET alquilado = COALESCE(v_alquilado, FALSE),
         alquiler_a = v_alquiler_a,
         ubicacion_id = COALESCE(v_ubic_id, d.ubicacion_id),
         n_de_control = COALESCE(NULLIF(v_faja, ''), d.n_de_control),
         propietario = CASE WHEN v_is_own THEN COALESCE(NULLIF(v_propietario_nombre, ''), d.propietario) ELSE d.propietario END,
         propietario_nombre = COALESCE(NULLIF(v_propietario_nombre, ''), d.propietario_nombre),
         propietario_contacto = COALESCE(NULLIF(v_propietario_contacto, ''), d.propietario_contacto),
         propietario_doc = COALESCE(NULLIF(v_propietario_doc, ''), d.propietario_doc),
         customer_id = CASE WHEN v_is_own AND v_mgbio_id IS NOT NULL THEN v_mgbio_id ELSE d.customer_id END
   WHERE d.id = v_device_id;

  RETURN NULL;
END;
$$ LANGUAGE plpgsql;

-- Triggers sobre ingresos para mantener snapshot del device
DROP TRIGGER IF EXISTS trg_sync_device_snapshot_ins ON ingresos;
DROP TRIGGER IF EXISTS trg_sync_device_snapshot_upd ON ingresos;
DROP TRIGGER IF EXISTS trg_sync_device_snapshot_del ON ingresos;

CREATE TRIGGER trg_sync_device_snapshot_ins
AFTER INSERT ON ingresos
FOR EACH ROW EXECUTE FUNCTION sync_device_snapshot();

CREATE TRIGGER trg_sync_device_snapshot_upd
AFTER UPDATE OF device_id, fecha_ingreso, fecha_creacion, ubicacion_id, alquiler_a, alquilado, faja_garantia, propietario_nombre, propietario_contacto, propietario_doc ON ingresos
FOR EACH ROW EXECUTE FUNCTION sync_device_snapshot();

CREATE TRIGGER trg_sync_device_snapshot_del
AFTER DELETE ON ingresos
FOR EACH ROW EXECUTE FUNCTION sync_device_snapshot();

CREATE TABLE IF NOT EXISTS quotes (
  id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id      INTEGER  NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  version_num     INTEGER NOT NULL DEFAULT 1,
  origen_quote_id INTEGER NULL REFERENCES quotes(id) ON DELETE SET NULL,
  estado          quote_estado NOT NULL DEFAULT 'pendiente',
  moneda          VARCHAR(10) NOT NULL DEFAULT 'ARS',
  subtotal        NUMERIC(12,2) NOT NULL DEFAULT 0,
  iva_21          NUMERIC(12,2) GENERATED ALWAYS AS (round((subtotal * 0.21), 2)) STORED,
  total           NUMERIC(12,2) GENERATED ALWAYS AS (round((subtotal * 1.21), 2)) STORED,
  autorizado_por  TEXT,
  forma_pago      TEXT,
  plazo_entrega_txt TEXT,
  garantia_txt    TEXT,
  mant_oferta_txt TEXT,
  fecha_emitido   TIMESTAMPTZ NULL,
  fecha_aprobado  TIMESTAMPTZ NULL,
  fecha_rechazado TIMESTAMPTZ NULL,
  rechazo_comentario TEXT,
  pdf_url         TEXT
);

-- Compat con schemas previos de quotes
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS version_num INTEGER;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS origen_quote_id INTEGER;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS plazo_entrega_txt TEXT;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS garantia_txt TEXT;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS mant_oferta_txt TEXT;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_rechazado TIMESTAMPTZ;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS rechazo_comentario TEXT;
-- Anulación de una versión: quién la anuló, cuándo y por qué. El motivo es lo que se le
-- informa a Cobranzas cuando el presupuesto anulado ya estaba aprobado y podía estar
-- facturado (no facturar o emitir nota de crédito).
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS anulacion_motivo TEXT;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_anulado TIMESTAMPTZ;
ALTER TABLE quotes ADD COLUMN IF NOT EXISTS anulado_por INTEGER REFERENCES users(id) ON DELETE SET NULL;
UPDATE quotes q
   SET version_num = ranked.version_num_rank
  FROM (
    SELECT
      id,
      ROW_NUMBER() OVER (
        PARTITION BY ingreso_id
        ORDER BY COALESCE(version_num, 1), id
      ) AS version_num_rank
    FROM quotes
  ) ranked
 WHERE ranked.id = q.id
   AND COALESCE(q.version_num, 0) <> ranked.version_num_rank;
UPDATE quotes SET version_num = 1 WHERE version_num IS NULL;
ALTER TABLE quotes ALTER COLUMN version_num SET DEFAULT 1;
ALTER TABLE quotes ALTER COLUMN version_num SET NOT NULL;
ALTER TABLE quotes DROP CONSTRAINT IF EXISTS uq_quotes_ingreso;
DROP INDEX IF EXISTS uq_quotes_ingreso;
DROP INDEX IF EXISTS quotes_ingreso_id_key;
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
      FROM pg_constraint
     WHERE conname = 'fk_quotes_origen_quote'
  ) THEN
    ALTER TABLE quotes
      ADD CONSTRAINT fk_quotes_origen_quote
      FOREIGN KEY (origen_quote_id)
      REFERENCES quotes(id)
      ON DELETE SET NULL;
  END IF;
END
$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
      FROM pg_constraint
     WHERE conname = 'fk_ingresos_presupuesto_rechazado_quote'
  ) THEN
    ALTER TABLE ingresos
      ADD CONSTRAINT fk_ingresos_presupuesto_rechazado_quote
      FOREIGN KEY (presupuesto_rechazado_quote_id)
      REFERENCES quotes(id)
      ON DELETE SET NULL;
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_ingresos_presupuesto_rechazado_quote_id
  ON ingresos(presupuesto_rechazado_quote_id);

CREATE TABLE IF NOT EXISTS quote_items (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  quote_id    INTEGER NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
  tipo        quote_item_tipo NOT NULL,
  descripcion TEXT NOT NULL,
  qty         NUMERIC(10,2) NOT NULL DEFAULT 1,
  precio_u    NUMERIC(12,2) NOT NULL,
  repuesto_id INTEGER NULL,
  repuesto_codigo TEXT NULL,
  costo_u_neto NUMERIC(12,2) NULL
);

-- Compat con schemas previos de quote_items
ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS repuesto_codigo TEXT;
ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS costo_u_neto NUMERIC(12,2);

CREATE TABLE IF NOT EXISTS ingreso_events (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ticket_id   INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  ingreso_id  INTEGER GENERATED ALWAYS AS (ticket_id) STORED,
  de_estado   ticket_state NULL,
  a_estado    ticket_state NOT NULL,
  usuario_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  ts          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  comentario  TEXT
);
CREATE INDEX IF NOT EXISTS ix_ingreso_events_usuario_ts ON ingreso_events(usuario_id, ts DESC);

-- Alta masiva de equipos propios: la transferencia VAL->STL de todos los equipos viaja en UNA
-- SAL y UNA ENT. Guarda la composición congelada y la fase, porque un reenvío tiene que repetir
-- exactamente el mismo comprobante. Cada equipo conserva su fila en bejerman_sync_jobs.
CREATE TABLE IF NOT EXISTS bejerman_stock_lotes (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  sync_type         TEXT NOT NULL,
  company_key       TEXT NOT NULL DEFAULT 'SEPID',
  source_deposit    TEXT NOT NULL,
  target_deposit    TEXT NOT NULL,
  phase             TEXT NOT NULL DEFAULT 'pending',
  last_error        TEXT NULL,
  actor_user_id     INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  request_payload   JSONB NOT NULL DEFAULT '{}'::jsonb,
  response_payload  JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_stock_lotes_phase CHECK (
    phase IN ('pending','sal_pending','sal_done','ent_pending','done','review')
  ),
  CONSTRAINT chk_bejerman_stock_lotes_deposits CHECK (
    NULLIF(TRIM(source_deposit), '') IS NOT NULL
    AND NULLIF(TRIM(target_deposit), '') IS NOT NULL
    AND source_deposit <> target_deposit
  )
);

CREATE TABLE IF NOT EXISTS bejerman_sync_jobs (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  sync_type         TEXT NOT NULL,
  -- NULL cuando el trabajo no nace de una orden de servicio: el alta de un equipo propio
  -- para alquiler mueve stock (VAL->STL) sin que exista ningún ingreso. `device_id` es
  -- entonces la única identidad del job.
  ingreso_id        INTEGER NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  device_id         INTEGER NOT NULL REFERENCES devices(id) ON DELETE RESTRICT,
  ingreso_event_id  INTEGER NULL REFERENCES ingreso_events(id) ON DELETE SET NULL,
  numero_serie      TEXT NOT NULL DEFAULT '',
  source_deposit    TEXT NOT NULL DEFAULT 'STR',
  target_deposit    TEXT NOT NULL DEFAULT 'STL',
  company_key       TEXT NOT NULL DEFAULT 'SEPID',
  status            TEXT NOT NULL DEFAULT 'pending',
  attempts          INTEGER NOT NULL DEFAULT 0,
  next_attempt_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_error        TEXT NULL,
  article_code      TEXT NULL,
  actor_user_id     INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  request_payload   JSONB NOT NULL DEFAULT '{}'::jsonb,
  response_payload  JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_sync_jobs_type CHECK (NULLIF(TRIM(sync_type), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_sync_jobs_status CHECK (status IN ('pending','running','succeeded','failed','blocked','cancelled')),
  CONSTRAINT chk_bejerman_sync_jobs_attempts CHECK (attempts >= 0),
  CONSTRAINT chk_bejerman_sync_jobs_deposits CHECK (
    NULLIF(TRIM(source_deposit), '') IS NOT NULL
    AND NULLIF(TRIM(target_deposit), '') IS NOT NULL
    AND source_deposit <> target_deposit
  )
);
ALTER TABLE bejerman_sync_jobs ADD COLUMN IF NOT EXISTS company_key TEXT NOT NULL DEFAULT 'SEPID';
ALTER TABLE bejerman_sync_jobs ADD COLUMN IF NOT EXISTS lote_id INTEGER NULL REFERENCES bejerman_stock_lotes(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS bejerman_article_mappings (
  id                   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_id             INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
  company_key          TEXT NOT NULL DEFAULT 'SEPID',
  variante             TEXT NOT NULL DEFAULT '',
  variante_norm        TEXT NOT NULL DEFAULT '',
  article_code         TEXT NOT NULL,
  article_description  TEXT NULL,
  match_source         TEXT NOT NULL DEFAULT 'manual',
  source_payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
  confirmed_by         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  confirmed_at         TIMESTAMPTZ NULL,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_article_mappings_code CHECK (NULLIF(TRIM(article_code), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_article_mappings_source CHECK (match_source IN ('manual','auto'))
);

CREATE TABLE IF NOT EXISTS bejerman_sale_items (
  sale_item_key          TEXT PRIMARY KEY,
  company_key            TEXT NOT NULL DEFAULT 'SEPID',
  comprobante_id         TEXT NOT NULL DEFAULT '',
  document_id            TEXT NULL,
  document_type          TEXT NOT NULL DEFAULT '',
  document_letter        TEXT NOT NULL DEFAULT '',
  document_point_of_sale TEXT NOT NULL DEFAULT '',
  document_number        TEXT NOT NULL DEFAULT '',
  document_label         TEXT NOT NULL DEFAULT '',
  issue_date             DATE NULL,
  customer_code          TEXT NOT NULL DEFAULT '',
  customer_name          TEXT NOT NULL DEFAULT '',
  customer_cuit          TEXT NOT NULL DEFAULT '',
  article_code           TEXT NOT NULL DEFAULT '',
  article_description    TEXT NOT NULL DEFAULT '',
  item_partida           TEXT NOT NULL DEFAULT '',
  normalized_serial      TEXT NOT NULL DEFAULT '',
  quantity               NUMERIC NULL,
  unit_price             NUMERIC NULL,
  total_amount           NUMERIC NULL,
  currency               TEXT NOT NULL DEFAULT '',
  line_index             INTEGER NOT NULL DEFAULT 0,
  raw_document           JSONB NOT NULL DEFAULT '{}'::jsonb,
  raw_item               JSONB NOT NULL DEFAULT '{}'::jsonb,
  synced_at              TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_sale_items_serial CHECK (NULLIF(TRIM(normalized_serial), '') IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS ix_bejerman_sale_items_serial_date
  ON bejerman_sale_items(company_key, normalized_serial, issue_date DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_sale_items_normalized_serial
  ON bejerman_sale_items(normalized_serial);
CREATE INDEX IF NOT EXISTS ix_bejerman_sale_items_customer_cuit
  ON bejerman_sale_items(customer_cuit);
CREATE INDEX IF NOT EXISTS ix_bejerman_sale_items_customer_code
  ON bejerman_sale_items(customer_code);
CREATE INDEX IF NOT EXISTS ix_bejerman_sale_items_article_code
  ON bejerman_sale_items(article_code);
CREATE INDEX IF NOT EXISTS ix_bejerman_sale_items_document
  ON bejerman_sale_items(document_type, document_letter, document_point_of_sale, document_number);

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_sale_items_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_sale_items_set_updated_at
    BEFORE UPDATE ON bejerman_sale_items
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS bejerman_pdf_output_settings (
  id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  company_key    TEXT NOT NULL,
  document_kind  TEXT NOT NULL,
  output_dir     TEXT NOT NULL DEFAULT '',
  updated_by     INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_pdf_output_settings_company
    CHECK (NULLIF(TRIM(company_key), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_output_settings_kind
    CHECK (document_kind IN ('REMITOS','FACTURAS')),
  CONSTRAINT chk_bejerman_pdf_output_settings_dir
    CHECK (output_dir IS NOT NULL)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_pdf_output_settings_company_kind
  ON bejerman_pdf_output_settings(company_key, document_kind);

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_pdf_output_settings_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_pdf_output_settings_set_updated_at
    BEFORE UPDATE ON bejerman_pdf_output_settings
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS bejerman_ingreso_remitos (
  id                     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id             INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  status                 TEXT NOT NULL DEFAULT 'pending',
  pdf_status             TEXT NOT NULL DEFAULT 'pending',
  document_mode          TEXT NOT NULL DEFAULT 'emit',
  manual_remito_number   TEXT NULL,
  attempts               INTEGER NOT NULL DEFAULT 0,
  last_error             TEXT NULL,
  request_payload        JSONB NOT NULL DEFAULT '{}'::jsonb,
  response_payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
  comprobante_tipo       TEXT NULL,
  comprobante_letra      TEXT NULL,
  comprobante_pto_venta  TEXT NULL,
  comprobante_numero     TEXT NULL,
  remito_number          TEXT NULL,
  company_key            TEXT NULL,
  company_label          TEXT NULL,
  bejerman_company       TEXT NULL,
  customer_code          TEXT NULL,
  customer_name          TEXT NULL,
  issue_date             DATE NULL,
  generated_at           TIMESTAMPTZ NULL,
  created_by             INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_ingreso_remitos_status
    CHECK (status IN ('pending','running','generated','failed','failed_review')),
  CONSTRAINT chk_bejerman_ingreso_remitos_pdf_status
    CHECK (pdf_status IN ('pending','ready','failed','not_applicable')),
  CONSTRAINT chk_bejerman_ingreso_remitos_document_mode
    CHECK (document_mode IN ('emit','register')),
  CONSTRAINT chk_bejerman_ingreso_remitos_attempts CHECK (attempts >= 0)
);

ALTER TABLE bejerman_ingreso_remitos ADD COLUMN IF NOT EXISTS company_key TEXT;
ALTER TABLE bejerman_ingreso_remitos ADD COLUMN IF NOT EXISTS company_label TEXT;
ALTER TABLE bejerman_ingreso_remitos ADD COLUMN IF NOT EXISTS bejerman_company TEXT;
ALTER TABLE bejerman_ingreso_remitos ADD COLUMN IF NOT EXISTS document_mode TEXT NOT NULL DEFAULT 'emit';
ALTER TABLE bejerman_ingreso_remitos ADD COLUMN IF NOT EXISTS manual_remito_number TEXT;
UPDATE bejerman_ingreso_remitos
   SET document_mode = COALESCE(NULLIF(TRIM(document_mode), ''), 'emit')
 WHERE document_mode IS NULL OR TRIM(document_mode) = '';
ALTER TABLE bejerman_ingreso_remitos ALTER COLUMN document_mode SET DEFAULT 'emit';
ALTER TABLE bejerman_ingreso_remitos ALTER COLUMN document_mode SET NOT NULL;

ALTER TABLE bejerman_ingreso_remitos
  DROP CONSTRAINT IF EXISTS chk_bejerman_ingreso_remitos_pdf_status;
ALTER TABLE bejerman_ingreso_remitos
  ADD CONSTRAINT chk_bejerman_ingreso_remitos_pdf_status
  CHECK (pdf_status IN ('pending','ready','failed','not_applicable'));
ALTER TABLE bejerman_ingreso_remitos
  DROP CONSTRAINT IF EXISTS chk_bejerman_ingreso_remitos_document_mode;
ALTER TABLE bejerman_ingreso_remitos
  ADD CONSTRAINT chk_bejerman_ingreso_remitos_document_mode
  CHECK (document_mode IN ('emit','register'));

-- Equipos que entraron mientras su ingreso anterior seguía abierto (se olvidaron de tildar
-- la entrega). El RIS se emite igual —el cliente está esperando el remito—, pero el renglón
-- de ese equipo sale sin número de OS y el caso queda acá para que lo resuelvan después.
CREATE TABLE IF NOT EXISTS ingreso_open_conflicts (
  id                     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id             INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  conflicting_ingreso_id INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  status                 TEXT NOT NULL DEFAULT 'pending',
  remito_number          TEXT NULL,
  numero_serie           TEXT NOT NULL DEFAULT '',
  tipo_equipo            TEXT NOT NULL DEFAULT '',
  evidence               JSONB NOT NULL DEFAULT '{}'::jsonb,
  resolution_note        TEXT NULL,
  resolved_by            INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  resolved_at            TIMESTAMPTZ NULL,
  created_by             INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_ingreso_open_conflicts_status
    CHECK (status IN ('pending','resolved','dismissed'))
);

-- Un ingreso arrastra un solo conflicto: si se reintenta la emisión no se duplica la fila.
CREATE UNIQUE INDEX IF NOT EXISTS uq_ingreso_open_conflicts_ingreso
  ON ingreso_open_conflicts (ingreso_id);
CREATE INDEX IF NOT EXISTS idx_ingreso_open_conflicts_status
  ON ingreso_open_conflicts (status);

-- NEXORA: órdenes de entrega, remitos Bejerman y cobranzas.
ALTER TABLE users ADD COLUMN IF NOT EXISTS bejerman_seller_code TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS bejerman_seller_code_confirmed_at TIMESTAMPTZ NULL;

CREATE TABLE IF NOT EXISTS delivery_orders (
  id                              TEXT PRIMARY KEY,
  order_number                    TEXT NOT NULL UNIQUE,
  customer_id                     INTEGER NULL REFERENCES customers(id) ON DELETE SET NULL,
  bejerman_customer_code          TEXT NULL,
  customer_name                   TEXT NOT NULL DEFAULT '',
  delivery_type                   TEXT NOT NULL DEFAULT 'sale',
  company_key                     TEXT NULL,
  source_system                   TEXT NOT NULL DEFAULT 'nexora',
  source_external_id              TEXT NULL,
  source_reference                TEXT NULL,
  source_company_id               TEXT NULL,
  source_sheet                    TEXT NULL,
  source_row                      INTEGER NULL,
  source_color                    TEXT NULL,
  ingreso_id                      INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL,
  device_id                       INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
  equipment_model                 TEXT NULL,
  equipment_serial                TEXT NULL,
  equipment_internal_number       TEXT NULL,
  seller_name                     TEXT NOT NULL DEFAULT '',
  seller_code                     TEXT NULL,
  order_date                      DATE NOT NULL DEFAULT CURRENT_DATE,
  operation_company_label         TEXT NOT NULL DEFAULT '',
  raw_pedido                      TEXT NOT NULL DEFAULT '',
  commercial_terms                TEXT NULL,
  commercial_price                TEXT NULL,
  commercial_exchange_rate        TEXT NULL,
  price_currency                  VARCHAR(3) NOT NULL DEFAULT 'ARS',
  commercial_condition            TEXT NULL,
  commercial_deadline             TEXT NULL,
  status                          TEXT NOT NULL DEFAULT 'pendiente_armado',
  priority                        TEXT NOT NULL DEFAULT 'normal',
  remito_number                   TEXT NULL,
  bejerman_remito_group_id        TEXT NULL,
  remito_location                 TEXT NULL,
  remito_location_updated_by      INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  remito_location_updated_at      TIMESTAMPTZ NULL,
  invoice_number                  TEXT NULL,
  billing_postponed_until         TIMESTAMPTZ NULL,
  billing_postponed_by_user_id    INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  billing_postponed_at            TIMESTAMPTZ NULL,
  billing_postponement_notified_at TIMESTAMPTZ NULL,
  imported_delivered_flag         BOOLEAN NULL,
  created_by_user_id              INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  prepared_by_user_id             INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  delivered_by_user_id            INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  invoiced_by_user_id             INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  cancelled_by_user_id            INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  source_created_by_user_id       TEXT NULL,
  source_prepared_by_user_id      TEXT NULL,
  source_delivered_by_user_id     TEXT NULL,
  source_invoiced_by_user_id      TEXT NULL,
  source_cancelled_by_user_id     TEXT NULL,
  created_at                      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  prepared_at                     TIMESTAMPTZ NULL,
  delivered_at                    TIMESTAMPTZ NULL,
  invoiced_at                     TIMESTAMPTZ NULL,
  cancelled_at                    TIMESTAMPTZ NULL,
  remito_general_legend           TEXT NULL,
  CONSTRAINT chk_delivery_orders_type CHECK (delivery_type IN ('sale','service_release','rental','demo','swap')),
  CONSTRAINT chk_delivery_orders_company_key CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO')),
  CONSTRAINT chk_delivery_orders_price_currency CHECK (price_currency IN ('ARS','USD')),
  CONSTRAINT chk_delivery_orders_status CHECK (status IN ('pendiente_stock','pendiente_armado','armado_pendiente_entrega','entregado_pendiente_facturacion','entregado_no_facturable','facturado','cancelado')),
  CONSTRAINT chk_delivery_orders_priority CHECK (priority IN ('normal','urgente')),
  CONSTRAINT chk_delivery_orders_remito_location CHECK (remito_location IS NULL OR remito_location IN ('recepcion','oficina'))
);

ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS remito_general_legend TEXT NULL;
ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS company_key TEXT NULL;
ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS price_currency VARCHAR(3) NOT NULL DEFAULT 'ARS';
ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS billing_postponed_until TIMESTAMPTZ NULL;
ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS billing_postponed_by_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS billing_postponed_at TIMESTAMPTZ NULL;
ALTER TABLE delivery_orders ADD COLUMN IF NOT EXISTS billing_postponement_notified_at TIMESTAMPTZ NULL;
UPDATE delivery_orders
   SET price_currency = 'ARS'
 WHERE price_currency IS NULL OR TRIM(price_currency) = '';
UPDATE delivery_orders SET price_currency = UPPER(TRIM(price_currency));
UPDATE delivery_orders SET price_currency = 'ARS' WHERE price_currency NOT IN ('ARS','USD');
ALTER TABLE delivery_orders ALTER COLUMN price_currency SET DEFAULT 'ARS';
ALTER TABLE delivery_orders ALTER COLUMN price_currency SET NOT NULL;
ALTER TABLE delivery_orders DROP CONSTRAINT IF EXISTS chk_delivery_orders_price_currency;
ALTER TABLE delivery_orders
  ADD CONSTRAINT chk_delivery_orders_price_currency
  CHECK (price_currency IN ('ARS','USD'));

-- 'swap' es el cambio de equipos: una venta en la que el cliente deja equipos en parte de
-- pago (ver delivery_order_received_devices).
ALTER TABLE delivery_orders DROP CONSTRAINT IF EXISTS chk_delivery_orders_type;
ALTER TABLE delivery_orders
  ADD CONSTRAINT chk_delivery_orders_type
  CHECK (delivery_type IN ('sale','service_release','rental','demo','swap'));

ALTER TABLE delivery_orders DROP CONSTRAINT IF EXISTS chk_delivery_orders_company_key;
ALTER TABLE delivery_orders
  ADD CONSTRAINT chk_delivery_orders_company_key
  CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO'));

ALTER TABLE delivery_orders DROP CONSTRAINT IF EXISTS chk_delivery_orders_status;
ALTER TABLE delivery_orders
  ADD CONSTRAINT chk_delivery_orders_status
  CHECK (status IN ('pendiente_stock','pendiente_armado','armado_pendiente_entrega','entregado_pendiente_facturacion','entregado_no_facturable','facturado','cancelado'));

CREATE TABLE IF NOT EXISTS delivery_order_items (
  id                        TEXT PRIMARY KEY,
  order_id                  TEXT NOT NULL REFERENCES delivery_orders(id) ON DELETE CASCADE,
  ingreso_id                INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL,
  device_id                 INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
  article_code              TEXT NULL,
  article_name              TEXT NULL,
  article_requires_partida  BOOLEAN NULL,
  description               TEXT NOT NULL DEFAULT '',
  quantity                  NUMERIC NOT NULL DEFAULT 1,
  unit_price                NUMERIC NULL,
  price_currency            VARCHAR(3) NOT NULL DEFAULT 'ARS',
  discount_percent          NUMERIC(6,2) NOT NULL DEFAULT 0,
  source_text               TEXT NULL,
  partida                   TEXT NULL,
  partida_expiration_date   DATE NULL,
  stock_deposit_code        TEXT NULL,
  stock_available_quantity  NUMERIC NULL,
  stock_checked_at          TIMESTAMPTZ NULL,
  sort_order                INTEGER NOT NULL DEFAULT 0,
  remito_article_legend     TEXT NULL,
  created_at                TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_delivery_order_items_quantity CHECK (quantity > 0),
  CONSTRAINT chk_delivery_order_items_price_currency CHECK (price_currency IN ('ARS','USD')),
  CONSTRAINT chk_delivery_order_items_discount_percent CHECK (discount_percent >= 0 AND discount_percent <= 100)
);

ALTER TABLE delivery_order_items ADD COLUMN IF NOT EXISTS remito_article_legend TEXT NULL;
ALTER TABLE delivery_order_items ADD COLUMN IF NOT EXISTS ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL;
ALTER TABLE delivery_order_items ADD COLUMN IF NOT EXISTS device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL;
ALTER TABLE delivery_order_items ADD COLUMN IF NOT EXISTS article_requires_partida BOOLEAN NULL;
ALTER TABLE delivery_order_items ADD COLUMN IF NOT EXISTS price_currency VARCHAR(3) NOT NULL DEFAULT 'ARS';
UPDATE delivery_order_items doi
   SET price_currency = COALESCE(NULLIF(UPPER(TRIM(o.price_currency)), ''), 'ARS')
  FROM delivery_orders o
 WHERE o.id = doi.order_id
   AND (doi.price_currency IS NULL OR TRIM(doi.price_currency) = '');
UPDATE delivery_order_items SET price_currency = UPPER(TRIM(price_currency));
UPDATE delivery_order_items SET price_currency = 'ARS' WHERE price_currency NOT IN ('ARS','USD');
ALTER TABLE delivery_order_items ALTER COLUMN price_currency SET DEFAULT 'ARS';
ALTER TABLE delivery_order_items ALTER COLUMN price_currency SET NOT NULL;
ALTER TABLE delivery_order_items DROP CONSTRAINT IF EXISTS chk_delivery_order_items_price_currency;
ALTER TABLE delivery_order_items
  ADD CONSTRAINT chk_delivery_order_items_price_currency
  CHECK (price_currency IN ('ARS','USD'));
ALTER TABLE delivery_order_items ADD COLUMN IF NOT EXISTS discount_percent NUMERIC(6,2) NOT NULL DEFAULT 0;
UPDATE delivery_order_items SET discount_percent = 0 WHERE discount_percent IS NULL;
ALTER TABLE delivery_order_items ALTER COLUMN discount_percent SET DEFAULT 0;
ALTER TABLE delivery_order_items ALTER COLUMN discount_percent SET NOT NULL;
ALTER TABLE delivery_order_items DROP CONSTRAINT IF EXISTS chk_delivery_order_items_discount_percent;
ALTER TABLE delivery_order_items
  ADD CONSTRAINT chk_delivery_order_items_discount_percent
  CHECK (discount_percent >= 0 AND discount_percent <= 100);

CREATE TABLE IF NOT EXISTS delivery_order_item_partidas (
  id                        TEXT PRIMARY KEY,
  order_item_id             TEXT NOT NULL REFERENCES delivery_order_items(id) ON DELETE CASCADE,
  ingreso_id                INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL,
  device_id                 INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
  partida                   TEXT NOT NULL,
  assigned_quantity         NUMERIC NOT NULL DEFAULT 1,
  partida_expiration_date   DATE NULL,
  stock_deposit_code        TEXT NULL,
  stock_available_quantity  NUMERIC NULL,
  stock_checked_at          TIMESTAMPTZ NULL,
  sort_order                INTEGER NOT NULL DEFAULT 0,
  created_at                TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_delivery_order_item_partidas_quantity CHECK (assigned_quantity > 0)
);

ALTER TABLE delivery_order_item_partidas ADD COLUMN IF NOT EXISTS ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL;
ALTER TABLE delivery_order_item_partidas ADD COLUMN IF NOT EXISTS device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS bejerman_remito_groups (
  id                         TEXT PRIMARY KEY,
  company_key                TEXT NULL,
  comprobante_tipo           TEXT NOT NULL,
  comprobante_letra          TEXT NOT NULL DEFAULT 'R',
  comprobante_pto_venta      TEXT NULL,
  comprobante_numero         TEXT NULL,
  remito_number              TEXT NULL,
  customer_code              TEXT NOT NULL,
  customer_name              TEXT NOT NULL,
  seller_code                TEXT NOT NULL,
  payment_term_code          TEXT NOT NULL,
  operation_code             TEXT NOT NULL,
  deposit_code               TEXT NOT NULL,
  status                     TEXT NOT NULL DEFAULT 'pending',
  order_ids                  JSONB NOT NULL DEFAULT '[]'::jsonb,
  response_summary           JSONB NOT NULL DEFAULT '{}'::jsonb,
  correlation_key            TEXT NULL,
  attempt_count              INTEGER NOT NULL DEFAULT 0,
  last_attempt_at            TIMESTAMPTZ NULL,
  next_retry_at              TIMESTAMPTZ NULL,
  last_error                 TEXT NULL,
  created_by_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  source_created_by_user_id  TEXT NULL,
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  generated_at               TIMESTAMPTZ NULL,
  CONSTRAINT chk_bejerman_remito_groups_company_key CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO')),
  CONSTRAINT chk_bejerman_remito_groups_status CHECK (status IN ('pending','reserved','sending','sent_unknown','reconciled','failed_review','generated','failed'))
);

ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS company_key TEXT NULL;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS created_by_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS source_created_by_user_id TEXT NULL;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS correlation_key TEXT NULL;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS attempt_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ NULL;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ NULL;
ALTER TABLE bejerman_remito_groups ADD COLUMN IF NOT EXISTS last_error TEXT NULL;
ALTER TABLE bejerman_remito_groups DROP CONSTRAINT IF EXISTS chk_bejerman_remito_groups_company_key;
ALTER TABLE bejerman_remito_groups
  ADD CONSTRAINT chk_bejerman_remito_groups_company_key
  CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO'));
ALTER TABLE bejerman_remito_groups DROP CONSTRAINT IF EXISTS chk_bejerman_remito_groups_status;
ALTER TABLE bejerman_remito_groups
  ADD CONSTRAINT chk_bejerman_remito_groups_status
  CHECK (status IN ('pending','reserved','sending','sent_unknown','reconciled','failed_review','generated','failed'));

CREATE TABLE IF NOT EXISTS delivery_order_remito_links (
  id                 TEXT PRIMARY KEY,
  order_id           TEXT NOT NULL REFERENCES delivery_orders(id) ON DELETE CASCADE,
  remito_group_id     TEXT NOT NULL REFERENCES bejerman_remito_groups(id) ON DELETE CASCADE,
  batch_id            TEXT NOT NULL,
  sequence            INTEGER NOT NULL DEFAULT 1,
  expected_count      INTEGER NOT NULL DEFAULT 1,
  allocation_status   TEXT NOT NULL DEFAULT 'external_unknown',
  created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_delivery_order_remito_links_sequence CHECK (sequence > 0),
  CONSTRAINT chk_delivery_order_remito_links_expected_count CHECK (expected_count > 0),
  CONSTRAINT chk_delivery_order_remito_links_sequence_range CHECK (sequence <= expected_count),
  CONSTRAINT chk_delivery_order_remito_links_allocation_status
    CHECK (allocation_status IN ('known','external_unknown')),
  CONSTRAINT uq_delivery_order_remito_links_order_group
    UNIQUE (order_id, remito_group_id),
  CONSTRAINT uq_delivery_order_remito_links_order_batch_sequence
    UNIQUE (order_id, batch_id, sequence)
);

CREATE TABLE IF NOT EXISTS delivery_order_remito_item_allocations (
  id                       TEXT PRIMARY KEY,
  link_id                  TEXT NOT NULL REFERENCES delivery_order_remito_links(id) ON DELETE CASCADE,
  order_item_id            TEXT NOT NULL REFERENCES delivery_order_items(id) ON DELETE CASCADE,
  order_item_partida_id    TEXT NULL REFERENCES delivery_order_item_partidas(id) ON DELETE CASCADE,
  assigned_quantity        NUMERIC NOT NULL,
  sort_order               INTEGER NOT NULL DEFAULT 0,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_delivery_order_remito_allocations_quantity CHECK (assigned_quantity > 0),
  CONSTRAINT chk_delivery_order_remito_allocations_sort_order CHECK (sort_order >= 0)
);

-- Backfill idempotente de la proyección singular histórica.
INSERT INTO delivery_order_remito_links (
  id, order_id, remito_group_id, batch_id, sequence,
  expected_count, allocation_status, created_at, updated_at
)
SELECT
  'dorl-' || md5(o.id || ':' || o.bejerman_remito_group_id),
  o.id,
  o.bejerman_remito_group_id,
  o.bejerman_remito_group_id,
  1,
  1,
  CASE
    WHEN LOWER(COALESCE(
      NULLIF(BTRIM(g.response_summary ->> 'documentMode'), ''),
      NULLIF(BTRIM(g.response_summary ->> 'document_mode'), ''),
      NULLIF(BTRIM(g.response_summary ->> 'mode'), ''),
      ''
    )) IN ('existing', 'existente')
    THEN 'external_unknown'
    ELSE 'known'
  END,
  COALESCE(g.created_at, o.created_at, CURRENT_TIMESTAMP),
  CURRENT_TIMESTAMP
FROM delivery_orders AS o
JOIN bejerman_remito_groups AS g
  ON g.id = o.bejerman_remito_group_id
WHERE NULLIF(BTRIM(o.bejerman_remito_group_id), '') IS NOT NULL
ON CONFLICT (order_id, remito_group_id) DO NOTHING;

-- Corrige applies previos que trataron como conocida la distribución de un
-- remito existente asociado mediante la proyección singular histórica.
WITH corrected_existing_links AS (
  UPDATE delivery_order_remito_links AS link
     SET allocation_status = 'external_unknown',
         updated_at = CURRENT_TIMESTAMP
    FROM delivery_orders AS legacy_order,
         bejerman_remito_groups AS remito_group
   WHERE legacy_order.id = link.order_id
     AND legacy_order.bejerman_remito_group_id = link.remito_group_id
     AND remito_group.id = link.remito_group_id
     AND link.batch_id = link.remito_group_id
     AND link.sequence = 1
     AND link.expected_count = 1
     AND LOWER(COALESCE(
       NULLIF(BTRIM(remito_group.response_summary ->> 'documentMode'), ''),
       NULLIF(BTRIM(remito_group.response_summary ->> 'document_mode'), ''),
       NULLIF(BTRIM(remito_group.response_summary ->> 'mode'), ''),
       ''
     )) IN ('existing', 'existente')
     AND (
       link.allocation_status <> 'external_unknown'
       OR EXISTS (
         SELECT 1
           FROM delivery_order_remito_item_allocations AS allocation
          WHERE allocation.link_id = link.id
       )
     )
  RETURNING link.id
)
DELETE FROM delivery_order_remito_item_allocations AS allocation
 USING corrected_existing_links AS corrected
 WHERE allocation.link_id = corrected.id;

-- Si las partidas explican exactamente la cantidad del artículo se conserva
-- ese detalle. En cualquier inconsistencia histórica se asigna la cantidad
-- completa a nivel artículo para no inventar una distribución por partida.
WITH single_links AS (
  SELECT l.id AS link_id, l.order_id
    FROM delivery_order_remito_links AS l
    JOIN delivery_orders AS legacy_order
      ON legacy_order.id = l.order_id
     AND legacy_order.bejerman_remito_group_id = l.remito_group_id
   WHERE l.allocation_status = 'known'
     AND l.batch_id = l.remito_group_id
     AND l.sequence = 1
     AND l.expected_count = 1
     AND (
     SELECT COUNT(*)
       FROM delivery_order_remito_links AS sibling
      WHERE sibling.order_id = l.order_id
   ) = 1
),
partida_totals AS (
  SELECT p.order_item_id,
         COUNT(*) AS partida_count,
         COALESCE(SUM(p.assigned_quantity), 0) AS assigned_quantity
    FROM delivery_order_item_partidas AS p
   GROUP BY p.order_item_id
)
INSERT INTO delivery_order_remito_item_allocations (
  id, link_id, order_item_id, order_item_partida_id,
  assigned_quantity, sort_order, created_at, updated_at
)
SELECT
  'doria-' || md5(sl.link_id || ':' || item.id || ':item'),
  sl.link_id,
  item.id,
  NULL,
  item.quantity,
  item.sort_order,
  COALESCE(item.created_at, CURRENT_TIMESTAMP),
  CURRENT_TIMESTAMP
FROM single_links AS sl
JOIN delivery_order_items AS item ON item.order_id = sl.order_id
LEFT JOIN partida_totals AS total ON total.order_item_id = item.id
WHERE COALESCE(total.partida_count, 0) = 0
   OR total.assigned_quantity <> item.quantity
ON CONFLICT DO NOTHING;

WITH single_links AS (
  SELECT l.id AS link_id, l.order_id
    FROM delivery_order_remito_links AS l
    JOIN delivery_orders AS legacy_order
      ON legacy_order.id = l.order_id
     AND legacy_order.bejerman_remito_group_id = l.remito_group_id
   WHERE l.allocation_status = 'known'
     AND l.batch_id = l.remito_group_id
     AND l.sequence = 1
     AND l.expected_count = 1
     AND (
     SELECT COUNT(*)
       FROM delivery_order_remito_links AS sibling
      WHERE sibling.order_id = l.order_id
   ) = 1
),
partida_totals AS (
  SELECT p.order_item_id,
         COUNT(*) AS partida_count,
         COALESCE(SUM(p.assigned_quantity), 0) AS assigned_quantity
    FROM delivery_order_item_partidas AS p
   GROUP BY p.order_item_id
)
INSERT INTO delivery_order_remito_item_allocations (
  id, link_id, order_item_id, order_item_partida_id,
  assigned_quantity, sort_order, created_at, updated_at
)
SELECT
  'doria-' || md5(sl.link_id || ':' || item.id || ':' || partida.id),
  sl.link_id,
  item.id,
  partida.id,
  partida.assigned_quantity,
  partida.sort_order,
  COALESCE(partida.created_at, item.created_at, CURRENT_TIMESTAMP),
  CURRENT_TIMESTAMP
FROM single_links AS sl
JOIN delivery_order_items AS item ON item.order_id = sl.order_id
JOIN partida_totals AS total
  ON total.order_item_id = item.id
 AND total.partida_count > 0
 AND total.assigned_quantity = item.quantity
JOIN delivery_order_item_partidas AS partida
  ON partida.order_item_id = item.id
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS bejerman_pdf_requests (
  document_key                 TEXT PRIMARY KEY,
  remito_group_id              TEXT NULL REFERENCES bejerman_remito_groups(id) ON DELETE SET NULL,
  actor_user_id                INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  company_key                  TEXT NOT NULL,
  customer_code               TEXT NOT NULL DEFAULT '',
  tipo                         TEXT NOT NULL,
  letra                        TEXT NOT NULL,
  pto_venta                    TEXT NOT NULL,
  numero                       TEXT NOT NULL,
  issue_date                   DATE NOT NULL,
  state                        TEXT NOT NULL DEFAULT 'queued',
  generation_attempt_count     INTEGER NOT NULL DEFAULT 0,
  generation_requested_at      TIMESTAMPTZ NULL,
  regeneration_count           INTEGER NOT NULL DEFAULT 0,
  last_regenerated_at          TIMESTAMPTZ NULL,
  lease_expires_at             TIMESTAMPTZ NULL,
  deadline_at                  TIMESTAMPTZ NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '10 minutes'),
  next_folder_check_at         TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ready_at                     TIMESTAMPTZ NULL,
  remote_path                  TEXT NULL,
  pdf_payload                  BYTEA NULL,
  payload_sha256               TEXT NULL,
  last_error_code              TEXT NULL,
  last_error_detail            TEXT NULL,
  created_at                   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_pdf_requests_document_key
    CHECK (NULLIF(TRIM(document_key), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_requests_company_key
    CHECK (NULLIF(TRIM(company_key), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_requests_tipo
    CHECK (NULLIF(TRIM(tipo), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_requests_letra
    CHECK (NULLIF(TRIM(letra), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_requests_pto_venta
    CHECK (NULLIF(TRIM(pto_venta), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_requests_numero
    CHECK (NULLIF(TRIM(numero), '') IS NOT NULL),
  CONSTRAINT chk_bejerman_pdf_requests_state
    CHECK (state IN ('queued','requesting','waiting_sdk','waiting_folder','ready_direct','ready_folder','failed')),
  CONSTRAINT chk_bejerman_pdf_requests_generation_attempts
    CHECK (generation_attempt_count BETWEEN 0 AND 1)
);

ALTER TABLE bejerman_pdf_requests
  ADD COLUMN IF NOT EXISTS customer_code TEXT NOT NULL DEFAULT '';
UPDATE bejerman_pdf_requests AS request
   SET customer_code = COALESCE(NULLIF(TRIM(remito.customer_code), ''), '')
  FROM bejerman_remito_groups AS remito
 WHERE request.remito_group_id = remito.id
   AND NULLIF(TRIM(request.customer_code), '') IS NULL;
ALTER TABLE bejerman_pdf_requests
  DROP CONSTRAINT IF EXISTS chk_bejerman_pdf_requests_state;
ALTER TABLE bejerman_pdf_requests
  ADD CONSTRAINT chk_bejerman_pdf_requests_state
  CHECK (state IN ('queued','requesting','waiting_sdk','waiting_folder','ready_direct','ready_folder','failed'));

-- Reencolado: `generation_attempt_count` sigue acotado a 0..1 porque cuenta los
-- intentos *dentro de un ciclo*. Reencolar abre un ciclo nuevo (lo vuelve a 0) y
-- suma uno a `regeneration_count`, así que Bejerman nunca recibe dos
-- WS_GenerarComprobantePDF por el mismo ciclo, pero un PDF trabado deja de ser
-- irrecuperable.
ALTER TABLE bejerman_pdf_requests
  ADD COLUMN IF NOT EXISTS regeneration_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE bejerman_pdf_requests
  ADD COLUMN IF NOT EXISTS last_regenerated_at TIMESTAMPTZ NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_pdf_requests_document
  ON bejerman_pdf_requests(company_key, tipo, letra, pto_venta, numero, issue_date);
DROP INDEX IF EXISTS ix_bejerman_pdf_requests_state_next_check;
CREATE INDEX ix_bejerman_pdf_requests_state_next_check
  ON bejerman_pdf_requests(state, next_folder_check_at, created_at)
  WHERE state IN ('queued','requesting','waiting_sdk','waiting_folder','ready_direct');
CREATE INDEX IF NOT EXISTS ix_bejerman_pdf_requests_group
  ON bejerman_pdf_requests(remito_group_id)
  WHERE remito_group_id IS NOT NULL;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_pdf_requests_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_pdf_requests_set_updated_at
    BEFORE UPDATE ON bejerman_pdf_requests
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

-- Latido del worker de PDF. Lo escribe el propio loop (no un hilo aparte: un hilo
-- seguiría latiendo con el loop colgado en un socket SSH muerto). El worker declara
-- su propia ventana de validez en `beat_expires_at`, así la API no tiene que
-- adivinar un umbral contra un tick legítimo que puede durar minutos.
-- Sin FK a propósito: tiene que poder aplicarse suelta y no bloquear nunca.
CREATE TABLE IF NOT EXISTS bejerman_worker_heartbeats (
  worker_key            TEXT PRIMARY KEY,
  instance_id           TEXT NOT NULL DEFAULT '',
  hostname              TEXT NOT NULL DEFAULT '',
  pid                   INTEGER NULL,
  started_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_beat_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  beat_expires_at       TIMESTAMPTZ NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '5 minutes'),
  stage                 TEXT NOT NULL DEFAULT '',
  current_document_key  TEXT NULL,
  tick_count            BIGINT NOT NULL DEFAULT 0,
  last_error_detail     TEXT NULL,
  created_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_worker_heartbeats_key
    CHECK (NULLIF(TRIM(worker_key), '') IS NOT NULL)
);

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_worker_heartbeats_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_worker_heartbeats_set_updated_at
    BEFORE UPDATE ON bejerman_worker_heartbeats
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

UPDATE delivery_orders AS o
   SET status = 'entregado_no_facturable'
  FROM bejerman_remito_groups AS g
 WHERE o.bejerman_remito_group_id = g.id
   AND o.status = 'entregado_pendiente_facturacion'
   AND UPPER(COALESCE(
         NULLIF(g.comprobante_tipo, ''),
         NULLIF(g.response_summary -> 'profile' ->> 'type', ''),
         NULLIF(g.response_summary ->> 'comprobanteTipo', '')
       )) IS DISTINCT FROM 'RT';

UPDATE bejerman_remito_groups AS g
   SET response_summary = jsonb_set(
         COALESCE(g.response_summary, '{}'::jsonb),
         '{billingRequired}',
         'false'::jsonb,
         true
       )
 WHERE UPPER(COALESCE(
         NULLIF(g.comprobante_tipo, ''),
         NULLIF(g.response_summary -> 'profile' ->> 'type', ''),
         NULLIF(g.response_summary ->> 'comprobanteTipo', '')
       )) IS DISTINCT FROM 'RT'
   AND COALESCE(g.response_summary ->> 'billingRequired', '') IS DISTINCT FROM 'false';

CREATE TABLE IF NOT EXISTS bejerman_integration_attempts (
  id                BIGSERIAL PRIMARY KEY,
  group_id          TEXT NOT NULL REFERENCES bejerman_remito_groups(id) ON DELETE CASCADE,
  order_ids         JSONB NOT NULL DEFAULT '[]'::jsonb,
  actor_user_id     INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  phase             TEXT NOT NULL,
  status            TEXT NOT NULL DEFAULT 'recorded',
  attempt_number    INTEGER NOT NULL DEFAULT 1,
  request_payload   JSONB NOT NULL DEFAULT '{}'::jsonb,
  response_payload  JSONB NOT NULL DEFAULT '{}'::jsonb,
  error_message     TEXT NULL,
  recovery_payload  JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS delivery_order_events (
  id                    BIGSERIAL PRIMARY KEY,
  order_id              TEXT NOT NULL REFERENCES delivery_orders(id) ON DELETE CASCADE,
  actor_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  source_actor_user_id  TEXT NULL,
  event_type            TEXT NOT NULL,
  note                  TEXT NULL,
  metadata              JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Cambio de equipos: equipos del cliente que SEPID recibe en parte de pago dentro de una
-- orden 'swap'. Mientras la orden está abierta, la fila reserva la OS (el índice único
-- parcial impide que la misma OS entre en dos cambios). Al confirmarse el RT se aplica la
-- toma (propiedad, stock y estado de la OS) y queda registrada en `applied_at`.
-- `discarded_at` libera la reserva cuando la orden se cancela o el equipo se quita de ella.
CREATE TABLE IF NOT EXISTS delivery_order_received_devices (
  id                         TEXT PRIMARY KEY,
  order_id                   TEXT NOT NULL REFERENCES delivery_orders(id) ON DELETE CASCADE,
  ingreso_id                 INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE RESTRICT,
  device_id                  INTEGER NOT NULL REFERENCES devices(id) ON DELETE RESTRICT,
  equipment_label            TEXT NOT NULL DEFAULT '',
  equipment_serial           TEXT NOT NULL DEFAULT '',
  equipment_internal_number  TEXT NULL,
  destino                    TEXT NULL,
  numero_interno_mg          TEXT NULL,
  destino_definido_por       INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  destino_definido_at        TIMESTAMPTZ NULL,
  sort_order                 INTEGER NOT NULL DEFAULT 0,
  applied_at                 TIMESTAMPTZ NULL,
  applied_remito_number      TEXT NULL,
  apply_error                TEXT NULL,
  apply_attempts             INTEGER NOT NULL DEFAULT 0,
  discarded_at               TIMESTAMPTZ NULL,
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_delivery_order_received_devices_destino
    CHECK (destino IS NULL OR destino IN ('mg','venta','desguace')),
  CONSTRAINT chk_delivery_order_received_devices_applied_destino
    CHECK (applied_at IS NULL OR destino IS NOT NULL),
  CONSTRAINT chk_delivery_order_received_devices_attempts
    CHECK (apply_attempts >= 0)
);

DO $$ BEGIN
  ALTER TABLE delivery_orders
    ADD CONSTRAINT fk_delivery_orders_remito_group
    FOREIGN KEY (bejerman_remito_group_id)
    REFERENCES bejerman_remito_groups(id)
    ON DELETE SET NULL
    DEFERRABLE INITIALLY DEFERRED;
EXCEPTION
  WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE delivery_orders
    ADD CONSTRAINT uq_delivery_orders_external_source
    UNIQUE (source_system, source_external_id);
EXCEPTION
  WHEN duplicate_table THEN NULL;
  WHEN duplicate_object THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS ix_delivery_orders_status_priority ON delivery_orders(status, priority, order_date DESC);
CREATE INDEX IF NOT EXISTS ix_delivery_orders_customer ON delivery_orders(customer_id, status, order_date DESC);
CREATE INDEX IF NOT EXISTS ix_delivery_orders_bejerman_customer_code ON delivery_orders(bejerman_customer_code);
CREATE INDEX IF NOT EXISTS ix_delivery_orders_company_key ON delivery_orders(company_key, status, order_date DESC);
CREATE INDEX IF NOT EXISTS ix_delivery_orders_delivery_type ON delivery_orders(delivery_type, status, order_date DESC);
CREATE INDEX IF NOT EXISTS ix_delivery_orders_remito_group ON delivery_orders(bejerman_remito_group_id);
CREATE INDEX IF NOT EXISTS ix_delivery_orders_ingreso ON delivery_orders(ingreso_id) WHERE ingreso_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_orders_billing_postponed_until
  ON delivery_orders(billing_postponed_until)
  WHERE billing_postponed_until IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_items_order ON delivery_order_items(order_id, sort_order);
CREATE INDEX IF NOT EXISTS ix_delivery_order_items_article ON delivery_order_items(article_code);
CREATE INDEX IF NOT EXISTS ix_delivery_order_items_ingreso ON delivery_order_items(ingreso_id) WHERE ingreso_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_items_device ON delivery_order_items(device_id) WHERE device_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_item_partidas_item ON delivery_order_item_partidas(order_item_id, sort_order, created_at);
CREATE INDEX IF NOT EXISTS ix_delivery_order_item_partidas_ingreso ON delivery_order_item_partidas(ingreso_id) WHERE ingreso_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_item_partidas_device ON delivery_order_item_partidas(device_id) WHERE device_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_links_group
  ON delivery_order_remito_links(remito_group_id);
CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_links_order_batch
  ON delivery_order_remito_links(order_id, batch_id, sequence);
CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_allocations_link
  ON delivery_order_remito_item_allocations(link_id, sort_order, id);
CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_allocations_item
  ON delivery_order_remito_item_allocations(order_item_id);
CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_allocations_partida
  ON delivery_order_remito_item_allocations(order_item_partida_id)
  WHERE order_item_partida_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_order_remito_allocations_partida
  ON delivery_order_remito_item_allocations(link_id, order_item_id, order_item_partida_id)
  WHERE order_item_partida_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_order_remito_allocations_item_without_partida
  ON delivery_order_remito_item_allocations(link_id, order_item_id)
  WHERE order_item_partida_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_events_order ON delivery_order_events(order_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_order_received_devices_active_ingreso
  ON delivery_order_received_devices(ingreso_id)
  WHERE discarded_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_delivery_order_received_devices_order
  ON delivery_order_received_devices(order_id, sort_order);
CREATE INDEX IF NOT EXISTS ix_bejerman_remito_groups_status ON bejerman_remito_groups(status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_remito_groups_company_key ON bejerman_remito_groups(company_key, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_remito_groups_customer ON bejerman_remito_groups(customer_code, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_integration_attempts_group ON bejerman_integration_attempts(group_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_integration_attempts_phase ON bejerman_integration_attempts(phase, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_integration_attempts_created_at ON bejerman_integration_attempts(created_at DESC);
CREATE INDEX IF NOT EXISTS ix_users_bejerman_seller_code ON users(bejerman_seller_code);
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_bejerman_seller_code_ci
  ON users ((UPPER(TRIM(bejerman_seller_code))))
  WHERE NULLIF(TRIM(bejerman_seller_code), '') IS NOT NULL;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_delivery_orders_set_updated_at') THEN
    CREATE TRIGGER trg_delivery_orders_set_updated_at
    BEFORE UPDATE ON delivery_orders
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_delivery_order_items_set_updated_at') THEN
    CREATE TRIGGER trg_delivery_order_items_set_updated_at
    BEFORE UPDATE ON delivery_order_items
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_delivery_order_item_partidas_set_updated_at') THEN
    CREATE TRIGGER trg_delivery_order_item_partidas_set_updated_at
    BEFORE UPDATE ON delivery_order_item_partidas
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_delivery_order_remito_links_set_updated_at') THEN
    CREATE TRIGGER trg_delivery_order_remito_links_set_updated_at
    BEFORE UPDATE ON delivery_order_remito_links
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_delivery_order_remito_allocations_set_updated_at') THEN
    CREATE TRIGGER trg_delivery_order_remito_allocations_set_updated_at
    BEFORE UPDATE ON delivery_order_remito_item_allocations
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_delivery_order_received_devices_set_updated_at') THEN
    CREATE TRIGGER trg_delivery_order_received_devices_set_updated_at
    BEFORE UPDATE ON delivery_order_received_devices
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

-- NEXORA: hoja de ruta para entregas y tareas de logística.
CREATE TABLE IF NOT EXISTS route_locations (
  id              BIGSERIAL PRIMARY KEY,
  name_key        TEXT NOT NULL,
  address_key     TEXT NOT NULL DEFAULT '',
  customer_id     BIGINT NULL,
  name            TEXT NOT NULL,
  address         TEXT NOT NULL DEFAULT '',
  notes           TEXT NULL,
  active          BOOLEAN NOT NULL DEFAULT TRUE,
  last_used_at    TIMESTAMPTZ NULL,
  usage_count     INTEGER NOT NULL DEFAULT 0,
  source_system   TEXT NOT NULL DEFAULT 'nexora',
  source_sheet    TEXT NULL,
  source_row      INTEGER NULL,
  metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_route_locations_name
    CHECK (NULLIF(TRIM(name), '') IS NOT NULL),
  CONSTRAINT chk_route_locations_name_key
    CHECK (NULLIF(TRIM(name_key), '') IS NOT NULL)
);

ALTER TABLE route_locations
  ADD COLUMN IF NOT EXISTS address_key TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS customer_id BIGINT NULL,
  ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE,
  ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMPTZ NULL,
  ADD COLUMN IF NOT EXISTS usage_count INTEGER NOT NULL DEFAULT 0;

UPDATE route_locations
   SET address_key = UPPER(REGEXP_REPLACE(TRIM(COALESCE(address, '')), '\s+', ' ', 'g'))
 WHERE address_key IS NULL OR address_key = '';

UPDATE route_locations
   SET active = TRUE
 WHERE active IS NULL;

UPDATE route_locations
   SET usage_count = 0
 WHERE usage_count IS NULL;

DO $$ BEGIN
  IF NOT EXISTS (
    SELECT 1
      FROM pg_constraint
     WHERE conname = 'fk_route_locations_customer'
  ) THEN
    ALTER TABLE route_locations
      ADD CONSTRAINT fk_route_locations_customer
      FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE SET NULL;
  END IF;
END $$;

DROP INDEX IF EXISTS uq_route_locations_name_key;
CREATE UNIQUE INDEX IF NOT EXISTS uq_route_locations_name_address_key
  ON route_locations(name_key, address_key);
CREATE INDEX IF NOT EXISTS ix_route_locations_search
  ON route_locations USING gin (
    to_tsvector('simple', COALESCE(name, '') || ' ' || COALESCE(address, ''))
  );
CREATE INDEX IF NOT EXISTS ix_route_locations_customer
  ON route_locations(customer_id)
  WHERE customer_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_route_locations_active
  ON route_locations(active, updated_at DESC);

CREATE TABLE IF NOT EXISTS route_stops (
  id                    TEXT PRIMARY KEY,
  route_date            DATE NOT NULL,
  requested_date        DATE NULL,
  requester_name        TEXT NOT NULL DEFAULT '',
  time_window           TEXT NOT NULL DEFAULT '',
  location_id           BIGINT NULL REFERENCES route_locations(id) ON DELETE SET NULL,
  place_name            TEXT NOT NULL DEFAULT '',
  address               TEXT NOT NULL DEFAULT '',
  task                  TEXT NOT NULL DEFAULT '',
  sort_order            INTEGER NOT NULL DEFAULT 0,
  status                TEXT NOT NULL DEFAULT 'pendiente',
  delivery_order_id     TEXT NULL REFERENCES delivery_orders(id) ON DELETE SET NULL,
  source_system         TEXT NOT NULL DEFAULT 'nexora',
  source_sheet          TEXT NULL,
  source_row            INTEGER NULL,
  metadata              JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_by_user_id    INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by_user_id    INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  completed_by_user_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  postponed_by_user_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  cancelled_by_user_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  completed_note        TEXT NULL,
  postpone_note         TEXT NULL,
  cancelled_note        TEXT NULL,
  created_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at          TIMESTAMPTZ NULL,
  postponed_at          TIMESTAMPTZ NULL,
  cancelled_at          TIMESTAMPTZ NULL,
  CONSTRAINT chk_route_stops_status
    CHECK (status IN ('pendiente','completado','pospuesto','cancelado')),
  CONSTRAINT chk_route_stops_content
    CHECK (
      NULLIF(TRIM(COALESCE(place_name, '')), '') IS NOT NULL
      OR NULLIF(TRIM(COALESCE(task, '')), '') IS NOT NULL
    ),
  CONSTRAINT uq_route_stops_source UNIQUE (source_system, source_sheet, source_row)
);

CREATE INDEX IF NOT EXISTS ix_route_stops_route_date_status
  ON route_stops(route_date, status, sort_order, created_at);
CREATE INDEX IF NOT EXISTS ix_route_stops_delivery_order
  ON route_stops(delivery_order_id)
  WHERE delivery_order_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_route_stops_active_delivery_order
  ON route_stops(delivery_order_id)
  WHERE delivery_order_id IS NOT NULL
    AND status IN ('pendiente','pospuesto');

CREATE TABLE IF NOT EXISTS route_stop_events (
  id             BIGSERIAL PRIMARY KEY,
  stop_id        TEXT NOT NULL REFERENCES route_stops(id) ON DELETE CASCADE,
  actor_user_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  event_type     TEXT NOT NULL,
  note           TEXT NULL,
  metadata       JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_route_stop_events_type
    CHECK (NULLIF(TRIM(event_type), '') IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS ix_route_stop_events_stop
  ON route_stop_events(stop_id, created_at, id);

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_route_locations_set_updated_at') THEN
    CREATE TRIGGER trg_route_locations_set_updated_at
    BEFORE UPDATE ON route_locations
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_route_stops_set_updated_at') THEN
    CREATE TRIGGER trg_route_stops_set_updated_at
    BEFORE UPDATE ON route_stops
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS bejerman_purchase_entries (
  id                         TEXT PRIMARY KEY,
  company_key                TEXT NOT NULL DEFAULT 'SEPID',
  status                     TEXT NOT NULL DEFAULT 'draft',
  comprobante_tipo           TEXT NOT NULL DEFAULT 'RT',
  comprobante_letra          TEXT NOT NULL DEFAULT 'R',
  comprobante_pto_venta      TEXT NOT NULL DEFAULT '',
  comprobante_numero         TEXT NOT NULL DEFAULT '',
  remito_number              TEXT NULL,
  supplier_code              TEXT NOT NULL DEFAULT '',
  supplier_code_raw          TEXT NOT NULL DEFAULT '',
  supplier_name              TEXT NOT NULL DEFAULT '',
  supplier_tax_id            TEXT NOT NULL DEFAULT '',
  supplier_snapshot          JSONB NOT NULL DEFAULT '{}'::jsonb,
  payment_term_code          TEXT NOT NULL DEFAULT '',
  issue_date                 DATE NOT NULL DEFAULT CURRENT_DATE,
  accounting_date            DATE NULL,
  ddjj_date                  DATE NULL,
  operation_code             TEXT NOT NULL DEFAULT 'MC',
  deposit_code               TEXT NOT NULL DEFAULT 'VAL',
  notes                      TEXT NOT NULL DEFAULT '',
  total_quantity             NUMERIC(14,4) NOT NULL DEFAULT 0,
  total_value                NUMERIC(14,2) NOT NULL DEFAULT 0,
  request_payload            JSONB NOT NULL DEFAULT '{}'::jsonb,
  response_payload           JSONB NOT NULL DEFAULT '{}'::jsonb,
  last_error                 TEXT NULL,
  attempt_count              INTEGER NOT NULL DEFAULT 0,
  last_attempt_at            TIMESTAMPTZ NULL,
  request_fingerprint        VARCHAR(64) NOT NULL DEFAULT '',
  created_by_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  generated_by_user_id       INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  generated_at               TIMESTAMPTZ NULL,
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_purchase_entries_status CHECK (status IN ('draft','validated','running','verifying','generated','failed','failed_review','cancelled')),
  CONSTRAINT chk_bejerman_purchase_entries_company CHECK (company_key = 'SEPID'),
  CONSTRAINT chk_bejerman_purchase_entries_type CHECK (comprobante_tipo = 'RT'),
  CONSTRAINT chk_bejerman_purchase_entries_operation CHECK (operation_code = 'MC'),
  CONSTRAINT chk_bejerman_purchase_entries_totals CHECK (total_quantity >= 0 AND total_value >= 0)
);

ALTER TABLE bejerman_purchase_entries
  ADD COLUMN IF NOT EXISTS attempt_count INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ NULL,
  ADD COLUMN IF NOT EXISTS request_fingerprint VARCHAR(64) NOT NULL DEFAULT '';

UPDATE bejerman_purchase_entries
   SET attempt_count = 0
 WHERE attempt_count IS NULL;

UPDATE bejerman_purchase_entries
   SET request_fingerprint = ''
 WHERE request_fingerprint IS NULL;

ALTER TABLE bejerman_purchase_entries
  ALTER COLUMN attempt_count SET DEFAULT 0,
  ALTER COLUMN attempt_count SET NOT NULL,
  ALTER COLUMN request_fingerprint SET DEFAULT '',
  ALTER COLUMN request_fingerprint SET NOT NULL;

ALTER TABLE bejerman_purchase_entries
  DROP CONSTRAINT IF EXISTS chk_bejerman_purchase_entries_status;

ALTER TABLE bejerman_purchase_entries
  ADD CONSTRAINT chk_bejerman_purchase_entries_status
  CHECK (status IN ('draft','validated','running','verifying','generated','failed','failed_review','cancelled'));

CREATE TABLE IF NOT EXISTS bejerman_purchase_entry_lines (
  id                         TEXT PRIMARY KEY,
  entry_id                   TEXT NOT NULL REFERENCES bejerman_purchase_entries(id) ON DELETE CASCADE,
  article_code               TEXT NOT NULL,
  article_description        TEXT NOT NULL DEFAULT '',
  default_conversion_factor  NUMERIC(14,4) NOT NULL DEFAULT 1,
  default_unit_value         NUMERIC(14,2) NOT NULL DEFAULT 0,
  deposit_code               TEXT NOT NULL DEFAULT 'VAL',
  sort_order                 INTEGER NOT NULL DEFAULT 0,
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_purchase_lines_factor CHECK (default_conversion_factor > 0),
  CONSTRAINT chk_bejerman_purchase_lines_value CHECK (default_unit_value >= 0)
);

CREATE TABLE IF NOT EXISTS bejerman_purchase_entry_scans (
  id                         TEXT PRIMARY KEY,
  entry_id                   TEXT NOT NULL REFERENCES bejerman_purchase_entries(id) ON DELETE CASCADE,
  line_id                    TEXT NOT NULL REFERENCES bejerman_purchase_entry_lines(id) ON DELETE CASCADE,
  barcode                    TEXT NOT NULL DEFAULT '',
  barcode_norm               TEXT NOT NULL DEFAULT '',
  article_code               TEXT NOT NULL DEFAULT '',
  article_description        TEXT NOT NULL DEFAULT '',
  conversion_factor          NUMERIC(14,4) NOT NULL DEFAULT 1,
  unit_value                 NUMERIC(14,2) NOT NULL DEFAULT 0,
  total_value                NUMERIC(14,2) NOT NULL DEFAULT 0,
  is_manual_quantity         BOOLEAN NOT NULL DEFAULT FALSE,
  note                       TEXT NOT NULL DEFAULT '',
  sort_order                 INTEGER NOT NULL DEFAULT 0,
  scanned_by_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_bejerman_purchase_scans_factor CHECK (conversion_factor > 0),
  CONSTRAINT chk_bejerman_purchase_scans_values CHECK (unit_value >= 0 AND total_value >= 0)
);

CREATE TABLE IF NOT EXISTS bejerman_purchase_entry_events (
  id                         BIGSERIAL PRIMARY KEY,
  entry_id                   TEXT NOT NULL REFERENCES bejerman_purchase_entries(id) ON DELETE CASCADE,
  actor_user_id              INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  event_type                 TEXT NOT NULL,
  note                       TEXT NOT NULL DEFAULT '',
  metadata                   JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_entries_status
  ON bejerman_purchase_entries(status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_entries_document
  ON bejerman_purchase_entries(company_key, supplier_code, comprobante_tipo, comprobante_letra, comprobante_pto_venta, comprobante_numero);
CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_lines_entry
  ON bejerman_purchase_entry_lines(entry_id, sort_order);
CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_scans_entry
  ON bejerman_purchase_entry_scans(entry_id, sort_order);
CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_scans_line
  ON bejerman_purchase_entry_scans(line_id, sort_order);
CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_scans_barcode_norm
  ON bejerman_purchase_entry_scans(barcode_norm)
  WHERE barcode_norm <> '';
CREATE INDEX IF NOT EXISTS ix_bejerman_purchase_events_entry
  ON bejerman_purchase_entry_events(entry_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_purchase_entry_scans_barcode
  ON bejerman_purchase_entry_scans(entry_id, barcode_norm)
  WHERE barcode_norm <> '';
DROP INDEX IF EXISTS uq_bejerman_purchase_entries_document_active;
CREATE UNIQUE INDEX uq_bejerman_purchase_entries_document_active
  ON bejerman_purchase_entries(company_key, supplier_code, comprobante_tipo, comprobante_letra, comprobante_pto_venta, comprobante_numero)
  WHERE status IN ('running','verifying','generated','failed_review') AND supplier_code <> '' AND comprobante_numero <> '';

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_purchase_entries_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_purchase_entries_set_updated_at
    BEFORE UPDATE ON bejerman_purchase_entries
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_purchase_lines_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_purchase_lines_set_updated_at
    BEFORE UPDATE ON bejerman_purchase_entry_lines
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_purchase_scans_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_purchase_scans_set_updated_at
    BEFORE UPDATE ON bejerman_purchase_entry_scans
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS ingreso_historical_corrections (
  id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id      INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  accion          TEXT NOT NULL CHECK (accion IN ('entrega','alta_alquiler','baja_alquiler','baja_ingreso','alta_ingreso')),
  fecha_efectiva  TIMESTAMPTZ NOT NULL,
  motivo          TEXT NOT NULL,
  payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
  notificar       BOOLEAN NOT NULL DEFAULT TRUE,
  usuario_id      INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ingreso_hist_corr_ingreso_fecha
  ON ingreso_historical_corrections (ingreso_id, fecha_efectiva DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_ingreso_hist_corr_created_at
  ON ingreso_historical_corrections (created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS ingreso_media (
  id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id     INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  usuario_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  storage_path   TEXT NOT NULL,
  thumbnail_path TEXT NOT NULL,
  original_name  TEXT,
  mime_type      VARCHAR(80) NOT NULL,
  size_bytes     BIGINT NOT NULL,
  width          INTEGER NOT NULL,
  height         INTEGER NOT NULL,
  comentario     TEXT,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Solicitudes de asignación de técnico (simple, una fila por solicitud)
CREATE TABLE IF NOT EXISTS ingreso_tests (
  id                   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id           INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  template_key         TEXT NOT NULL,
  template_version     TEXT NOT NULL,
  tipo_equipo_snapshot TEXT,
  payload              JSONB NOT NULL DEFAULT '{}'::jsonb,
  schema_snapshot      JSONB NOT NULL DEFAULT '{}'::jsonb,
  references_snapshot  JSONB NOT NULL DEFAULT '[]'::jsonb,
  resultado_global     TEXT NOT NULL DEFAULT 'pendiente',
  conclusion           TEXT,
  instrumentos         TEXT,
  firmado_por          TEXT,
  fecha_ejecucion      TIMESTAMPTZ NULL,
  tecnico_id           INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ingreso_tests_ingreso ON ingreso_tests(ingreso_id);
CREATE INDEX IF NOT EXISTS ix_ingreso_tests_template_key ON ingreso_tests(template_key);
CREATE INDEX IF NOT EXISTS ix_ingreso_tests_updated_at ON ingreso_tests(updated_at DESC);

CREATE TABLE IF NOT EXISTS test_protocol_templates (
  id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  type_key     TEXT NOT NULL,
  template_key TEXT NOT NULL,
  active       BOOLEAN NOT NULL DEFAULT TRUE,
  doc          JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_by   INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by   INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_test_protocol_templates_type_key ON test_protocol_templates(type_key);
CREATE UNIQUE INDEX IF NOT EXISTS uq_test_protocol_templates_template_key ON test_protocol_templates(template_key);
CREATE INDEX IF NOT EXISTS ix_test_protocol_templates_active ON test_protocol_templates(active);
CREATE INDEX IF NOT EXISTS ix_test_protocol_templates_updated_at ON test_protocol_templates(updated_at DESC);

CREATE TABLE IF NOT EXISTS ingreso_assignment_requests (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id  INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  usuario_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status      TEXT NOT NULL DEFAULT 'pendiente',
  created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  accepted_at TIMESTAMPTZ NULL,
  canceled_at TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS ix_iars_ingreso_created ON ingreso_assignment_requests(ingreso_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_iars_ingreso_usuario_pending
  ON ingreso_assignment_requests(ingreso_id, usuario_id)
  WHERE accepted_at IS NULL AND canceled_at IS NULL;

CREATE TABLE IF NOT EXISTS ingreso_baja_requests (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id  INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  usuario_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  motivo      TEXT NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  accepted_at TIMESTAMPTZ NULL,
  canceled_at TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS ix_ibr_ingreso_created ON ingreso_baja_requests(ingreso_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_ibr_ingreso_pending ON ingreso_baja_requests(ingreso_id) WHERE accepted_at IS NULL AND canceled_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_ibr_ingreso_pending ON ingreso_baja_requests(ingreso_id) WHERE accepted_at IS NULL AND canceled_at IS NULL;

-- Alertas por presupuestos pendientes (uno por ingreso; guarda ultimo envio)
CREATE TABLE IF NOT EXISTS ingreso_presupuesto_alerts (
  id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id   INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  last_sent_at TIMESTAMPTZ NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ingreso_presupuesto_alerts_ingreso ON ingreso_presupuesto_alerts(ingreso_id);
CREATE INDEX IF NOT EXISTS ix_ingreso_presupuesto_alerts_last_sent ON ingreso_presupuesto_alerts(last_sent_at);

-- Centro de trabajo: reglas, objetivos y estado de avisos operativos
CREATE TABLE IF NOT EXISTS work_alert_rules (
  id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  rule_key        TEXT NOT NULL UNIQUE,
  label           TEXT NOT NULL,
  description     TEXT NULL,
  threshold_value NUMERIC(12,2) NOT NULL,
  threshold_unit  TEXT NOT NULL DEFAULT 'dias',
  severity        TEXT NOT NULL DEFAULT 'warning',
  enabled         BOOLEAN NOT NULL DEFAULT TRUE,
  email_enabled   BOOLEAN NOT NULL DEFAULT FALSE,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_work_alert_rules_threshold CHECK (threshold_value >= 0),
  CONSTRAINT chk_work_alert_rules_unit CHECK (threshold_unit IN ('horas','dias','dias_habiles','cantidad','porcentaje')),
  CONSTRAINT chk_work_alert_rules_severity CHECK (severity IN ('info','warning','critical'))
);

CREATE TABLE IF NOT EXISTS work_objectives (
  id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  scope_type      TEXT NOT NULL,
  technician_id   INTEGER NULL REFERENCES users(id) ON DELETE CASCADE,
  period_type     TEXT NOT NULL,
  metric_key      TEXT NOT NULL,
  label           TEXT NOT NULL,
  target_value    NUMERIC(12,2) NOT NULL,
  direction       TEXT NOT NULL DEFAULT 'gte',
  active          BOOLEAN NOT NULL DEFAULT TRUE,
  valid_from      DATE NOT NULL DEFAULT CURRENT_DATE,
  valid_to        DATE NULL,
  created_by      INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by      INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_work_objectives_scope CHECK (
    (scope_type = 'global' AND technician_id IS NULL)
    OR (scope_type = 'technician' AND technician_id IS NOT NULL)
  ),
  CONSTRAINT chk_work_objectives_period CHECK (period_type IN ('daily','weekly')),
  CONSTRAINT chk_work_objectives_direction CHECK (direction IN ('gte','lte')),
  CONSTRAINT chk_work_objectives_target CHECK (target_value >= 0),
  CONSTRAINT chk_work_objectives_validity CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

CREATE TABLE IF NOT EXISTS work_alert_snoozes (
  id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  alert_key      TEXT NOT NULL,
  alert_ref      TEXT NOT NULL,
  snoozed_until  TIMESTAMPTZ NOT NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_work_alert_snoozes_ref CHECK (NULLIF(TRIM(alert_ref), '') IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS work_notification_state (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  channel           TEXT NOT NULL,
  notification_key  TEXT NOT NULL,
  user_id           INTEGER NULL REFERENCES users(id) ON DELETE CASCADE,
  last_sent_at      TIMESTAMPTZ NULL,
  payload_hash      TEXT NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_work_notification_state_channel CHECK (channel IN ('email','internal'))
);

CREATE TABLE IF NOT EXISTS notifications (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  notification_key  TEXT NOT NULL,
  dedupe_key        TEXT NOT NULL,
  title             TEXT NOT NULL,
  body              TEXT NOT NULL DEFAULT '',
  href              TEXT NOT NULL DEFAULT '',
  severity          TEXT NOT NULL DEFAULT 'info',
  entity_type       TEXT NULL,
  entity_id         TEXT NULL,
  payload           JSONB NOT NULL DEFAULT '{}'::jsonb,
  bell_enabled      BOOLEAN NOT NULL DEFAULT TRUE,
  read_at           TIMESTAMPTZ NULL,
  clicked_at        TIMESTAMPTZ NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_notifications_key CHECK (NULLIF(TRIM(notification_key), '') IS NOT NULL),
  CONSTRAINT chk_notifications_dedupe CHECK (NULLIF(TRIM(dedupe_key), '') IS NOT NULL),
  CONSTRAINT chk_notifications_severity CHECK (severity IN ('info','warning','critical'))
);

CREATE TABLE IF NOT EXISTS notification_user_preferences (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  notification_key  TEXT NOT NULL,
  enabled           BOOLEAN NULL,
  bell_enabled      BOOLEAN NULL,
  email_enabled     BOOLEAN NULL,
  push_enabled      BOOLEAN NULL,
  updated_by        INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_notification_preferences_key CHECK (NULLIF(TRIM(notification_key), '') IS NOT NULL),
  CONSTRAINT uq_notification_user_preferences UNIQUE (user_id, notification_key)
);

CREATE TABLE IF NOT EXISTS notification_email_addresses (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  email             TEXT NOT NULL,
  label             TEXT NOT NULL DEFAULT '',
  active            BOOLEAN NOT NULL DEFAULT TRUE,
  updated_by        INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_notification_email_address_email CHECK (NULLIF(TRIM(email), '') IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS notification_email_outbox (
  id                    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  notification_key      TEXT NOT NULL,
  dedupe_key            TEXT NOT NULL,
  recipient             TEXT NOT NULL,
  subject               TEXT NOT NULL,
  body                  TEXT NOT NULL DEFAULT '',
  attachment_kind       TEXT NOT NULL DEFAULT '',
  attachment_reference  TEXT NOT NULL DEFAULT '',
  attachment_context    JSONB NOT NULL DEFAULT '{}'::jsonb,
  status                TEXT NOT NULL DEFAULT 'pending',
  attempt_count         INTEGER NOT NULL DEFAULT 0,
  max_attempts           INTEGER NOT NULL DEFAULT 12,
  next_attempt_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_error            TEXT NOT NULL DEFAULT '',
  sent_at               TIMESTAMPTZ NULL,
  created_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_notification_email_outbox_key CHECK (NULLIF(TRIM(notification_key), '') IS NOT NULL),
  CONSTRAINT chk_notification_email_outbox_dedupe CHECK (NULLIF(TRIM(dedupe_key), '') IS NOT NULL),
  CONSTRAINT chk_notification_email_outbox_recipient CHECK (NULLIF(TRIM(recipient), '') IS NOT NULL),
  CONSTRAINT chk_notification_email_outbox_status CHECK (status IN ('pending','retry','sending','sent','failed')),
  CONSTRAINT chk_notification_email_outbox_attachment CHECK (attachment_kind IN ('','delivery_remito_group','ingress_remito','service_order_billing','quote_pdf')),
  CONSTRAINT chk_notification_email_outbox_attempts CHECK (attempt_count >= 0 AND max_attempts > 0)
);

CREATE TABLE IF NOT EXISTS notification_push_subscriptions (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint          TEXT NOT NULL,
  p256dh            TEXT NOT NULL,
  auth              TEXT NOT NULL,
  content_encoding  TEXT NOT NULL DEFAULT 'aes128gcm',
  user_agent        TEXT NOT NULL DEFAULT '',
  disabled_at       TIMESTAMPTZ NULL,
  failure_count     INTEGER NOT NULL DEFAULT 0,
  last_error        TEXT NOT NULL DEFAULT '',
  last_success_at   TIMESTAMPTZ NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_notification_push_endpoint CHECK (NULLIF(TRIM(endpoint), '') IS NOT NULL),
  CONSTRAINT chk_notification_push_p256dh CHECK (NULLIF(TRIM(p256dh), '') IS NOT NULL),
  CONSTRAINT chk_notification_push_auth CHECK (NULLIF(TRIM(auth), '') IS NOT NULL),
  CONSTRAINT chk_notification_push_failure_count CHECK (failure_count >= 0)
);

CREATE INDEX IF NOT EXISTS ix_work_alert_rules_enabled ON work_alert_rules(enabled);
CREATE INDEX IF NOT EXISTS ix_work_objectives_active_period
  ON work_objectives(period_type, active, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS ix_work_objectives_technician
  ON work_objectives(technician_id, period_type, active);
CREATE INDEX IF NOT EXISTS ix_work_alert_snoozes_user_until
  ON work_alert_snoozes(user_id, snoozed_until);
CREATE UNIQUE INDEX IF NOT EXISTS uq_work_alert_snoozes_user_alert
  ON work_alert_snoozes(user_id, alert_key, alert_ref);
CREATE INDEX IF NOT EXISTS ix_work_notification_state_last_sent
  ON work_notification_state(last_sent_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_work_notification_state_key
  ON work_notification_state(channel, notification_key, COALESCE(user_id, -1));
CREATE UNIQUE INDEX IF NOT EXISTS uq_notifications_user_key_dedupe
  ON notifications(user_id, notification_key, dedupe_key);
CREATE INDEX IF NOT EXISTS ix_notifications_user_unread_created
  ON notifications(user_id, created_at DESC)
  WHERE read_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_notifications_entity
  ON notifications(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS ix_notification_preferences_user
  ON notification_user_preferences(user_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_notification_email_addresses_user_email
  ON notification_email_addresses(user_id, LOWER(TRIM(email)));
CREATE INDEX IF NOT EXISTS ix_notification_email_addresses_active_user
  ON notification_email_addresses(user_id, updated_at DESC)
  WHERE active = TRUE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_notification_email_outbox_dedupe_recipient
  ON notification_email_outbox(notification_key, dedupe_key, recipient);
CREATE INDEX IF NOT EXISTS ix_notification_email_outbox_pending
  ON notification_email_outbox(next_attempt_at, id)
  WHERE status IN ('pending','retry');
CREATE INDEX IF NOT EXISTS ix_notification_email_outbox_status_created
  ON notification_email_outbox(status, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_notification_push_endpoint
  ON notification_push_subscriptions(endpoint);
CREATE INDEX IF NOT EXISTS ix_notification_push_active_user
  ON notification_push_subscriptions(user_id, updated_at DESC)
  WHERE disabled_at IS NULL;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_work_alert_rules_set_updated_at') THEN
    CREATE TRIGGER trg_work_alert_rules_set_updated_at
    BEFORE UPDATE ON work_alert_rules
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_work_objectives_set_updated_at') THEN
    CREATE TRIGGER trg_work_objectives_set_updated_at
    BEFORE UPDATE ON work_objectives
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_work_notification_state_set_updated_at') THEN
    CREATE TRIGGER trg_work_notification_state_set_updated_at
    BEFORE UPDATE ON work_notification_state
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_notifications_set_updated_at') THEN
    CREATE TRIGGER trg_notifications_set_updated_at
    BEFORE UPDATE ON notifications
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_notification_preferences_set_updated_at') THEN
    CREATE TRIGGER trg_notification_preferences_set_updated_at
    BEFORE UPDATE ON notification_user_preferences
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_notification_push_subscriptions_set_updated_at') THEN
    CREATE TRIGGER trg_notification_push_subscriptions_set_updated_at
    BEFORE UPDATE ON notification_push_subscriptions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_notification_email_addresses_set_updated_at') THEN
    CREATE TRIGGER trg_notification_email_addresses_set_updated_at
    BEFORE UPDATE ON notification_email_addresses
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_notification_email_outbox_set_updated_at') THEN
    CREATE TRIGGER trg_notification_email_outbox_set_updated_at
    BEFORE UPDATE ON notification_email_outbox
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
END $$;

INSERT INTO work_alert_rules(rule_key, label, description, threshold_value, threshold_unit, severity, enabled, email_enabled) VALUES
  ('presupuesto_sin_aprobar', 'Presupuesto emitido sin aprobar', 'Presupuestos emitidos que llevan demasiados días sin aprobación.', 7, 'dias', 'critical', TRUE, TRUE),
  ('liberado_sin_entregar', 'Liberado sin entregar', 'Equipos liberados que siguen en taller.', 3, 'dias', 'warning', TRUE, TRUE),
  ('derivado_sin_devolucion', 'Derivado con espera', 'Equipos derivados a proveedor externo sin devolución.', 7, 'dias', 'warning', TRUE, TRUE),
  ('wip_critico', 'Trabajo con espera crítica', 'Equipos en taller con demasiados días desde el ingreso.', 16, 'dias', 'critical', TRUE, TRUE),
  ('sin_tecnico', 'Sin técnico asignado', 'Equipos en taller que todavía no tienen técnico responsable.', 1, 'dias', 'warning', TRUE, FALSE),
  ('preventivo_vencido', 'Preventivo vencido', 'Planes de mantenimiento preventivo con fecha vencida.', 0, 'dias', 'critical', TRUE, TRUE),
  ('preventivo_proximo', 'Preventivo próximo', 'Planes de mantenimiento preventivo próximos a vencer.', 30, 'dias', 'warning', TRUE, TRUE)
ON CONFLICT (rule_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS proveedores_externos (
  id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre    TEXT NOT NULL,
  contacto  TEXT,
  telefono  TEXT,
  email     TEXT,
  direccion TEXT,
  notas     TEXT,
  CONSTRAINT uq_prov_ext_nombre UNIQUE (nombre)
);

CREATE TABLE IF NOT EXISTS equipos_derivados (
  id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id    INTEGER  NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  proveedor_id  INTEGER  NOT NULL REFERENCES proveedores_externos(id) ON DELETE RESTRICT,
  remit_deriv   TEXT,
  fecha_deriv   DATE NOT NULL DEFAULT CURRENT_DATE,
  fecha_entrega DATE,
  estado        deriv_estado NOT NULL DEFAULT 'derivado',
  comentarios   TEXT
);

-- `ingresos.estado` conserva exclusivamente la etapa operativa. La condición de
-- derivado vive en esta tabla y está activa mientras no tenga entrega y
-- su estado sea `derivado` o `en_servicio`.
DO $$
DECLARE
  current_predicate TEXT;
BEGIN
  SELECT pg_get_expr(index_definition.indpred, index_definition.indrelid)
    INTO current_predicate
    FROM pg_index index_definition
    JOIN pg_class index_class ON index_class.oid = index_definition.indexrelid
   WHERE index_class.relname = 'uq_equipos_derivados_ingreso_abierto';

  IF current_predicate IS NOT NULL
     AND POSITION('en_servicio' IN LOWER(current_predicate)) = 0 THEN
    DROP INDEX uq_equipos_derivados_ingreso_abierto;
  END IF;
END
$$;

-- Evitar más de una derivación activa por ingreso a la vez.
CREATE UNIQUE INDEX IF NOT EXISTS uq_equipos_derivados_ingreso_abierto
  ON equipos_derivados(ingreso_id)
  WHERE fecha_entrega IS NULL
    AND estado IN ('derivado','en_servicio');

COMMENT ON INDEX uq_equipos_derivados_ingreso_abierto IS
  'Una sola derivación activa por OS; el estado operativo vive en ingresos.estado.';

CREATE TABLE IF NOT EXISTS handoffs (
  id                     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id             INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  pdf_orden_salida       TEXT,
  firmado_cliente        BOOLEAN,
  firmado_empresa        BOOLEAN,
  fecha                  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  n_factura              TEXT,
  factura_url            TEXT,
  orden_taller           TEXT,
  remito_impreso         BOOLEAN,
  fecha_impresion_remito DATE,
  impresion_remito_url   TEXT
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id      INTEGER      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT     NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at   TIMESTAMPTZ NOT NULL,
  used_at      TIMESTAMPTZ NULL,
  ip           TEXT,
  user_agent   TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ts           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  user_id      INTEGER,
  role         TEXT,
  method       TEXT,
  path         TEXT,
  ip           TEXT,
  user_agent   TEXT,
  status_code  INTEGER,
  body         JSONB
);
CREATE INDEX IF NOT EXISTS ix_audit_log_user_ts_method ON audit_log(user_id, ts DESC, method);

-- ===============
-- Audit (change log por columna) para PostgreSQL
-- ===============
CREATE SCHEMA IF NOT EXISTS audit;

CREATE TABLE IF NOT EXISTS audit.change_log (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ts           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  user_id      INTEGER NULL,
  user_role    TEXT NULL,
  table_name   TEXT NOT NULL,
  record_id    INTEGER NOT NULL,
  column_name  TEXT NOT NULL,
  old_value    TEXT NULL,
  new_value    TEXT NULL,
  ingreso_id   INTEGER NULL
);

CREATE INDEX IF NOT EXISTS ix_audit_change_log_ts ON audit.change_log(ts DESC);
CREATE INDEX IF NOT EXISTS ix_audit_change_log_ingreso ON audit.change_log(ingreso_id, ts DESC);
CREATE INDEX IF NOT EXISTS ix_audit_change_log_table ON audit.change_log(table_name, record_id, ts DESC);
CREATE INDEX IF NOT EXISTS ix_audit_change_log_user_ts ON audit.change_log(user_id, ts DESC);

-- Función gen de auditoría por fila (INSERT/UPDATE/DELETE)
CREATE OR REPLACE FUNCTION audit.log_row_change()
RETURNS TRIGGER AS $$
DECLARE
  jold jsonb;
  jnew jsonb;
  k text;
  oval text;
  nval text;
  rec_id integer;
  tname text := TG_TABLE_NAME;
  _user_id text := current_setting('app.user_id', true);
  _user_role text := current_setting('app.user_role', true);
  _ingreso_id text := current_setting('app.ingreso_id', true);
  v_ingreso_id integer;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    jold := to_jsonb(OLD);
    jnew := to_jsonb(NEW);
    rec_id := COALESCE((to_jsonb(NEW)->>'id')::int, (to_jsonb(OLD)->>'id')::int);
  ELSIF TG_OP = 'INSERT' THEN
    jold := '{}'::jsonb;
    jnew := to_jsonb(NEW);
    rec_id := (to_jsonb(NEW)->>'id')::int;
  ELSE
    jold := to_jsonb(OLD);
    jnew := '{}'::jsonb;
    rec_id := (to_jsonb(OLD)->>'id')::int;
  END IF;

  v_ingreso_id := NULL;
  IF tname = 'ingresos' THEN
    v_ingreso_id := rec_id;
  ELSIF tname = 'ingreso_accesorios' THEN
    IF TG_OP = 'DELETE' THEN
      v_ingreso_id := (to_jsonb(OLD)->>'ingreso_id')::int;
    ELSE
      v_ingreso_id := (to_jsonb(NEW)->>'ingreso_id')::int;
    END IF;
  ELSE
    IF COALESCE(_ingreso_id,'') <> '' THEN
      v_ingreso_id := NULLIF(_ingreso_id,'')::int;
    END IF;
  END IF;

  FOR k IN
    SELECT key FROM (
      SELECT jsonb_object_keys(jold) AS key
      UNION
      SELECT jsonb_object_keys(jnew) AS key
    ) s
  LOOP
    -- omitir campos de timestamp de sistema comunes
    IF k IN ('updated_at','created_at') THEN CONTINUE; END IF;
    oval := jold->>k;
    nval := jnew->>k;
    IF (oval IS DISTINCT FROM nval) THEN
      INSERT INTO audit.change_log(ts, user_id, user_role, table_name, record_id, column_name, old_value, new_value, ingreso_id)
      VALUES (
        now(),
        NULLIF(_user_id,'')::int,
        NULLIF(_user_role,''),
        tname,
        rec_id,
        k,
        oval,
        nval,
        v_ingreso_id
      );
    END IF;
  END LOOP;

  IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END;
$$ LANGUAGE plpgsql;

-- Accesorios (catálogo y vínculo con ingreso)
CREATE TABLE IF NOT EXISTS catalogo_accesorios (
  id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre  TEXT NOT NULL,
  activo  BOOLEAN NOT NULL DEFAULT TRUE,
  CONSTRAINT uq_catalogo_accesorios_nombre UNIQUE (nombre)
);

-- Repuestos (catalogo para costos y codigos)
CREATE TABLE IF NOT EXISTS catalogo_repuestos (
  id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  codigo       TEXT NOT NULL,
  nombre       TEXT NOT NULL,
  costo_neto   NUMERIC(12,2) NOT NULL DEFAULT 0,
  costo_usd    NUMERIC(12,2) NULL,
  costo_moneda VARCHAR(3) NOT NULL DEFAULT 'USD',
  precio_venta NUMERIC(12,2) NULL,
  multiplicador NUMERIC(10,4) NULL,
  stock_on_hand NUMERIC(12,2) NOT NULL DEFAULT 0,
  stock_min   NUMERIC(12,2) NOT NULL DEFAULT 0,
  activo       BOOLEAN NOT NULL DEFAULT TRUE,
  source_mtime TIMESTAMPTZ NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_catalogo_repuestos_codigo UNIQUE (codigo)
);

-- Compat con schemas previos de repuestos
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS costo_usd NUMERIC(12,2);
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS costo_moneda VARCHAR(3);
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS precio_venta NUMERIC(12,2);
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS multiplicador NUMERIC(10,4);
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS stock_on_hand NUMERIC(12,2) NOT NULL DEFAULT 0;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS stock_min NUMERIC(12,2) NOT NULL DEFAULT 0;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS tipo_articulo TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS categoria TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS unidad_medida TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS marca_fabricante TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS nro_parte TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS ubicacion_deposito TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS estado TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS notas TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS fecha_ultima_compra DATE;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS fecha_ultimo_conteo DATE;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS fecha_vencimiento DATE;
UPDATE catalogo_repuestos
   SET costo_moneda = CASE
        WHEN costo_usd IS NOT NULL THEN 'USD'
        WHEN costo_usd IS NULL AND COALESCE(costo_neto, 0) > 0 THEN 'ARS'
        ELSE 'USD'
      END
 WHERE costo_moneda IS NULL OR TRIM(costo_moneda) = '';
UPDATE catalogo_repuestos
   SET costo_moneda = UPPER(TRIM(costo_moneda))
 WHERE costo_moneda IS NOT NULL;
UPDATE catalogo_repuestos
   SET costo_moneda = CASE
        WHEN costo_usd IS NOT NULL THEN 'USD'
        WHEN COALESCE(costo_neto, 0) > 0 THEN 'ARS'
        ELSE 'USD'
      END
 WHERE costo_moneda NOT IN ('USD', 'ARS');
ALTER TABLE catalogo_repuestos ALTER COLUMN costo_moneda SET DEFAULT 'USD';
ALTER TABLE catalogo_repuestos ALTER COLUMN costo_moneda SET NOT NULL;
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
      FROM pg_constraint
     WHERE conname = 'chk_catalogo_repuestos_costo_moneda'
       AND conrelid = 'catalogo_repuestos'::regclass
  ) THEN
    ALTER TABLE catalogo_repuestos
      ADD CONSTRAINT chk_catalogo_repuestos_costo_moneda
      CHECK (costo_moneda IN ('USD', 'ARS'));
  END IF;
END
$$;

CREATE TABLE IF NOT EXISTS repuestos_subrubros (
  codigo TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  activo BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO repuestos_subrubros(codigo, nombre, activo, updated_at) VALUES
  ('1201','Mascara nasal',TRUE,NOW()),
  ('1202','Mascara buconasal',TRUE,NOW()),
  ('1203','Tubuladura',TRUE,NOW()),
  ('1204','Jarra',TRUE,NOW()),
  ('1205','Camaras',TRUE,NOW()),
  ('1206','Canulas',TRUE,NOW()),
  ('1207','Adaptador',TRUE,NOW()),
  ('1208','Filtro',TRUE,NOW()),
  ('1209','Kit',TRUE,NOW()),
  ('1210','Modulo',TRUE,NOW()),
  ('1211','Banda toracica',TRUE,NOW()),
  ('1212','Sensor',TRUE,NOW()),
  ('1213','Insumos varios',TRUE,NOW()),
  ('1214','Pie de suero',TRUE,NOW()),
  ('1215','Resucitador',TRUE,NOW()),
  ('1216','Conector',TRUE,NOW()),
  ('1217','Mascara total face',TRUE,NOW()),
  ('1218','Prolongador',TRUE,NOW()),
  ('1219','Bolso',TRUE,NOW()),
  ('1220','Frasco',TRUE,NOW()),
  ('1221','Circuito',TRUE,NOW()),
  ('1222','Sonda',TRUE,NOW()),
  ('1223','Acc. Monitor',TRUE,NOW()),
  ('1224','Acc. Videolaring.',TRUE,NOW()),
  ('1225','Lamparas',TRUE,NOW()),
  ('1401','A-220',TRUE,NOW()),
  ('1402','A-550',TRUE,NOW()),
  ('1403','Generico',TRUE,NOW()),
  ('1404','C-500',TRUE,NOW()),
  ('1405','A-600',TRUE,NOW()),
  ('1406','G3',TRUE,NOW()),
  ('1407','G4',TRUE,NOW()),
  ('1408','G5',TRUE,NOW()),
  ('1409','INOGEN',TRUE,NOW()),
  ('1410','324',TRUE,NOW()),
  ('1501','Turbina',TRUE,NOW()),
  ('1502','Placa',TRUE,NOW()),
  ('1503','Zeolita',TRUE,NOW()),
  ('1504','Canister',TRUE,NOW()),
  ('1505','Ventilador',TRUE,NOW()),
  ('1506','Teclado',TRUE,NOW()),
  ('1507','Conector',TRUE,NOW()),
  ('1508','Cable',TRUE,NOW()),
  ('1509','Baterias',TRUE,NOW()),
  ('1510','Compresor',TRUE,NOW()),
  ('1511','Interfaz de usuario',TRUE,NOW()),
  ('1512','Panel de acceso',TRUE,NOW()),
  ('1513','Columnas',TRUE,NOW()),
  ('1514','Compresor',TRUE,NOW()),
  ('1515','Celda de O2',TRUE,NOW()),
  ('1516','Acc. Magnamed',TRUE,NOW()),
  ('1517','Repuesto generico',TRUE,NOW()),
  ('1518','Labios',TRUE,NOW()),
  ('1519','Valvulas',TRUE,NOW()),
  ('1520','Transformador',TRUE,NOW()),
  ('1521','Capacitor',TRUE,NOW()),
  ('1522','Flowmeter',TRUE,NOW()),
  ('1601','Instalaciones de equip.',TRUE,NOW()),
  ('1602','Aspirador de uso continuo',TRUE,NOW())
ON CONFLICT (codigo) DO NOTHING;

CREATE TABLE IF NOT EXISTS repuestos_config (
  id                    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dolar_ars             NUMERIC(12,4) NOT NULL DEFAULT 0,
  multiplicador_general NUMERIC(10,4) NOT NULL DEFAULT 1,
  updated_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_by            INTEGER NULL REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS repuestos_config_history (
  id                    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dolar_ars             NUMERIC(12,4) NOT NULL,
  multiplicador_general NUMERIC(10,4) NOT NULL,
  changed_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  changed_by            INTEGER NULL REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS repuestos_movimientos (
  id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id) ON DELETE CASCADE,
  tipo       TEXT NOT NULL,
  qty        NUMERIC(12,2) NOT NULL,
  stock_prev NUMERIC(12,2) NULL,
  stock_new  NUMERIC(12,2) NULL,
  ref_tipo   TEXT NULL,
  ref_id     INTEGER NULL,
  nota       TEXT NULL,
  fecha_compra DATE NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by INTEGER NULL REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS repuestos_cambios (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  repuesto_id INTEGER NULL REFERENCES catalogo_repuestos(id) ON DELETE SET NULL,
  codigo TEXT NULL,
  accion TEXT NOT NULL,
  nombre_prev TEXT NULL,
  nombre_new TEXT NULL,
  nota TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by INTEGER NULL REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS repuestos_proveedores (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id) ON DELETE CASCADE,
  proveedor_id INTEGER NOT NULL REFERENCES proveedores_externos(id) ON DELETE RESTRICT,
  sku_proveedor TEXT NULL,
  lead_time_dias INTEGER NULL,
  prioridad INTEGER NULL,
  ultima_compra DATE NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_repuestos_proveedores UNIQUE (repuesto_id, proveedor_id)
);

CREATE TABLE IF NOT EXISTS repuestos_stock_permisos (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tecnico_id INTEGER NOT NULL REFERENCES users(id),
  enabled_by INTEGER NULL REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ NULL,
  revoked_by INTEGER NULL REFERENCES users(id),
  nota TEXT NULL
);

CREATE TABLE IF NOT EXISTS ingreso_accesorios (
  id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id    INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  accesorio_id  INTEGER NOT NULL REFERENCES catalogo_accesorios(id) ON DELETE RESTRICT,
  referencia    TEXT NULL,
  descripcion   TEXT NULL
);

-- Accesorios asociados específicamente a alquileres de equipos
CREATE TABLE IF NOT EXISTS ingreso_alquiler_accesorios (
  id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingreso_id    INTEGER NOT NULL REFERENCES ingresos(id) ON DELETE CASCADE,
  accesorio_id  INTEGER NOT NULL REFERENCES catalogo_accesorios(id) ON DELETE RESTRICT,
  referencia    TEXT NULL,
  descripcion   TEXT NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Catálogo general de tipos de equipo
CREATE TABLE IF NOT EXISTS catalogo_tipos_equipo (
  id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nombre     VARCHAR(160) NOT NULL UNIQUE,
  activo     BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Catálogo por marca/tipo/serie/variante (jerárquico) y mapeo de models
CREATE TABLE IF NOT EXISTS marca_tipos_equipo (
  id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  marca_id   INTEGER NOT NULL REFERENCES marcas(id) ON DELETE CASCADE,
  nombre     VARCHAR(160) NOT NULL,
  activo     BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_marca_tipos_equipo UNIQUE (marca_id, nombre)
);

CREATE TABLE IF NOT EXISTS marca_series (
  id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  marca_id   INTEGER NOT NULL REFERENCES marcas(id) ON DELETE CASCADE,
  tipo_id    INTEGER NOT NULL REFERENCES marca_tipos_equipo(id) ON DELETE CASCADE,
  nombre     VARCHAR(160) NOT NULL,
  alias      VARCHAR(160) NULL,
  activo     BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_marca_series UNIQUE (marca_id, tipo_id, nombre)
);

CREATE TABLE IF NOT EXISTS marca_series_variantes (
  id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  marca_id   INTEGER NOT NULL REFERENCES marcas(id) ON DELETE CASCADE,
  tipo_id    INTEGER NOT NULL REFERENCES marca_tipos_equipo(id) ON DELETE CASCADE,
  serie_id   INTEGER NOT NULL REFERENCES marca_series(id) ON DELETE CASCADE,
  nombre     VARCHAR(160) NOT NULL,
  activo     BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_marca_series_variantes UNIQUE (marca_id, tipo_id, serie_id, nombre)
);

CREATE TABLE IF NOT EXISTS model_hierarchy (
  id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_id    INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
  marca_id    INTEGER NOT NULL REFERENCES marcas(id) ON DELETE CASCADE,
  tipo_id     INTEGER NOT NULL REFERENCES marca_tipos_equipo(id) ON DELETE CASCADE,
  serie_id    INTEGER NOT NULL REFERENCES marca_series(id) ON DELETE CASCADE,
  variante_id INTEGER NULL REFERENCES marca_series_variantes(id) ON DELETE CASCADE,
  full_name   VARCHAR(240) NOT NULL,
  variant_key INTEGER GENERATED ALWAYS AS (COALESCE(variante_id, 0)) STORED,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_model_hierarchy_model UNIQUE (model_id),
  CONSTRAINT uq_model_hierarchy_combo UNIQUE (marca_id, tipo_id, serie_id, variant_key)
);

CREATE OR REPLACE VIEW vw_model_hierarchy_detail AS
SELECT
    mh.model_id,
    mh.marca_id,
    mh.tipo_id,
    mh.serie_id,
    mh.variante_id,
    mh.full_name,
    mt.nombre AS tipo_nombre,
    ms.nombre AS serie_nombre,
    mv.nombre AS variante_nombre
FROM model_hierarchy mh
JOIN marca_tipos_equipo mt ON mt.id = mh.tipo_id
JOIN marca_series ms ON ms.id = mh.serie_id
LEFT JOIN marca_series_variantes mv ON mv.id = mh.variante_id;

-- Feriados (calendario laboral)
CREATE TABLE IF NOT EXISTS feriados (
  fecha DATE PRIMARY KEY,
  nombre TEXT NOT NULL
);

-- Mantenimientos preventivos
CREATE TABLE IF NOT EXISTS preventivo_planes (
  id                       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  scope_type               preventivo_scope_type NOT NULL,
  device_id                INTEGER NULL REFERENCES devices(id) ON DELETE CASCADE,
  customer_id              INTEGER NULL REFERENCES customers(id) ON DELETE CASCADE,
  periodicidad_valor       INTEGER NOT NULL,
  periodicidad_unidad      preventivo_period_unit NOT NULL,
  aviso_anticipacion_dias  INTEGER NOT NULL DEFAULT 30,
  ultima_revision_fecha    DATE NULL,
  proxima_revision_fecha   DATE NULL,
  activa                   BOOLEAN NOT NULL DEFAULT TRUE,
  observaciones            TEXT NULL,
  created_by               INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by               INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_planes_scope
    CHECK (
      (scope_type = 'device' AND device_id IS NOT NULL AND customer_id IS NULL)
      OR
      (scope_type = 'customer' AND customer_id IS NOT NULL AND device_id IS NULL)
    ),
  CONSTRAINT chk_preventivo_planes_periodicidad CHECK (periodicidad_valor > 0),
  CONSTRAINT chk_preventivo_planes_aviso CHECK (aviso_anticipacion_dias >= 0)
);

CREATE TABLE IF NOT EXISTS preventivo_revisiones (
  id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_id           INTEGER NOT NULL REFERENCES preventivo_planes(id) ON DELETE CASCADE,
  estado            preventivo_revision_state NOT NULL DEFAULT 'borrador',
  fecha_programada  DATE NULL,
  fecha_realizada   DATE NULL,
  realizada_por     INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  resumen           TEXT NULL,
  created_by        INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by        INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_revisiones_cerrada_fecha
    CHECK (estado <> 'cerrada' OR fecha_realizada IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS preventivo_revision_items (
  id                   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  revision_id          INTEGER NOT NULL REFERENCES preventivo_revisiones(id) ON DELETE CASCADE,
  orden                INTEGER NOT NULL DEFAULT 1,
  device_id            INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
  equipo_snapshot      TEXT NULL,
  serie_snapshot       TEXT NULL,
  interno_snapshot     TEXT NULL,
  estado_item          preventivo_item_state NOT NULL DEFAULT 'pendiente',
  motivo_no_control    TEXT NULL,
  ubicacion_detalle    TEXT NULL,
  accesorios_cambiados BOOLEAN NOT NULL DEFAULT FALSE,
  accesorios_detalle   TEXT NULL,
  notas                TEXT NULL,
  arrastrar_proxima    BOOLEAN NOT NULL DEFAULT TRUE,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_items_motivo_no_control
    CHECK (
      estado_item <> 'no_controlado'
      OR NULLIF(TRIM(COALESCE(motivo_no_control, '')), '') IS NOT NULL
    )
);

CREATE TABLE IF NOT EXISTS preventivo_plan_repuestos (
  id                       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_id                  INTEGER NOT NULL REFERENCES preventivo_planes(id) ON DELETE CASCADE,
  repuesto_key             TEXT NOT NULL,
  catalogo_repuesto_id     INTEGER NULL REFERENCES catalogo_repuestos(id) ON DELETE SET NULL,
  nombre_repuesto          TEXT NOT NULL,
  periodicidad_valor       INTEGER NOT NULL,
  periodicidad_unidad      preventivo_period_unit NOT NULL,
  aviso_anticipacion_dias  INTEGER NOT NULL DEFAULT 30,
  ultima_revision_fecha    DATE NULL,
  proxima_revision_fecha   DATE NULL,
  activa                   BOOLEAN NOT NULL DEFAULT TRUE,
  created_by               INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by               INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_plan_repuestos_periodicidad CHECK (periodicidad_valor > 0),
  CONSTRAINT chk_preventivo_plan_repuestos_aviso CHECK (aviso_anticipacion_dias >= 0)
);

CREATE TABLE IF NOT EXISTS preventivo_repuesto_plantillas (
  id                       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  signature_key            TEXT NOT NULL,
  signature_tipo_equipo    TEXT NULL,
  signature_marca          TEXT NULL,
  signature_modelo         TEXT NULL,
  signature_variante       TEXT NULL,
  repuesto_key             TEXT NOT NULL,
  catalogo_repuesto_id     INTEGER NULL REFERENCES catalogo_repuestos(id) ON DELETE SET NULL,
  nombre_repuesto          TEXT NOT NULL,
  periodicidad_valor       INTEGER NOT NULL,
  periodicidad_unidad      preventivo_period_unit NOT NULL,
  aviso_anticipacion_dias  INTEGER NOT NULL DEFAULT 30,
  activa                   BOOLEAN NOT NULL DEFAULT TRUE,
  created_by               INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  updated_by               INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_plantillas_periodicidad CHECK (periodicidad_valor > 0),
  CONSTRAINT chk_preventivo_plantillas_aviso CHECK (aviso_anticipacion_dias >= 0)
);

CREATE TABLE IF NOT EXISTS preventivo_cumplimientos (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_id INTEGER NOT NULL REFERENCES preventivo_planes(id) ON DELETE RESTRICT,
  repuesto_id INTEGER NULL REFERENCES preventivo_plan_repuestos(id) ON DELETE RESTRICT,
  revision_item_id INTEGER NULL REFERENCES preventivo_revision_items(id) ON DELETE RESTRICT,
  ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE RESTRICT,
  cumplida_fecha DATE NOT NULL,
  origen TEXT NOT NULL CHECK (origen IN ('equipo','institucion','orden')),
  obligacion_key TEXT NOT NULL,
  evidencia TEXT NOT NULL,
  vigente BOOLEAN NOT NULL DEFAULT TRUE,
  anulado_en TIMESTAMPTZ NULL,
  anulado_por INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  anulacion_motivo TEXT NULL,
  created_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_cumplimiento_origen CHECK (
    (origen = 'orden' AND ingreso_id IS NOT NULL) OR
    (origen <> 'orden' AND revision_item_id IS NOT NULL)
  ),
  CONSTRAINT chk_preventivo_cumplimiento_obligacion CHECK (
    (repuesto_id IS NULL AND obligacion_key = 'control_general') OR
    (repuesto_id IS NOT NULL AND obligacion_key = 'repuesto:' || repuesto_id::text)
  ),
  CONSTRAINT chk_preventivo_cumplimiento_anulacion CHECK (
    vigente OR (anulado_en IS NOT NULL AND NULLIF(TRIM(COALESCE(anulacion_motivo,'')), '') IS NOT NULL)
  )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_cumplimiento_ingreso_obligacion
  ON preventivo_cumplimientos(ingreso_id, obligacion_key)
  WHERE ingreso_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_preventivo_cumplimiento_plan_fecha
  ON preventivo_cumplimientos(plan_id, cumplida_fecha DESC);
CREATE INDEX IF NOT EXISTS ix_preventivo_cumplimiento_revision
  ON preventivo_cumplimientos(revision_item_id)
  WHERE revision_item_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_cumplimiento_revision_obligacion
  ON preventivo_cumplimientos(revision_item_id, obligacion_key)
  WHERE revision_item_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS preventivo_seguimientos (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  revision_item_id INTEGER NOT NULL UNIQUE REFERENCES preventivo_revision_items(id) ON DELETE RESTRICT,
  plan_id INTEGER NOT NULL REFERENCES preventivo_planes(id) ON DELETE RESTRICT,
  customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
  device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente'
    CHECK (estado IN ('pendiente','programado','resuelto','cerrado')),
  fecha_programada DATE NULL,
  asignado_a INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  resultado TEXT NULL CHECK (resultado IN ('ok','no_controlado','retirado','otro')),
  detalle TEXT NULL,
  resuelto_en TIMESTAMPTZ NULL,
  resuelto_por INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_preventivo_seguimiento_fecha CHECK (
    estado <> 'programado' OR fecha_programada IS NOT NULL
  ),
  CONSTRAINT chk_preventivo_seguimiento_resuelto CHECK (
    estado NOT IN ('resuelto','cerrado') OR resuelto_en IS NOT NULL
  )
);
CREATE INDEX IF NOT EXISTS ix_preventivo_seguimientos_pendientes
  ON preventivo_seguimientos(customer_id, fecha_programada, id)
  WHERE estado IN ('pendiente','programado');

-- =============================
-- índices
-- =============================
CREATE INDEX IF NOT EXISTS idx_models_marca ON models(marca_id);
CREATE INDEX IF NOT EXISTS idx_models_tecnico ON models(tecnico_id);

CREATE INDEX IF NOT EXISTS idx_devices_customer ON devices(customer_id);
CREATE INDEX IF NOT EXISTS idx_devices_marca ON devices(marca_id);
CREATE INDEX IF NOT EXISTS idx_devices_model ON devices(model_id);
CREATE INDEX IF NOT EXISTS idx_devices_nro_serie ON devices(numero_serie);

CREATE INDEX IF NOT EXISTS idx_ingresos_device ON ingresos(device_id);
CREATE INDEX IF NOT EXISTS idx_ingresos_ubicacion ON ingresos(ubicacion_id);
CREATE INDEX IF NOT EXISTS idx_ingresos_asignado ON ingresos(asignado_a);
CREATE INDEX IF NOT EXISTS ix_ingresos_asignado_estado ON ingresos(asignado_a, estado);

CREATE INDEX IF NOT EXISTS idx_quotes_ingreso ON quotes(ingreso_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_quotes_ingreso_version ON quotes(ingreso_id, version_num);
CREATE INDEX IF NOT EXISTS ix_quotes_ingreso_version_desc ON quotes(ingreso_id, version_num DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_quotes_emitido ON quotes(fecha_emitido);
CREATE INDEX IF NOT EXISTS ix_quotes_aprobado ON quotes(fecha_aprobado);
CREATE INDEX IF NOT EXISTS ix_quotes_rechazado ON quotes(fecha_rechazado);

CREATE INDEX IF NOT EXISTS idx_items_quote ON quote_items(quote_id);
CREATE INDEX IF NOT EXISTS idx_quote_items_repuesto_codigo ON quote_items(repuesto_codigo);
CREATE INDEX IF NOT EXISTS ix_events_ingreso_estado_ts ON ingreso_events(ingreso_id, a_estado, ts);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_sync_jobs_type_ingreso
  ON bejerman_sync_jobs(sync_type, ingreso_id)
  WHERE ingreso_id IS NOT NULL;
-- Los jobs sin ingreso (alta de equipo propio) se deduplican por equipo.
CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_sync_jobs_type_device
  ON bejerman_sync_jobs(sync_type, device_id)
  WHERE ingreso_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_due
  ON bejerman_sync_jobs(status, next_attempt_at, id)
  WHERE status IN ('pending','failed');
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_ingreso
  ON bejerman_sync_jobs(ingreso_id);
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_device
  ON bejerman_sync_jobs(device_id);
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_article_code
  ON bejerman_sync_jobs(article_code);
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_actor_user
  ON bejerman_sync_jobs(actor_user_id);
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_company_key
  ON bejerman_sync_jobs(company_key);
CREATE INDEX IF NOT EXISTS ix_bejerman_sync_jobs_lote
  ON bejerman_sync_jobs(lote_id)
  WHERE lote_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_user_bejerman_credentials_valid
  ON user_bejerman_credentials(is_valid, updated_at);
ALTER TABLE bejerman_article_mappings ADD COLUMN IF NOT EXISTS company_key TEXT;
UPDATE bejerman_article_mappings SET company_key = 'SEPID'
 WHERE NULLIF(TRIM(COALESCE(company_key, '')), '') IS NULL;
ALTER TABLE bejerman_article_mappings ALTER COLUMN company_key SET DEFAULT 'SEPID';
ALTER TABLE bejerman_article_mappings ALTER COLUMN company_key SET NOT NULL;
DROP INDEX IF EXISTS uq_bejerman_article_mappings_model_variant;
CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_article_mappings_model_variant_company
  ON bejerman_article_mappings(model_id, variante_norm, company_key);
CREATE INDEX IF NOT EXISTS ix_bejerman_article_mappings_article_code
  ON bejerman_article_mappings(article_code);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bejerman_ingreso_remitos_ingreso
  ON bejerman_ingreso_remitos(ingreso_id);
CREATE INDEX IF NOT EXISTS ix_bejerman_ingreso_remitos_status
  ON bejerman_ingreso_remitos(status, pdf_status, updated_at);
CREATE INDEX IF NOT EXISTS ix_bejerman_ingreso_remitos_remito
  ON bejerman_ingreso_remitos(comprobante_tipo, comprobante_pto_venta, comprobante_numero);

CREATE INDEX IF NOT EXISTS idx_ingreso_acc_ingreso ON ingreso_accesorios(ingreso_id);
CREATE INDEX IF NOT EXISTS idx_ingreso_acc_accesorio ON ingreso_accesorios(accesorio_id);

CREATE INDEX IF NOT EXISTS idx_ingreso_alq_acc_ingreso ON ingreso_alquiler_accesorios(ingreso_id);

CREATE INDEX IF NOT EXISTS idx_catalogo_repuestos_codigo_ci ON catalogo_repuestos ((LOWER(codigo)));
CREATE INDEX IF NOT EXISTS idx_catalogo_repuestos_nombre_ci ON catalogo_repuestos ((LOWER(nombre)));
CREATE INDEX IF NOT EXISTS idx_repuestos_subrubros_nombre_ci ON repuestos_subrubros ((LOWER(nombre)));
CREATE INDEX IF NOT EXISTS idx_repuestos_movimientos_repuesto_id ON repuestos_movimientos(repuesto_id);
CREATE INDEX IF NOT EXISTS idx_repuestos_movimientos_created_at ON repuestos_movimientos(created_at);
CREATE INDEX IF NOT EXISTS ix_repuestos_movimientos_created_by_ts ON repuestos_movimientos(created_by, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_repuestos_cambios_created_at ON repuestos_cambios(created_at);
CREATE INDEX IF NOT EXISTS idx_repuestos_cambios_codigo_ci ON repuestos_cambios ((LOWER(codigo)));
CREATE INDEX IF NOT EXISTS idx_repuestos_proveedores_repuesto_id ON repuestos_proveedores(repuesto_id);
CREATE INDEX IF NOT EXISTS idx_repuestos_proveedores_proveedor_id ON repuestos_proveedores(proveedor_id);
CREATE INDEX IF NOT EXISTS idx_repuestos_stock_permisos_tecnico_id ON repuestos_stock_permisos(tecnico_id);
CREATE INDEX IF NOT EXISTS idx_repuestos_stock_permisos_expires_at ON repuestos_stock_permisos(expires_at);
CREATE INDEX IF NOT EXISTS idx_ingreso_alq_acc_accesorio ON ingreso_alquiler_accesorios(accesorio_id);

CREATE INDEX IF NOT EXISTS idx_preventivo_planes_device ON preventivo_planes(device_id);
CREATE INDEX IF NOT EXISTS idx_preventivo_planes_customer ON preventivo_planes(customer_id);
CREATE INDEX IF NOT EXISTS idx_preventivo_planes_next_active
  ON preventivo_planes(proxima_revision_fecha)
  WHERE activa = TRUE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_planes_device_active
  ON preventivo_planes(device_id)
  WHERE activa = TRUE AND device_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_planes_customer_active
  ON preventivo_planes(customer_id)
  WHERE activa = TRUE AND customer_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_preventivo_revisiones_plan_fecha
  ON preventivo_revisiones(plan_id, fecha_programada DESC);
CREATE INDEX IF NOT EXISTS idx_preventivo_revisiones_plan_estado
  ON preventivo_revisiones(plan_id, estado);

CREATE INDEX IF NOT EXISTS idx_preventivo_revision_items_revision_orden
  ON preventivo_revision_items(revision_id, orden);
CREATE INDEX IF NOT EXISTS idx_preventivo_revision_items_revision_estado
  ON preventivo_revision_items(revision_id, estado_item);
CREATE INDEX IF NOT EXISTS idx_preventivo_plan_repuestos_plan
  ON preventivo_plan_repuestos(plan_id);
CREATE INDEX IF NOT EXISTS idx_preventivo_plan_repuestos_key
  ON preventivo_plan_repuestos(repuesto_key);
CREATE INDEX IF NOT EXISTS idx_preventivo_plantillas_signature
  ON preventivo_repuesto_plantillas(signature_key);
CREATE INDEX IF NOT EXISTS idx_preventivo_plantillas_repuesto_key
  ON preventivo_repuesto_plantillas(repuesto_key);
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_plan_repuestos_plan_key
  ON preventivo_plan_repuestos(plan_id, repuesto_key)
  WHERE activa = TRUE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_preventivo_plantillas_signature_key
  ON preventivo_repuesto_plantillas(signature_key, repuesto_key)
  WHERE activa = TRUE;

CREATE INDEX IF NOT EXISTS idx_mte_marca ON marca_tipos_equipo(marca_id);
CREATE INDEX IF NOT EXISTS idx_ms_tipo   ON marca_series(tipo_id);
CREATE INDEX IF NOT EXISTS idx_msv_tipo  ON marca_series_variantes(tipo_id);
CREATE INDEX IF NOT EXISTS idx_msv_serie ON marca_series_variantes(serie_id);
CREATE INDEX IF NOT EXISTS idx_mh_tipo   ON model_hierarchy(tipo_id);
CREATE INDEX IF NOT EXISTS idx_mh_serie  ON model_hierarchy(serie_id);
CREATE INDEX IF NOT EXISTS idx_mh_var    ON model_hierarchy(variante_id);

-- Unicidad case-insensitive (nombres) mediante índices únicos funcionales
CREATE UNIQUE INDEX IF NOT EXISTS uq_marcas_nombre_ci ON marcas ((LOWER(nombre)));
-- Modelos: la clave es marca + nombre + tipo de equipo. El mismo nombre bajo otro tipo
-- es otro equipo (ej. CPAP "DM26" y calentador humidificador "DM26"), así que convive.
-- Se descartan las claves viejas (marca+nombre) que forzaban a pisar uno con el otro.
ALTER TABLE models DROP CONSTRAINT IF EXISTS uq_models_marca_nombre;
DROP INDEX IF EXISTS uq_models_marca_nombre_ci;
CREATE UNIQUE INDEX IF NOT EXISTS uq_models_marca_nombre_tipo_ci
  ON models (marca_id, (LOWER(nombre)), (LOWER(COALESCE(TRIM(tipo_equipo), ''))));
CREATE UNIQUE INDEX IF NOT EXISTS uq_catalogo_accesorios_nombre_ci ON catalogo_accesorios ((LOWER(nombre)));
CREATE UNIQUE INDEX IF NOT EXISTS uq_catalogo_tipos_equipo_nombre_ci ON catalogo_tipos_equipo ((LOWER(nombre)));
CREATE UNIQUE INDEX IF NOT EXISTS uq_mte_ci ON marca_tipos_equipo (marca_id, (LOWER(nombre)));
CREATE UNIQUE INDEX IF NOT EXISTS uq_ms_ci ON marca_series (marca_id, tipo_id, (LOWER(nombre)));
CREATE UNIQUE INDEX IF NOT EXISTS uq_msv_ci ON marca_series_variantes (marca_id, tipo_id, serie_id, (LOWER(nombre)));

-- =============================
-- Triggers
-- =============================
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_ingreso_media_set_updated_at') THEN
    CREATE TRIGGER trg_ingreso_media_set_updated_at
    BEFORE UPDATE ON ingreso_media
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_sync_jobs_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_sync_jobs_set_updated_at
    BEFORE UPDATE ON bejerman_sync_jobs
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_stock_lotes_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_stock_lotes_set_updated_at
    BEFORE UPDATE ON bejerman_stock_lotes
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_article_mappings_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_article_mappings_set_updated_at
    BEFORE UPDATE ON bejerman_article_mappings
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_user_bejerman_credentials_set_updated_at') THEN
    CREATE TRIGGER trg_user_bejerman_credentials_set_updated_at
    BEFORE UPDATE ON user_bejerman_credentials
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_bejerman_ingreso_remitos_set_updated_at') THEN
    CREATE TRIGGER trg_bejerman_ingreso_remitos_set_updated_at
    BEFORE UPDATE ON bejerman_ingreso_remitos
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_ingreso_presupuesto_alerts_set_updated_at') THEN
    CREATE TRIGGER trg_ingreso_presupuesto_alerts_set_updated_at
    BEFORE UPDATE ON ingreso_presupuesto_alerts
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_cte_updated_at') THEN
    CREATE TRIGGER trg_cte_updated_at BEFORE UPDATE ON catalogo_tipos_equipo
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_mte_updated_at') THEN
    CREATE TRIGGER trg_mte_updated_at BEFORE UPDATE ON marca_tipos_equipo
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_ms_updated_at') THEN
    CREATE TRIGGER trg_ms_updated_at BEFORE UPDATE ON marca_series
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_msv_updated_at') THEN
    CREATE TRIGGER trg_msv_updated_at BEFORE UPDATE ON marca_series_variantes
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_mh_updated_at') THEN
    CREATE TRIGGER trg_mh_updated_at BEFORE UPDATE ON model_hierarchy
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_preventivo_planes_updated_at') THEN
    CREATE TRIGGER trg_preventivo_planes_updated_at
    BEFORE UPDATE ON preventivo_planes
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_preventivo_revisiones_updated_at') THEN
    CREATE TRIGGER trg_preventivo_revisiones_updated_at
    BEFORE UPDATE ON preventivo_revisiones
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_preventivo_revision_items_updated_at') THEN
    CREATE TRIGGER trg_preventivo_revision_items_updated_at
    BEFORE UPDATE ON preventivo_revision_items
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_preventivo_plan_repuestos_updated_at') THEN
    CREATE TRIGGER trg_preventivo_plan_repuestos_updated_at
    BEFORE UPDATE ON preventivo_plan_repuestos
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_preventivo_plantillas_updated_at') THEN
    CREATE TRIGGER trg_preventivo_plantillas_updated_at
    BEFORE UPDATE ON preventivo_repuesto_plantillas
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
  END IF;
  -- audit_log append-only
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_log_no_update') THEN
    CREATE TRIGGER trg_audit_log_no_update BEFORE UPDATE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_no_update();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_log_no_delete') THEN
    CREATE TRIGGER trg_audit_log_no_delete BEFORE DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_no_update();
  END IF;
  -- sync de quotes -> ingresos
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_quote_sync_ins') THEN
    CREATE TRIGGER trg_quote_sync_ins AFTER INSERT ON quotes
    FOR EACH ROW EXECUTE FUNCTION sync_quote_with_ingreso();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_quote_sync_upd') THEN
    CREATE TRIGGER trg_quote_sync_upd AFTER UPDATE OF estado, subtotal, fecha_emitido, fecha_aprobado, fecha_rechazado, version_num ON quotes
    FOR EACH ROW EXECUTE FUNCTION sync_quote_with_ingreso();
  END IF;
END $$;

-- Normalizar presupuestos emitidos por versiones anteriores y sincronizar el estado visible del ingreso.
UPDATE quotes
   SET estado='presupuestado'
 WHERE estado::text='emitido';

WITH current_quotes AS (
  SELECT DISTINCT ON (ingreso_id)
    ingreso_id,
    estado
  FROM quotes
  ORDER BY ingreso_id, COALESCE(version_num, 1) DESC, id DESC
),
normalized AS (
  SELECT
    ingreso_id,
    CASE estado
      WHEN 'emitido' THEN 'presupuestado'::quote_estado
      WHEN 'presupuestado' THEN 'presupuestado'::quote_estado
      WHEN 'aprobado' THEN 'aprobado'::quote_estado
      WHEN 'rechazado' THEN 'rechazado'::quote_estado
      WHEN 'no_aplica' THEN 'no_aplica'::quote_estado
      ELSE 'pendiente'::quote_estado
    END AS presupuesto_estado
  FROM current_quotes
)
UPDATE ingresos i
   SET presupuesto_estado = normalized.presupuesto_estado
  FROM normalized
 WHERE i.id = normalized.ingreso_id
   AND i.presupuesto_estado IS DISTINCT FROM normalized.presupuesto_estado;

-- Activar triggers de auditoría por fila (si no existen)
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_ingresos') THEN
    CREATE TRIGGER trg_audit_ingresos
    AFTER INSERT OR UPDATE OR DELETE ON ingresos
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_devices') THEN
    CREATE TRIGGER trg_audit_devices
    AFTER INSERT OR UPDATE OR DELETE ON devices
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_ingreso_accesorios') THEN
    CREATE TRIGGER trg_audit_ingreso_accesorios
    AFTER INSERT OR UPDATE OR DELETE ON ingreso_accesorios
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_ingreso_alquiler_accesorios') THEN
    CREATE TRIGGER trg_audit_ingreso_alquiler_accesorios
    AFTER INSERT OR UPDATE OR DELETE ON ingreso_alquiler_accesorios
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_quotes') THEN
    CREATE TRIGGER trg_audit_quotes
    AFTER INSERT OR UPDATE OR DELETE ON quotes
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_quote_items') THEN
    CREATE TRIGGER trg_audit_quote_items
    AFTER INSERT OR UPDATE OR DELETE ON quote_items
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_marcas') THEN
    CREATE TRIGGER trg_audit_marcas
    AFTER INSERT OR UPDATE OR DELETE ON marcas
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_models') THEN
    CREATE TRIGGER trg_audit_models
    AFTER INSERT OR UPDATE OR DELETE ON models
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_customers') THEN
    CREATE TRIGGER trg_audit_customers
    AFTER INSERT OR UPDATE OR DELETE ON customers
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_users') THEN
    CREATE TRIGGER trg_audit_users
    AFTER INSERT OR UPDATE OR DELETE ON users
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_proveedores_externos') THEN
    CREATE TRIGGER trg_audit_proveedores_externos
    AFTER INSERT OR UPDATE OR DELETE ON proveedores_externos
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_preventivo_planes') THEN
    CREATE TRIGGER trg_audit_preventivo_planes
    AFTER INSERT OR UPDATE OR DELETE ON preventivo_planes
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_preventivo_revisiones') THEN
    CREATE TRIGGER trg_audit_preventivo_revisiones
    AFTER INSERT OR UPDATE OR DELETE ON preventivo_revisiones
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_preventivo_revision_items') THEN
    CREATE TRIGGER trg_audit_preventivo_revision_items
    AFTER INSERT OR UPDATE OR DELETE ON preventivo_revision_items
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_preventivo_plan_repuestos') THEN
    CREATE TRIGGER trg_audit_preventivo_plan_repuestos
    AFTER INSERT OR UPDATE OR DELETE ON preventivo_plan_repuestos
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='trg_audit_preventivo_plantillas') THEN
    CREATE TRIGGER trg_audit_preventivo_plantillas
    AFTER INSERT OR UPDATE OR DELETE ON preventivo_repuesto_plantillas
    FOR EACH ROW EXECUTE FUNCTION audit.log_row_change();
  END IF;
END $$;

-- BEGIN REPUESTOS_BEJERMAN_SCHEMA
-- Stock legal SEPID, reservas de presupuestos y movimientos pendientes.
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_codigo TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_descripcion TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_controla_stock BOOLEAN;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_controla_partida BOOLEAN;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS subrubro_codigo TEXT;
ALTER TABLE catalogo_repuestos ALTER COLUMN stock_on_hand TYPE NUMERIC(18,4);
ALTER TABLE repuestos_subrubros ADD COLUMN IF NOT EXISTS fuente TEXT NOT NULL DEFAULT 'local';
ALTER TABLE repuestos_subrubros ADD COLUMN IF NOT EXISTS sincronizado_at TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS uq_repuesto_bejerman_codigo
 ON catalogo_repuestos(bejerman_codigo) WHERE bejerman_codigo IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_repuesto_bejerman_codigo_normalizado
 ON catalogo_repuestos(UPPER(BTRIM(bejerman_codigo))) WHERE bejerman_codigo IS NOT NULL;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='fk_repuestos_subrubro_bejerman'
                AND conrelid='catalogo_repuestos'::regclass) THEN
  ALTER TABLE catalogo_repuestos ADD CONSTRAINT fk_repuestos_subrubro_bejerman
   FOREIGN KEY(subrubro_codigo) REFERENCES repuestos_subrubros(codigo);
 END IF;
END $$;
ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS stock_deposito TEXT NOT NULL DEFAULT 'VAL';
ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS stock_partida TEXT;
CREATE INDEX IF NOT EXISTS ix_quote_items_repuesto_deposito ON quote_items(repuesto_id, stock_deposito);

CREATE TABLE IF NOT EXISTS repuestos_stock_bejerman (
 repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id),
 company_key TEXT NOT NULL DEFAULT 'SEPID' CHECK (company_key = 'SEPID'),
 deposito TEXT NOT NULL CHECK (deposito IN ('VAL','SAR')),
 partida TEXT NOT NULL DEFAULT '',
 stock_real NUMERIC(18,4) NOT NULL,
 stock_comprometido NUMERIC(18,4) NOT NULL DEFAULT 0,
 stock_disponible NUMERIC(18,4) NOT NULL,
 sincronizado_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 evidencia JSONB NOT NULL DEFAULT '{}'::jsonb,
 PRIMARY KEY (repuesto_id, company_key, deposito, partida)
);
CREATE TABLE IF NOT EXISTS repuestos_presupuesto_operaciones (
 id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
 ingreso_id INTEGER REFERENCES ingresos(id),
 quote_id INTEGER REFERENCES quotes(id),
 tipo TEXT NOT NULL CHECK (tipo IN ('consumo','reversion','ajuste_entrada','ajuste_salida')),
 origen_operacion_id BIGINT REFERENCES repuestos_presupuesto_operaciones(id),
 estado TEXT NOT NULL DEFAULT 'pending' CHECK (estado IN
  ('pending','running','succeeded','blocked','cancelled','failed_review')),
 company_key TEXT NOT NULL DEFAULT 'SEPID' CHECK (company_key = 'SEPID'),
 request_payload JSONB NOT NULL,
 response_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
 last_error TEXT,
 created_by INTEGER REFERENCES users(id),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE (quote_id, tipo)
);
CREATE INDEX IF NOT EXISTS ix_repuestos_operaciones_pending
 ON repuestos_presupuesto_operaciones(estado, id);
CREATE TABLE IF NOT EXISTS repuestos_sync_estado (
 company_key TEXT PRIMARY KEY DEFAULT 'SEPID' CHECK (company_key = 'SEPID'),
 requested BOOLEAN NOT NULL DEFAULT FALSE,
 running BOOLEAN NOT NULL DEFAULT FALSE,
 last_stock_at TIMESTAMPTZ,
 last_catalog_at TIMESTAMPTZ,
 last_purchases_at TIMESTAMPTZ,
 last_history_at TIMESTAMPTZ,
 last_error TEXT,
 last_report JSONB NOT NULL DEFAULT '{}'::jsonb,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO repuestos_sync_estado(company_key) VALUES ('SEPID') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS repuestos_conciliaciones (
 id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
 tipo TEXT NOT NULL,
 detalle JSONB NOT NULL,
 created_by INTEGER REFERENCES users(id),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS repuestos_conteos (
 id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
 repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id),
 deposito TEXT NOT NULL CHECK (deposito IN ('VAL','SAR','TALLER')),
 cantidad NUMERIC(18,4) NOT NULL CHECK (cantidad >= 0),
 stock_bejerman NUMERIC(18,4),
 diferencia NUMERIC(18,4),
 nota TEXT,
 created_by INTEGER REFERENCES users(id),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Nuevo o usado: el tipo de artículo decide dónde vive el stock. Los nuevos
-- tienen el saldo legal en Bejerman (VAL y SAR); los usados, sólo en el
-- depósito TALLER de NEXORA. Los valores de texto libre anteriores quedan
-- guardados una sola vez en la conciliación antes de normalizarlos.
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS tipo_articulo TEXT;
INSERT INTO repuestos_conciliaciones(tipo,detalle)
SELECT 'tipo_articulo',
       jsonb_agg(jsonb_build_object('id',id,'codigo',codigo,'antes',tipo_articulo) ORDER BY id)
  FROM catalogo_repuestos
 WHERE tipo_articulo IS NULL OR tipo_articulo NOT IN ('nuevo','usado')
HAVING COUNT(*)>0;
UPDATE catalogo_repuestos
   SET tipo_articulo=CASE WHEN tipo_articulo ILIKE '%usad%' AND bejerman_codigo IS NULL
                          THEN 'usado' ELSE 'nuevo' END
 WHERE tipo_articulo IS NULL OR tipo_articulo NOT IN ('nuevo','usado');
ALTER TABLE catalogo_repuestos ALTER COLUMN tipo_articulo SET DEFAULT 'nuevo';
ALTER TABLE catalogo_repuestos ALTER COLUMN tipo_articulo SET NOT NULL;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='chk_catalogo_repuestos_tipo_articulo'
                AND conrelid='catalogo_repuestos'::regclass) THEN
  ALTER TABLE catalogo_repuestos ADD CONSTRAINT chk_catalogo_repuestos_tipo_articulo
   CHECK (tipo_articulo IN ('nuevo','usado'));
 END IF;
END $$;
-- Factor UM1 -> UM2 del maestro: los movimientos sólo se emiten con factor 1.
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_factor_conversion NUMERIC(18,6);

-- Unidad de medida del stock: la UM1 de la clase del artículo en Bejerman. Los repuestos en
-- metros se cargan en centímetros en las órdenes, pero NEXORA guarda siempre metros, igual
-- que Bejerman. Una clase sin segunda unidad (Metros, Kilos) registra UM2 en cero.
-- Los textos libres anteriores quedan guardados una sola vez en la conciliación.
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS unidad_medida TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_clase TEXT;
ALTER TABLE catalogo_repuestos ADD COLUMN IF NOT EXISTS bejerman_tiene_um2 BOOLEAN;
INSERT INTO repuestos_conciliaciones(tipo,detalle)
SELECT 'unidad_medida',
       jsonb_agg(jsonb_build_object('id',id,'codigo',codigo,'antes',unidad_medida) ORDER BY id)
  FROM catalogo_repuestos
 WHERE NULLIF(BTRIM(unidad_medida),'') IS NOT NULL AND unidad_medida NOT IN ('unidad','metro','kilo')
HAVING COUNT(*)>0;
UPDATE catalogo_repuestos
   SET unidad_medida=CASE
         WHEN bejerman_codigo IS NULL AND LOWER(BTRIM(unidad_medida)) IN ('m','mt','mts','metro','metros') THEN 'metro'
         WHEN bejerman_codigo IS NULL AND LOWER(BTRIM(unidad_medida)) IN ('kg','kgs','kilo','kilos') THEN 'kilo'
         ELSE 'unidad' END
 WHERE unidad_medida IS NULL OR unidad_medida NOT IN ('unidad','metro','kilo');
ALTER TABLE catalogo_repuestos ALTER COLUMN unidad_medida SET DEFAULT 'unidad';
ALTER TABLE catalogo_repuestos ALTER COLUMN unidad_medida SET NOT NULL;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='chk_catalogo_repuestos_unidad_medida'
                AND conrelid='catalogo_repuestos'::regclass) THEN
  ALTER TABLE catalogo_repuestos ADD CONSTRAINT chk_catalogo_repuestos_unidad_medida
   CHECK (unidad_medida IN ('unidad','metro','kilo'));
 END IF;
END $$;

-- Stock de los usados: existe sólo en NEXORA.
CREATE TABLE IF NOT EXISTS repuestos_stock_local (
 repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id),
 deposito TEXT NOT NULL DEFAULT 'TALLER' CHECK (deposito IN ('TALLER')),
 cantidad NUMERIC(18,4) NOT NULL DEFAULT 0,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY (repuesto_id, deposito)
);
ALTER TABLE repuestos_movimientos ADD COLUMN IF NOT EXISTS deposito TEXT;
-- Un presupuesto descuenta o devuelve un usado una sola vez.
CREATE UNIQUE INDEX IF NOT EXISTS uq_repuestos_movimientos_taller_presupuesto
 ON repuestos_movimientos(ref_tipo, ref_id, tipo, repuesto_id)
 WHERE deposito='TALLER' AND ref_tipo='quote';

-- Conteo físico: cada renglón (total o partida) guarda contra qué se comparó.
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname='repuestos_conteos_deposito_check'
            AND conrelid='repuestos_conteos'::regclass
            AND pg_get_constraintdef(oid) NOT LIKE '%TALLER%') THEN
  ALTER TABLE repuestos_conteos DROP CONSTRAINT repuestos_conteos_deposito_check;
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='repuestos_conteos_deposito_check'
                AND conrelid='repuestos_conteos'::regclass) THEN
  ALTER TABLE repuestos_conteos ADD CONSTRAINT repuestos_conteos_deposito_check
   CHECK (deposito IN ('VAL','SAR','TALLER'));
 END IF;
END $$;
ALTER TABLE repuestos_conteos ADD COLUMN IF NOT EXISTS partida TEXT NOT NULL DEFAULT '';
ALTER TABLE repuestos_conteos ADD COLUMN IF NOT EXISTS grupo UUID;
ALTER TABLE repuestos_conteos ADD COLUMN IF NOT EXISTS esperado NUMERIC(18,4);
ALTER TABLE repuestos_conteos ADD COLUMN IF NOT EXISTS consumo_pendiente NUMERIC(18,4) NOT NULL DEFAULT 0;
ALTER TABLE repuestos_conteos ADD COLUMN IF NOT EXISTS ajuste_pendiente NUMERIC(18,4) NOT NULL DEFAULT 0;
ALTER TABLE repuestos_conteos ADD COLUMN IF NOT EXISTS resultado TEXT;
-- Los conteos anteriores al 30/10/2026 eran observaciones sin ajuste.
UPDATE repuestos_conteos SET resultado='observacion' WHERE resultado IS NULL;
ALTER TABLE repuestos_conteos ALTER COLUMN resultado SET NOT NULL;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='chk_repuestos_conteos_resultado'
                AND conrelid='repuestos_conteos'::regclass) THEN
  ALTER TABLE repuestos_conteos ADD CONSTRAINT chk_repuestos_conteos_resultado
   CHECK (resultado IN ('observacion','sin_diferencia','ajuste','ajuste_local','sin_control_stock','reemplazado'));
 END IF;
END $$;
CREATE INDEX IF NOT EXISTS ix_repuestos_conteos_repuesto ON repuestos_conteos(repuesto_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_repuestos_conteos_grupo ON repuestos_conteos(grupo) WHERE grupo IS NOT NULL;

-- Los ajustes por conteo usan el mismo emisor que los consumos de presupuestos.
ALTER TABLE repuestos_presupuesto_operaciones ALTER COLUMN ingreso_id DROP NOT NULL;
ALTER TABLE repuestos_presupuesto_operaciones ALTER COLUMN quote_id DROP NOT NULL;
ALTER TABLE repuestos_presupuesto_operaciones ADD COLUMN IF NOT EXISTS conteo_grupo UUID;
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname='repuestos_presupuesto_operaciones_tipo_check'
            AND conrelid='repuestos_presupuesto_operaciones'::regclass
            AND pg_get_constraintdef(oid) NOT LIKE '%ajuste_entrada%') THEN
  ALTER TABLE repuestos_presupuesto_operaciones DROP CONSTRAINT repuestos_presupuesto_operaciones_tipo_check;
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='repuestos_presupuesto_operaciones_tipo_check'
                AND conrelid='repuestos_presupuesto_operaciones'::regclass) THEN
  ALTER TABLE repuestos_presupuesto_operaciones ADD CONSTRAINT repuestos_presupuesto_operaciones_tipo_check
   CHECK (tipo IN ('consumo','reversion','ajuste_entrada','ajuste_salida'));
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='chk_repuestos_operaciones_origen'
                AND conrelid='repuestos_presupuesto_operaciones'::regclass) THEN
  ALTER TABLE repuestos_presupuesto_operaciones ADD CONSTRAINT chk_repuestos_operaciones_origen CHECK (
   (tipo IN ('consumo','reversion') AND quote_id IS NOT NULL AND ingreso_id IS NOT NULL AND conteo_grupo IS NULL)
   OR (tipo IN ('ajuste_entrada','ajuste_salida') AND conteo_grupo IS NOT NULL
       AND quote_id IS NULL AND ingreso_id IS NULL));
 END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS uq_repuestos_operaciones_conteo
 ON repuestos_presupuesto_operaciones(conteo_grupo, tipo) WHERE conteo_grupo IS NOT NULL;

-- Fecha de cada lote (StockPar.stp_FechVtoIng: vencimiento o, si no se cargó, ingreso).
CREATE TABLE IF NOT EXISTS repuestos_partidas_bejerman (
 repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id),
 deposito TEXT NOT NULL CHECK (deposito IN ('VAL','SAR')),
 partida TEXT NOT NULL,
 fecha_vto_ingreso DATE,
 sincronizado_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY (repuesto_id, deposito, partida)
);
ALTER TABLE repuestos_sync_estado ADD COLUMN IF NOT EXISTS last_partidas_at TIMESTAMPTZ;

-- Altas de repuestos en Bejerman a partir de un artículo modelo. Cada intento se guarda
-- antes de enviarse; uno dudoso bloquea otro hasta verificarlo contra el maestro.
CREATE TABLE IF NOT EXISTS repuestos_altas_bejerman (
 id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
 repuesto_id INTEGER NOT NULL REFERENCES catalogo_repuestos(id) ON DELETE CASCADE,
 codigo TEXT NOT NULL,
 modelo_codigo TEXT NOT NULL,
 descripcion TEXT NOT NULL,
 payload JSONB NOT NULL,
 estado TEXT NOT NULL CHECK (estado IN ('enviando','incierto','confirmado','rechazado')),
 error TEXT,
 created_by INTEGER REFERENCES users(id),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_repuestos_altas_bejerman_abierta
 ON repuestos_altas_bejerman(repuesto_id) WHERE estado IN ('enviando','incierto');
CREATE INDEX IF NOT EXISTS ix_repuestos_altas_bejerman_repuesto ON repuestos_altas_bejerman(repuesto_id, id DESC);

-- Historial importado de Bejerman. Nunca se utiliza para sumar existencias.
CREATE TABLE IF NOT EXISTS repuestos_compras_historial (
  company_key TEXT NOT NULL CHECK (company_key = 'SEPID'),
  remote_company TEXT NOT NULL,
  remote_branch TEXT NOT NULL DEFAULT '',
  remote_document_id BIGINT NOT NULL,
  remote_line_id BIGINT NOT NULL,
  document_type TEXT NOT NULL,
  document_letter TEXT NOT NULL DEFAULT '',
  point_of_sale TEXT NOT NULL DEFAULT '',
  document_number TEXT NOT NULL DEFAULT '',
  supplier_code TEXT NOT NULL DEFAULT '',
  supplier_name TEXT NOT NULL DEFAULT '',
  issue_date DATE NULL,
  remote_modified_at TEXT NOT NULL DEFAULT '',
  repuesto_id INTEGER NULL REFERENCES catalogo_repuestos(id) ON DELETE SET NULL,
  article_code TEXT NOT NULL,
  article_description TEXT NOT NULL DEFAULT '',
  deposit_code TEXT NOT NULL DEFAULT '',
  partida TEXT NOT NULL DEFAULT '',
  quantity NUMERIC(18,4) NOT NULL DEFAULT 0,
  unit_value NUMERIC(18,4) NOT NULL DEFAULT 0,
  total_value NUMERIC(18,2) NOT NULL DEFAULT 0,
  stock_sign SMALLINT NOT NULL DEFAULT 1,
  updates_stock BOOLEAN NOT NULL DEFAULT TRUE,
  nexora_entry_id TEXT NULL,
  fingerprint TEXT NOT NULL,
  raw JSONB NOT NULL DEFAULT '{}'::jsonb,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (company_key, remote_company, remote_branch, remote_document_id, remote_line_id)
);
CREATE INDEX IF NOT EXISTS idx_repuestos_compras_historial_repuesto
  ON repuestos_compras_historial (repuesto_id, issue_date DESC);
CREATE INDEX IF NOT EXISTS idx_repuestos_compras_historial_entry
  ON repuestos_compras_historial (nexora_entry_id) WHERE nexora_entry_id IS NOT NULL;

-- END REPUESTOS_BEJERMAN_SCHEMA
-- Carga técnica y presupuestos por horas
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

-- Unidades terminadas y evidencia independiente para salida e ingreso.
-- La confirmación persiste salida e ingreso por separado y exige conciliación.
CREATE TABLE IF NOT EXISTS production_finished_units (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES production_orders(id) ON DELETE RESTRICT,
    product_code TEXT NOT NULL CONSTRAINT chk_production_finished_product_code CHECK (product_code IN ('1101003','1101005')),
    position INTEGER NOT NULL CHECK (position > 0),
    serial TEXT NOT NULL CHECK (length(btrim(serial)) > 0),
    serial_key TEXT NOT NULL CHECK (length(btrim(serial_key)) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(order_id, position), UNIQUE(order_id, serial_key)
);
ALTER TABLE production_finished_units ADD COLUMN IF NOT EXISTS product_code TEXT;
UPDATE production_finished_units u SET product_code=o.product_code FROM production_orders o
 WHERE u.order_id=o.id AND u.product_code IS NULL;
ALTER TABLE production_finished_units ALTER COLUMN product_code SET NOT NULL;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='production_finished_units'::regclass
                   AND conname='chk_production_finished_product_code') THEN
        ALTER TABLE production_finished_units ADD CONSTRAINT chk_production_finished_product_code
            CHECK (product_code IN ('1101003','1101005'));
    END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS uq_production_finished_article_serial
    ON production_finished_units(product_code, serial_key);
CREATE INDEX IF NOT EXISTS idx_production_finished_units_serial_key
    ON production_finished_units(serial_key);

CREATE TABLE IF NOT EXISTS production_stock_documents (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES production_orders(id) ON DELETE RESTRICT,
    kind TEXT NOT NULL CHECK (kind IN ('SAL','ENT')),
    state TEXT NOT NULL DEFAULT 'preparado'
        CHECK (state IN ('preparado','enviando','confirmado','requiere_revision')),
    origin TEXT NOT NULL UNIQUE CHECK (length(origin) BETWEEN 1 AND 50),
    document_number TEXT NOT NULL CHECK (document_number ~ '^[0-9]{8}$'),
    request_payload JSONB NOT NULL CHECK (jsonb_typeof(request_payload)='array'),
    stock_before JSONB NOT NULL DEFAULT '[]'::jsonb,
    stock_after JSONB,
    response_payload JSONB,
    evidence_payload JSONB,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMPTZ,
    confirmed_at TIMESTAMPTZ,
    UNIQUE(order_id, kind), UNIQUE(kind, document_number)
);
CREATE INDEX IF NOT EXISTS idx_production_stock_documents_state
    ON production_stock_documents(state, order_id);
