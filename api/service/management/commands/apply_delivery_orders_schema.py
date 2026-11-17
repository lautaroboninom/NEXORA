from django.core.management.base import BaseCommand
from django.db import connection, transaction


TABLES = [
    "delivery_orders",
    "delivery_order_items",
    "delivery_order_item_partidas",
    "bejerman_remito_groups",
    "delivery_order_remito_links",
    "delivery_order_remito_item_allocations",
    "delivery_order_events",
    "bejerman_integration_attempts",
    "delivery_order_received_devices",
]

REQUIRED_COLUMNS = {
    "delivery_orders": {
        "id",
        "order_number",
        "customer_id",
        "bejerman_customer_code",
        "company_key",
        "delivery_type",
        "status",
        "remito_number",
        "invoice_number",
        "billing_postponed_until",
        "billing_postponed_by_user_id",
        "billing_postponed_at",
        "billing_postponement_notified_at",
        "source_system",
        "source_external_id",
        "remito_general_legend",
    },
    "delivery_order_items": {
        "id",
        "order_id",
        "ingreso_id",
        "device_id",
        "article_code",
        "article_requires_partida",
        "quantity",
        "unit_price",
        "discount_percent",
        "partida",
        "remito_article_legend",
    },
    "delivery_order_item_partidas": {
        "id",
        "order_item_id",
        "ingreso_id",
        "device_id",
        "partida",
        "assigned_quantity",
    },
    "bejerman_remito_groups": {
        "id",
        "remito_number",
        "company_key",
        "customer_code",
        "order_ids",
        "response_summary",
        "correlation_key",
        "attempt_count",
        "last_attempt_at",
        "next_retry_at",
        "last_error",
    },
    "delivery_order_remito_links": {
        "id",
        "order_id",
        "remito_group_id",
        "batch_id",
        "sequence",
        "expected_count",
        "allocation_status",
        "created_at",
        "updated_at",
    },
    "delivery_order_remito_item_allocations": {
        "id",
        "link_id",
        "order_item_id",
        "order_item_partida_id",
        "assigned_quantity",
        "sort_order",
        "created_at",
        "updated_at",
    },
    "delivery_order_events": {"id", "order_id", "event_type", "metadata"},
    "delivery_order_received_devices": {
        "id",
        "order_id",
        "ingreso_id",
        "device_id",
        "equipment_label",
        "equipment_serial",
        "equipment_internal_number",
        "destino",
        "numero_interno_mg",
        "destino_definido_por",
        "destino_definido_at",
        "sort_order",
        "applied_at",
        "applied_remito_number",
        "apply_error",
        "apply_attempts",
        "discarded_at",
        "created_at",
        "updated_at",
    },
    "bejerman_integration_attempts": {
        "id",
        "group_id",
        "order_ids",
        "actor_user_id",
        "phase",
        "status",
        "attempt_number",
        "request_payload",
        "response_payload",
        "error_message",
        "recovery_payload",
        "created_at",
    },
}


class Command(BaseCommand):
    help = "Aplica el esquema de órdenes de entrega y cobranzas de NEXORA"

    def handle(self, *args, **opts):
        if connection.vendor != "postgresql":
            raise RuntimeError("apply_delivery_orders_schema requiere PostgreSQL")

        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    """
                    CREATE OR REPLACE FUNCTION set_updated_at()
                    RETURNS TRIGGER AS $$
                    BEGIN
                      NEW.updated_at := CURRENT_TIMESTAMP;
                      RETURN NEW;
                    END;
                    $$ LANGUAGE plpgsql;
                    """
                )

                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS bejerman_seller_code TEXT")
                cur.execute(
                    "ALTER TABLE users ADD COLUMN IF NOT EXISTS bejerman_seller_code_confirmed_at TIMESTAMPTZ NULL"
                )
                cur.execute(
                    """
                    SELECT UPPER(TRIM(bejerman_seller_code)) AS code, COUNT(*) AS count
                      FROM users
                     WHERE NULLIF(TRIM(bejerman_seller_code), '') IS NOT NULL
                     GROUP BY UPPER(TRIM(bejerman_seller_code))
                    HAVING COUNT(*) > 1
                     ORDER BY COUNT(*) DESC, code ASC
                     LIMIT 1
                    """
                )
                duplicate_seller_code = cur.fetchone()
                if duplicate_seller_code:
                    raise RuntimeError(
                        "No se puede crear la unicidad de código de vendedor Bejerman: "
                        f"el código {duplicate_seller_code[0]} está asignado a {duplicate_seller_code[1]} usuarios"
                    )

                cur.execute(
                    """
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
                    )
                    """
                )

                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS remito_general_legend TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS company_key TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS price_currency VARCHAR(3) NOT NULL DEFAULT 'ARS'
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS billing_postponed_until TIMESTAMPTZ NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS billing_postponed_by_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS billing_postponed_at TIMESTAMPTZ NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD COLUMN IF NOT EXISTS billing_postponement_notified_at TIMESTAMPTZ NULL
                    """
                )
                cur.execute(
                    """
                    UPDATE delivery_orders
                       SET price_currency = 'ARS'
                     WHERE price_currency IS NULL OR TRIM(price_currency) = ''
                    """
                )
                cur.execute("UPDATE delivery_orders SET price_currency = UPPER(TRIM(price_currency))")
                cur.execute("UPDATE delivery_orders SET price_currency = 'ARS' WHERE price_currency NOT IN ('ARS','USD')")
                cur.execute("ALTER TABLE delivery_orders ALTER COLUMN price_currency SET DEFAULT 'ARS'")
                cur.execute("ALTER TABLE delivery_orders ALTER COLUMN price_currency SET NOT NULL")
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    DROP CONSTRAINT IF EXISTS chk_delivery_orders_price_currency
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD CONSTRAINT chk_delivery_orders_price_currency
                    CHECK (price_currency IN ('ARS','USD'))
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    DROP CONSTRAINT IF EXISTS chk_delivery_orders_type
                    """
                )
                # 'swap' es el cambio de equipos: una venta con equipos en parte de pago.
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD CONSTRAINT chk_delivery_orders_type
                    CHECK (delivery_type IN ('sale','service_release','rental','demo','swap'))
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    DROP CONSTRAINT IF EXISTS chk_delivery_orders_company_key
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD CONSTRAINT chk_delivery_orders_company_key
                    CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO'))
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    DROP CONSTRAINT IF EXISTS chk_delivery_orders_status
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_orders
                    ADD CONSTRAINT chk_delivery_orders_status
                    CHECK (status IN ('pendiente_stock','pendiente_armado','armado_pendiente_entrega','entregado_pendiente_facturacion','entregado_no_facturable','facturado','cancelado'))
                    """
                )

                cur.execute(
                    """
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
                    )
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD COLUMN IF NOT EXISTS remito_article_legend TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD COLUMN IF NOT EXISTS ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD COLUMN IF NOT EXISTS device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD COLUMN IF NOT EXISTS article_requires_partida BOOLEAN NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD COLUMN IF NOT EXISTS price_currency VARCHAR(3) NOT NULL DEFAULT 'ARS'
                    """
                )
                cur.execute(
                    """
                    UPDATE delivery_order_items doi
                       SET price_currency = COALESCE(NULLIF(UPPER(TRIM(o.price_currency)), ''), 'ARS')
                      FROM delivery_orders o
                     WHERE o.id = doi.order_id
                       AND (doi.price_currency IS NULL OR TRIM(doi.price_currency) = '')
                    """
                )
                cur.execute("UPDATE delivery_order_items SET price_currency = UPPER(TRIM(price_currency))")
                cur.execute("UPDATE delivery_order_items SET price_currency = 'ARS' WHERE price_currency NOT IN ('ARS','USD')")
                cur.execute("ALTER TABLE delivery_order_items ALTER COLUMN price_currency SET DEFAULT 'ARS'")
                cur.execute("ALTER TABLE delivery_order_items ALTER COLUMN price_currency SET NOT NULL")
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    DROP CONSTRAINT IF EXISTS chk_delivery_order_items_price_currency
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD CONSTRAINT chk_delivery_order_items_price_currency
                    CHECK (price_currency IN ('ARS','USD'))
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD COLUMN IF NOT EXISTS discount_percent NUMERIC(6,2) NOT NULL DEFAULT 0
                    """
                )
                cur.execute("UPDATE delivery_order_items SET discount_percent = 0 WHERE discount_percent IS NULL")
                cur.execute("ALTER TABLE delivery_order_items ALTER COLUMN discount_percent SET DEFAULT 0")
                cur.execute("ALTER TABLE delivery_order_items ALTER COLUMN discount_percent SET NOT NULL")
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    DROP CONSTRAINT IF EXISTS chk_delivery_order_items_discount_percent
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_items
                    ADD CONSTRAINT chk_delivery_order_items_discount_percent
                    CHECK (discount_percent >= 0 AND discount_percent <= 100)
                    """
                )

                cur.execute(
                    """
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
                    )
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_item_partidas
                    ADD COLUMN IF NOT EXISTS ingreso_id INTEGER NULL REFERENCES ingresos(id) ON DELETE SET NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE delivery_order_item_partidas
                    ADD COLUMN IF NOT EXISTS device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL
                    """
                )

                cur.execute(
                    """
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
                      created_by_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
                      source_created_by_user_id  TEXT NULL,
                      created_at                 TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                      generated_at               TIMESTAMPTZ NULL,
                      CONSTRAINT chk_bejerman_remito_groups_company_key CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO')),
                      CONSTRAINT chk_bejerman_remito_groups_status CHECK (status IN ('pending','reserved','sending','sent_unknown','reconciled','failed_review','generated','failed'))
                    )
                    """
                )

                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS company_key TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS created_by_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS source_created_by_user_id TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    DROP CONSTRAINT IF EXISTS chk_bejerman_remito_groups_company_key
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD CONSTRAINT chk_bejerman_remito_groups_company_key
                    CHECK (company_key IS NULL OR company_key IN ('SEPID','MGBIO'))
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS correlation_key TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS attempt_count INTEGER NOT NULL DEFAULT 0
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD COLUMN IF NOT EXISTS last_error TEXT NULL
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    DROP CONSTRAINT IF EXISTS chk_bejerman_remito_groups_status
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_remito_groups
                    ADD CONSTRAINT chk_bejerman_remito_groups_status
                    CHECK (status IN ('pending','reserved','sending','sent_unknown','reconciled','failed_review','generated','failed'))
                    """
                )

                cur.execute(
                    """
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
                    )
                    """
                )
                cur.execute(
                    """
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
                    )
                    """
                )

                # Migra la proyección singular histórica al vínculo canónico. El
                # identificador determinístico hace que el backfill sea idempotente.
                cur.execute(
                    """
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
                    ON CONFLICT (order_id, remito_group_id) DO NOTHING
                    """
                )

                # Un apply anterior pudo haber creado asignaciones para un
                # remito existente antes de distinguir su distribución como
                # desconocida. Corrige esos vínculos escalares y elimina el
                # detalle inventado de forma idempotente.
                cur.execute(
                    """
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
                     WHERE allocation.link_id = corrected.id
                    """
                )

                # En órdenes asociadas a un único grupo histórico, la pertenencia
                # de todos los artículos es conocida. Si las partidas existentes
                # explican exactamente la cantidad del artículo se conservan; de
                # lo contrario se registra la cantidad completa a nivel artículo.
                cur.execute(
                    """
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
                    ON CONFLICT DO NOTHING
                    """
                )
                cur.execute(
                    """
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
                    ON CONFLICT DO NOTHING
                    """
                )

                cur.execute(
                    """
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
                      -- clock_timestamp() y no CURRENT_TIMESTAMP: este último devuelve
                      -- el instante en que arrancó la transacción, así que con
                      -- ATOMIC_REQUESTS las cuatro fases de una emisión (reserve,
                      -- sending, sdk_response, generated) quedaban con la MISMA hora y
                      -- cualquier medición de cuánto tardó cada tramo daba 0.
                      created_at        TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
                    )
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE bejerman_integration_attempts
                    ALTER COLUMN created_at SET DEFAULT clock_timestamp()
                    """
                )
                cur.execute(
                    """
                    UPDATE delivery_orders AS o
                       SET status = 'entregado_no_facturable'
                      FROM bejerman_remito_groups AS g
                     WHERE o.bejerman_remito_group_id = g.id
                       AND o.status = 'entregado_pendiente_facturacion'
                       AND UPPER(COALESCE(
                             NULLIF(g.comprobante_tipo, ''),
                             NULLIF(g.response_summary -> 'profile' ->> 'type', ''),
                             NULLIF(g.response_summary ->> 'comprobanteTipo', '')
                           )) IS DISTINCT FROM 'RT'
                    """
                )
                cur.execute(
                    """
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
                       AND COALESCE(g.response_summary ->> 'billingRequired', '') IS DISTINCT FROM 'false'
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS delivery_order_events (
                      id                    BIGSERIAL PRIMARY KEY,
                      order_id              TEXT NOT NULL REFERENCES delivery_orders(id) ON DELETE CASCADE,
                      actor_user_id         INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
                      source_actor_user_id  TEXT NULL,
                      event_type            TEXT NOT NULL,
                      note                  TEXT NULL,
                      metadata              JSONB NOT NULL DEFAULT '{}'::jsonb,
                      created_at            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )

                # Equipos que el cliente deja en parte de pago en una orden de cambio. La fila
                # reserva la OS mientras la orden está abierta y registra cuándo se aplicó la
                # toma al confirmarse el RT. Ver la nota en sql/schema.sql.
                cur.execute(
                    """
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
                    )
                    """
                )

                cur.execute(
                    """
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
                    """
                )
                cur.execute(
                    """
                    DO $$ BEGIN
                      ALTER TABLE delivery_orders
                        ADD CONSTRAINT uq_delivery_orders_external_source
                        UNIQUE (source_system, source_external_id);
                    EXCEPTION
                      WHEN duplicate_table THEN NULL;
                      WHEN duplicate_object THEN NULL;
                    END $$;
                    """
                )

                for sql in (
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_status_priority ON delivery_orders(status, priority, order_date DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_customer ON delivery_orders(customer_id, status, order_date DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_bejerman_customer_code ON delivery_orders(bejerman_customer_code)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_company_key ON delivery_orders(company_key, status, order_date DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_delivery_type ON delivery_orders(delivery_type, status, order_date DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_remito_group ON delivery_orders(bejerman_remito_group_id)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_ingreso ON delivery_orders(ingreso_id) WHERE ingreso_id IS NOT NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_orders_billing_postponed_until ON delivery_orders(billing_postponed_until) WHERE billing_postponed_until IS NOT NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_items_order ON delivery_order_items(order_id, sort_order)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_items_article ON delivery_order_items(article_code)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_items_ingreso ON delivery_order_items(ingreso_id) WHERE ingreso_id IS NOT NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_items_device ON delivery_order_items(device_id) WHERE device_id IS NOT NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_item_partidas_item ON delivery_order_item_partidas(order_item_id, sort_order, created_at)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_item_partidas_ingreso ON delivery_order_item_partidas(ingreso_id) WHERE ingreso_id IS NOT NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_item_partidas_device ON delivery_order_item_partidas(device_id) WHERE device_id IS NOT NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_links_group ON delivery_order_remito_links(remito_group_id)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_links_order_batch ON delivery_order_remito_links(order_id, batch_id, sequence)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_allocations_link ON delivery_order_remito_item_allocations(link_id, sort_order, id)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_allocations_item ON delivery_order_remito_item_allocations(order_item_id)",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_remito_allocations_partida ON delivery_order_remito_item_allocations(order_item_partida_id) WHERE order_item_partida_id IS NOT NULL",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_order_remito_allocations_partida ON delivery_order_remito_item_allocations(link_id, order_item_id, order_item_partida_id) WHERE order_item_partida_id IS NOT NULL",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_order_remito_allocations_item_without_partida ON delivery_order_remito_item_allocations(link_id, order_item_id) WHERE order_item_partida_id IS NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_events_order ON delivery_order_events(order_id, created_at)",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_order_received_devices_active_ingreso ON delivery_order_received_devices(ingreso_id) WHERE discarded_at IS NULL",
                    "CREATE INDEX IF NOT EXISTS ix_delivery_order_received_devices_order ON delivery_order_received_devices(order_id, sort_order)",
                    "CREATE INDEX IF NOT EXISTS ix_bejerman_remito_groups_status ON bejerman_remito_groups(status, created_at DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_bejerman_remito_groups_company_key ON bejerman_remito_groups(company_key, created_at DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_bejerman_remito_groups_customer ON bejerman_remito_groups(customer_code, created_at DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_bejerman_integration_attempts_group ON bejerman_integration_attempts(group_id, created_at DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_bejerman_integration_attempts_phase ON bejerman_integration_attempts(phase, created_at DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_bejerman_integration_attempts_created_at ON bejerman_integration_attempts(created_at DESC)",
                    "CREATE INDEX IF NOT EXISTS ix_users_bejerman_seller_code ON users(bejerman_seller_code)",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_bejerman_seller_code_ci ON users ((UPPER(TRIM(bejerman_seller_code)))) WHERE NULLIF(TRIM(bejerman_seller_code), '') IS NOT NULL",
                ):
                    cur.execute(sql)

                cur.execute(
                    """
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
                    """
                )

                placeholders = ",".join(["%s"] * len(TABLES))
                cur.execute(
                    f"""
                    SELECT table_name
                      FROM information_schema.tables
                     WHERE table_schema = ANY(current_schemas(true))
                       AND table_name IN ({placeholders})
                    """,
                    TABLES,
                )
                found = {r[0] for r in cur.fetchall()}
                missing = [name for name in TABLES if name not in found]
                if missing:
                    raise RuntimeError(f"No se aplicaron tablas requeridas: {', '.join(missing)}")

                for table_name, columns in REQUIRED_COLUMNS.items():
                    placeholders = ",".join(["%s"] * len(columns))
                    cur.execute(
                        f"""
                        SELECT column_name
                          FROM information_schema.columns
                         WHERE table_schema = ANY(current_schemas(true))
                           AND table_name = %s
                           AND column_name IN ({placeholders})
                        """,
                        [table_name, *columns],
                    )
                    found_columns = {r[0] for r in cur.fetchall()}
                    missing_columns = sorted(columns - found_columns)
                    if missing_columns:
                        raise RuntimeError(
                            f"No se aplicaron columnas requeridas en {table_name}: {', '.join(missing_columns)}"
                        )

                cur.execute(
                    """
                    SELECT pg_get_constraintdef(oid)
                      FROM pg_constraint
                     WHERE conrelid = 'bejerman_remito_groups'::regclass
                       AND conname = 'chk_bejerman_remito_groups_status'
                    """
                )
                status_constraint = str((cur.fetchone() or [""])[0] or "").lower()
                required_statuses = {
                    "pending",
                    "reserved",
                    "sending",
                    "sent_unknown",
                    "reconciled",
                    "failed_review",
                    "generated",
                    "failed",
                }
                missing_statuses = sorted(status for status in required_statuses if status not in status_constraint)
                if missing_statuses:
                    raise RuntimeError(
                        "El constraint chk_bejerman_remito_groups_status no contempla: " + ", ".join(missing_statuses)
                    )

                cur.execute(
                    """
                    SELECT pg_get_constraintdef(oid)
                      FROM pg_constraint
                     WHERE conrelid = 'delivery_orders'::regclass
                       AND conname = 'chk_delivery_orders_type'
                    """
                )
                type_constraint = str((cur.fetchone() or [""])[0] or "").lower()
                missing_types = sorted(
                    delivery_type
                    for delivery_type in ("sale", "service_release", "rental", "demo", "swap")
                    if f"'{delivery_type}'" not in type_constraint
                )
                if missing_types:
                    raise RuntimeError(
                        "El constraint chk_delivery_orders_type no contempla: " + ", ".join(missing_types)
                    )

                cur.execute(
                    """
                    SELECT 1
                      FROM pg_class idx
                      JOIN pg_namespace ns ON ns.oid = idx.relnamespace
                     WHERE idx.relkind = 'i'
                       AND idx.relname = 'uq_delivery_order_received_devices_active_ingreso'
                       AND ns.nspname = ANY(current_schemas(true))
                    """
                )
                if not cur.fetchone():
                    raise RuntimeError(
                        "No se aplicó el índice uq_delivery_order_received_devices_active_ingreso"
                    )

                required_remito_constraints = {
                    "chk_delivery_order_remito_links_sequence",
                    "chk_delivery_order_remito_links_expected_count",
                    "chk_delivery_order_remito_links_sequence_range",
                    "chk_delivery_order_remito_links_allocation_status",
                    "uq_delivery_order_remito_links_order_group",
                    "uq_delivery_order_remito_links_order_batch_sequence",
                    "chk_delivery_order_remito_allocations_quantity",
                    "chk_delivery_order_remito_allocations_sort_order",
                }
                cur.execute(
                    """
                    SELECT constraint_name
                      FROM information_schema.table_constraints
                     WHERE table_schema = ANY(current_schemas(true))
                       AND table_name IN (
                         'delivery_order_remito_links',
                         'delivery_order_remito_item_allocations'
                       )
                       AND constraint_name = ANY(%s)
                    """,
                    [list(required_remito_constraints)],
                )
                found_remito_constraints = {row[0] for row in cur.fetchall()}
                missing_remito_constraints = sorted(required_remito_constraints - found_remito_constraints)
                if missing_remito_constraints:
                    raise RuntimeError(
                        "No se aplicaron constraints multi-remito: " + ", ".join(missing_remito_constraints)
                    )

                required_remito_indexes = {
                    "ix_delivery_order_remito_links_group",
                    "ix_delivery_order_remito_links_order_batch",
                    "ix_delivery_order_remito_allocations_link",
                    "ix_delivery_order_remito_allocations_item",
                    "ix_delivery_order_remito_allocations_partida",
                    "uq_delivery_order_remito_allocations_partida",
                    "uq_delivery_order_remito_allocations_item_without_partida",
                }
                cur.execute(
                    """
                    SELECT indexname
                      FROM pg_indexes
                     WHERE schemaname = ANY(current_schemas(true))
                       AND indexname = ANY(%s)
                    """,
                    [list(required_remito_indexes)],
                )
                found_remito_indexes = {row[0] for row in cur.fetchall()}
                missing_remito_indexes = sorted(required_remito_indexes - found_remito_indexes)
                if missing_remito_indexes:
                    raise RuntimeError(
                        "No se aplicaron índices multi-remito: " + ", ".join(missing_remito_indexes)
                    )

                cur.execute(
                    """
                    SELECT COUNT(*)
                      FROM delivery_orders AS o
                     WHERE NULLIF(BTRIM(o.bejerman_remito_group_id), '') IS NOT NULL
                       AND NOT EXISTS (
                         SELECT 1
                           FROM delivery_order_remito_links AS link
                          WHERE link.order_id = o.id
                            AND link.remito_group_id = o.bejerman_remito_group_id
                       )
                    """
                )
                missing_legacy_links = int((cur.fetchone() or [0])[0] or 0)
                if missing_legacy_links:
                    raise RuntimeError(
                        f"Quedaron {missing_legacy_links} asociaciones escalares sin vínculo multi-remito"
                    )

                cur.execute(
                    """
                    SELECT COUNT(*)
                      FROM delivery_order_remito_links AS link
                      JOIN delivery_orders AS legacy_order
                        ON legacy_order.id = link.order_id
                       AND legacy_order.bejerman_remito_group_id = link.remito_group_id
                      JOIN bejerman_remito_groups AS remito_group
                        ON remito_group.id = link.remito_group_id
                     WHERE link.batch_id = link.remito_group_id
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
                    """
                )
                invalid_existing_allocations = int((cur.fetchone() or [0])[0] or 0)
                if invalid_existing_allocations:
                    raise RuntimeError(
                        "Quedaron remitos existentes históricos con distribución conocida o asignaciones: "
                        f"{invalid_existing_allocations} vínculos"
                    )

                cur.execute(
                    """
                    WITH single_legacy_links AS (
                      SELECT link.id AS link_id, link.order_id
                        FROM delivery_order_remito_links AS link
                        JOIN delivery_orders AS o
                          ON o.id = link.order_id
                         AND o.bejerman_remito_group_id = link.remito_group_id
                       WHERE link.allocation_status = 'known'
                         AND link.batch_id = link.remito_group_id
                         AND link.sequence = 1
                         AND link.expected_count = 1
                         AND (
                         SELECT COUNT(*)
                           FROM delivery_order_remito_links AS sibling
                          WHERE sibling.order_id = link.order_id
                       ) = 1
                    ),
                    allocated AS (
                      SELECT allocation.link_id,
                             allocation.order_item_id,
                             SUM(allocation.assigned_quantity) AS assigned_quantity
                        FROM delivery_order_remito_item_allocations AS allocation
                       GROUP BY allocation.link_id, allocation.order_item_id
                    )
                    SELECT COUNT(*)
                      FROM single_legacy_links AS link
                      JOIN delivery_order_items AS item ON item.order_id = link.order_id
                      LEFT JOIN allocated
                        ON allocated.link_id = link.link_id
                       AND allocated.order_item_id = item.id
                     WHERE allocated.assigned_quantity IS DISTINCT FROM item.quantity
                    """
                )
                incomplete_legacy_allocations = int((cur.fetchone() or [0])[0] or 0)
                if incomplete_legacy_allocations:
                    raise RuntimeError(
                        "Quedaron asignaciones históricas multi-remito incompletas: "
                        f"{incomplete_legacy_allocations} artículos"
                    )

                cur.execute(
                    """
                    SELECT column_name
                      FROM information_schema.columns
                     WHERE table_schema = ANY(current_schemas(true))
                       AND table_name = 'users'
                       AND column_name IN ('bejerman_seller_code', 'bejerman_seller_code_confirmed_at')
                    """
                )
                user_columns = {row[0] for row in cur.fetchall()}
                missing_user_columns = sorted(
                    {"bejerman_seller_code", "bejerman_seller_code_confirmed_at"} - user_columns
                )
                if missing_user_columns:
                    raise RuntimeError(f"No se aplicaron columnas en users: {', '.join(missing_user_columns)}")

                cur.execute(
                    """
                    SELECT 1
                      FROM pg_class idx
                      JOIN pg_namespace ns ON ns.oid = idx.relnamespace
                     WHERE idx.relkind = 'i'
                       AND idx.relname = 'uq_users_bejerman_seller_code_ci'
                       AND ns.nspname = ANY(current_schemas(true))
                    """
                )
                if not cur.fetchone():
                    raise RuntimeError("No se aplicó el índice uq_users_bejerman_seller_code_ci")

        self.stdout.write("APLICADO OK: esquema de órdenes de entrega NEXORA")
