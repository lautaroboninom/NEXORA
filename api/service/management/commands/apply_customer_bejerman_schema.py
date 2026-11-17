from django.core.management.base import BaseCommand
from django.db import connection, transaction


TEXT_COLUMNS = (
    "bejerman_cod_empresa",
    "bejerman_company_key",
    "bejerman_nombre_fantasia",
    "bejerman_tipo_documento",
    "bejerman_domicilio",
    "bejerman_localidad",
    "bejerman_provincia",
    "bejerman_codigo_postal",
    "bejerman_pais",
    "bejerman_condicion_iva",
    "bejerman_numero_iibb",
    "bejerman_condicion_venta",
    "bejerman_vendedor",
    "bejerman_lista_precio",
    "bejerman_contacto",
    "bejerman_telefono",
    "bejerman_telefono_2",
    "bejerman_email",
)


class Command(BaseCommand):
    help = "Aplica columnas de sincronización fiscal y comercial de clientes Bejerman"

    def handle(self, *args, **opts):
        with transaction.atomic():
            with connection.cursor() as cur:
                existing = {
                    column.name
                    for column in connection.introspection.get_table_description(cur, "customers")
                }
                for column in TEXT_COLUMNS:
                    if column not in existing:
                        cur.execute(f"ALTER TABLE customers ADD COLUMN {column} TEXT")
                if "bejerman_synced_at" not in existing:
                    cur.execute("ALTER TABLE customers ADD COLUMN bejerman_synced_at TIMESTAMPTZ NULL")
                if connection.vendor == "postgresql":
                    if "bejerman_raw" not in existing:
                        cur.execute("ALTER TABLE customers ADD COLUMN bejerman_raw JSONB NOT NULL DEFAULT '{}'::jsonb")
                    cur.execute(
                        """
                        CREATE INDEX IF NOT EXISTS ix_customers_bejerman_condicion_iva
                          ON customers(bejerman_condicion_iva)
                        """
                    )
                    cur.execute(
                        """
                        CREATE INDEX IF NOT EXISTS ix_customers_bejerman_synced_at
                          ON customers(bejerman_synced_at)
                        """
                    )
                    cur.execute(
                        """
                        CREATE INDEX IF NOT EXISTS ix_customers_bejerman_code_company
                          ON customers(bejerman_company_key, bejerman_cod_empresa)
                        """
                    )
                else:
                    if "bejerman_raw" not in existing:
                        cur.execute("ALTER TABLE customers ADD COLUMN bejerman_raw TEXT NOT NULL DEFAULT '{}'")

                # Códigos de Bejerman de clientes que se unificaron en otro. Bejerman puede
                # tener dos fichas del mismo cliente (p. ej. `ALC` y `ALCLA`): al unificar,
                # el código del cliente borrado queda acá apuntando al que se conservó, y la
                # sincronización lo reconoce en vez de volver a crear el duplicado.
                id_sql = (
                    "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY"
                    if connection.vendor == "postgresql"
                    else "INTEGER PRIMARY KEY AUTOINCREMENT"
                )
                ts_sql = "TIMESTAMPTZ" if connection.vendor == "postgresql" else "TIMESTAMP"
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS customer_bejerman_absorbed_codes (
                      id                  {id_sql},
                      customer_id         INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                      company_key         TEXT NOT NULL DEFAULT '',
                      cod_empresa         TEXT NOT NULL,
                      source_customer_id  INTEGER NULL,
                      source_razon_social TEXT NULL,
                      created_by          INTEGER NULL,
                      created_at          {ts_sql} NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_bejerman_absorbed_codes
                      ON customer_bejerman_absorbed_codes(company_key, cod_empresa)
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS ix_customer_bejerman_absorbed_codes_customer
                      ON customer_bejerman_absorbed_codes(customer_id)
                    """
                )

                required_columns = {*TEXT_COLUMNS, "bejerman_synced_at", "bejerman_raw"}
                existing_after = {
                    column.name
                    for column in connection.introspection.get_table_description(cur, "customers")
                }
                missing = sorted(required_columns - existing_after)
                if missing:
                    raise RuntimeError("No se aplicaron columnas en customers: " + ", ".join(missing))
                if "customer_bejerman_absorbed_codes" not in connection.introspection.table_names(cur):
                    raise RuntimeError("No se creó la tabla customer_bejerman_absorbed_codes")

        self.stdout.write("APLICADO OK: esquema de clientes Bejerman")
