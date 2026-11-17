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
