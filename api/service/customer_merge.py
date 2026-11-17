from __future__ import annotations

from typing import Any

from django.db import connection

from .customer_bejerman_sync import ABSORBED_CODES_TABLE, clean, clean_upper, table_columns


# Todas las columnas que apuntan a un cliente. Unificar tiene que pasarlas al cliente que
# se conserva antes de borrar el otro: las FK son SET NULL o CASCADE, así que lo que quede
# apuntando al borrado se pierde sin aviso (órdenes sin cliente, preventivos borrados).
CUSTOMER_REFERENCE_SPECS = (
    ("devices_customer", "devices", "customer_id"),
    ("devices_mg_venta_customer", "devices", "mg_venta_customer_id"),
    ("device_mg_events_venta_customer", "device_mg_events", "venta_customer_id"),
    ("delivery_orders_customer", "delivery_orders", "customer_id"),
    ("preventivo_planes_customer", "preventivo_planes", "customer_id"),
    ("route_locations_customer", "route_locations", "customer_id"),
    ("ingresos_cliente_original", "ingresos", "cliente_original_id"),
)


def _columns(table: str) -> set[str]:
    # En PostgreSQL, describir una tabla inexistente aborta la transacción aunque se
    # capture el error: primero se mira que exista.
    if table not in connection.introspection.table_names():
        return set()
    return table_columns(table)


def merge_conflicts(source_id: int, target_id: int) -> list[str]:
    """Motivos por los que no se puede unificar sin intervención manual."""
    conflicts: list[str] = []
    columns = _columns("preventivo_planes")
    if {"customer_id", "activa"}.issubset(columns):
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(DISTINCT customer_id)
                  FROM preventivo_planes
                 WHERE activa = TRUE
                   AND customer_id IN (%s, %s)
                """,
                [source_id, target_id],
            )
            if int(cur.fetchone()[0] or 0) > 1:
                conflicts.append(
                    "Los dos clientes tienen un plan de preventivos activo. "
                    "Desactivá uno de los dos planes antes de unificar."
                )
    return conflicts


def move_customer_references(source_id: int, target_id: int) -> dict[str, int]:
    moved: dict[str, int] = {}
    with connection.cursor() as cur:
        for key, table, column in CUSTOMER_REFERENCE_SPECS:
            if column not in _columns(table):
                moved[key] = 0
                continue
            cur.execute(f"UPDATE {table} SET {column} = %s WHERE {column} = %s", [target_id, source_id])
            moved[key] = int(cur.rowcount or 0)
        # Lo que el origen había absorbido en unificaciones anteriores pasa al destino
        # antes de borrarlo: la FK es CASCADE y se perdería.
        if "customer_id" in _columns(ABSORBED_CODES_TABLE):
            cur.execute(
                f"UPDATE {ABSORBED_CODES_TABLE} SET customer_id = %s WHERE customer_id = %s",
                [target_id, source_id],
            )
    return moved


def _customer_codes(row: dict[str, Any]) -> set[str]:
    return {code for code in (clean_upper(row.get("cod_empresa")), clean_upper(row.get("bejerman_cod_empresa"))) if code}


def load_customer_codes(customer_id: int) -> dict[str, Any] | None:
    """Foto de los códigos de un cliente, para comparar antes y después de unificar."""
    columns = table_columns("customers")
    select = [
        "id",
        "razon_social",
        *(name if name in columns else f"NULL AS {name}" for name in ("cod_empresa", "bejerman_cod_empresa", "bejerman_company_key")),
    ]
    with connection.cursor() as cur:
        cur.execute(f"SELECT {', '.join(select)} FROM customers WHERE id = %s", [customer_id])
        row = cur.fetchone()
        if not row:
            return None
        return dict(zip([col[0] for col in cur.description], row))


def record_absorbed_codes(
    target_id: int,
    previous_rows: list[dict[str, Any] | None],
    *,
    user_id: int | None = None,
) -> list[str]:
    """Deja apuntando al cliente conservado los códigos de Bejerman que dejaron de existir.

    `previous_rows` son las fotos de origen y destino de antes de unificar
    (`load_customer_codes`). Todo código que tenían y que el destino ya no tiene queda
    registrado: si no, cuando Bejerman tiene dos fichas del mismo cliente (`ALC` y
    `ALCLA`), la próxima sincronización no encuentra `ALC` en NEXORA y vuelve a crear el
    duplicado. Hay que llamarla con el destino ya actualizado.
    """
    if "cod_empresa" not in _columns(ABSORBED_CODES_TABLE):
        return []
    target = load_customer_codes(target_id)
    if not target:
        return []

    with connection.cursor() as cur:
        target_codes = _customer_codes(target)
        recorded: list[str] = []
        for row in previous_rows:
            if not row:
                continue
            company_key = clean_upper(row.get("bejerman_company_key"))
            for code in sorted(_customer_codes(row) - target_codes - set(recorded)):
                cur.execute(
                    f"""
                    INSERT INTO {ABSORBED_CODES_TABLE}
                           (customer_id, company_key, cod_empresa, source_customer_id, source_razon_social, created_by)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (company_key, cod_empresa) DO UPDATE
                       SET customer_id = EXCLUDED.customer_id,
                           source_customer_id = EXCLUDED.source_customer_id,
                           source_razon_social = EXCLUDED.source_razon_social,
                           created_by = EXCLUDED.created_by
                    """,
                    [target_id, company_key, code, row.get("id"), clean(row.get("razon_social")) or None, user_id],
                )
                recorded.append(code)
    return recorded
