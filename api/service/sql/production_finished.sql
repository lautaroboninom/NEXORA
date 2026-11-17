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
