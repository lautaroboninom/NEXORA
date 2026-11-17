"""Sincronización verificada de precios sobre remitos ya registrados.

No vuelve a importar comprobantes ni ejecuta movimientos de stock. El plazo
comercial de texto libre se conserva en NEXORA: no equivale a una condición de
venta del maestro de Bejerman.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable

from .bejerman_remito_price_fix import (
    BejermanRemitoPriceFixError,
    QUANTITY_TOLERANCE,
    RemitoPriceLineTarget,
    clean_text,
    clean_upper,
    money_decimal,
    perform_bejerman_remito_price_fix,
    targets_from_delivery_order,
)


def _review(message: str) -> None:
    raise BejermanRemitoPriceFixError("BEJERMAN_COMMERCIAL_CORRECTION_REVIEW_REQUIRED", message)


def _document_orders(order: dict[str, Any]) -> list[dict[str, Any]]:
    """Distribuye los precios usando las asignaciones físicas de cada remito."""
    group = order.get("bejermanRemitoGroup") or {}
    if not isinstance(group, dict):
        group = {}
    links = [link for link in order.get("remitos") or [] if isinstance(link, dict)]
    if links:
        if order.get("remitoSetStatus") != "complete":
            _review("Primero deben completarse y conciliarse todos los remitos de la orden.")
        latest_batch = clean_text(links[-1].get("batchId"))
        links = [link for link in links if not latest_batch or clean_text(link.get("batchId")) == latest_batch]
    else:
        links = [{
            "groupId": group.get("id") or order.get("bejermanRemitoGroupId") or order.get("id"),
            "remitoNumber": group.get("remitoNumber") or order.get("remitoNumber"),
            "companyKey": group.get("companyKey") or order.get("companyKey"),
            "status": group.get("status") or "generated",
        }]

    items = {clean_text(item.get("id")): item for item in order.get("items") or [] if isinstance(item, dict)}
    totals = {item_id: Decimal("0") for item_id in items}
    documents: list[dict[str, Any]] = []
    seen_documents: set[tuple[str, str]] = set()
    for link in links:
        if link.get("uncertain") or link.get("status") not in {"generated", "reconciled"}:
            _review("El remito necesita conciliación antes de corregir sus precios.")
        company = clean_upper(link.get("companyKey") or group.get("companyKey") or order.get("companyKey"))
        if company not in {"SEPID", "MGBIO"}:
            _review("No se pudo identificar la empresa del remito con seguridad.")
        number = clean_text(link.get("remitoNumber"))
        if not number or (company, number) in seen_documents:
            _review("No se pudo identificar un conjunto único de remitos para corregir.")
        seen_documents.add((company, number))
        customer_code = clean_text(group.get("customerCode") or order.get("bejermanCustomerCode"))
        if not customer_code:
            _review("La corrección necesita el código Bejerman del cliente del remito.")
        allocations = link.get("allocations") or []
        document_items: list[dict[str, Any]] = []
        if allocations:
            for allocation in allocations:
                item_id = clean_text(allocation.get("itemId"))
                item = items.get(item_id)
                if not item:
                    _review("Las asignaciones del remito no coinciden con los renglones de la orden.")
                quantity = money_decimal(allocation.get("quantity"))
                if quantity <= 0:
                    _review("Las asignaciones del remito contienen una cantidad inválida.")
                partidas = [
                    {**partida, "assignedQuantity": partida.get("quantity")}
                    for partida in allocation.get("partidas") or [] if isinstance(partida, dict)
                ]
                if partidas and abs(sum((money_decimal(p.get("assignedQuantity")) for p in partidas), Decimal("0")) - quantity) > QUANTITY_TOLERANCE:
                    _review("Las cantidades por partida no coinciden con la asignación del remito.")
                if item.get("partidas") and not partidas:
                    _review("Falta la distribución de partidas del remito; requiere conciliación.")
                document_items.append({**item, "quantity": quantity, "partidas": partidas})
                totals[item_id] += quantity
        elif len(links) == 1:
            document_items = list(items.values())
            for item_id, item in items.items():
                totals[item_id] += money_decimal(item.get("quantity"))
        else:
            _review("Los remitos múltiples necesitan asignaciones completas para corregir precios.")
        documents.append({
            **order,
            "companyKey": company,
            "remitoNumber": number,
            "bejermanRemitoGroup": {
                **group,
                "id": clean_text(link.get("groupId")) or f"correccion-{len(documents) + 1}",
                "companyKey": company,
                "customerCode": customer_code,
                "remitoNumber": number,
            },
            "items": document_items,
        })
    if len({document["companyKey"] for document in documents}) != 1:
        _review("La corrección de remitos de distintas empresas requiere revisión.")
    for item_id, item in items.items():
        if abs(totals[item_id] - money_decimal(item.get("quantity"))) > QUANTITY_TOLERANCE:
            _review("Las asignaciones no cubren exactamente las cantidades de la orden.")
    return documents


def _verify_rows(targets: list[RemitoPriceLineTarget], rows: list[dict[str, Any]]) -> None:
    expected = {
        (target.remito_number, target.item_id, target.partida): target for target in targets
    }
    if len(expected) != len(targets) or len(rows) != len(targets):
        _review("La respuesta de Bejerman no permite verificar todos los renglones de forma única.")
    seen: set[tuple[str, str, str]] = set()
    for row in rows:
        key = (clean_text(row.get("remito_number")), clean_text(row.get("item_id")), clean_text(row.get("partida")))
        target = expected.get(key)
        if not target or key in seen:
            _review("La respuesta de Bejerman no coincide con los renglones enviados.")
        seen.add(key)
        factor = money_decimal(row.get("price_factor"))
        if factor < 1:
            _review("El factor de IVA devuelto por Bejerman es inválido.")
        if (
            abs(money_decimal(row.get("verified_unit_price")) - target.unit_price * factor) > QUANTITY_TOLERANCE
            or abs(money_decimal(row.get("verified_discount_percent")) - target.discount_percent) > QUANTITY_TOLERANCE
            or abs(money_decimal(row.get("verified_line_amount")) - (target.line_net + (target.line_net * (factor - 1)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))) > QUANTITY_TOLERANCE
        ):
            raise BejermanRemitoPriceFixError(
                "BEJERMAN_COMMERCIAL_CORRECTION_NOT_VERIFIED",
                "No se pudieron confirmar los precios y descuentos en Bejerman. Revise el remito antes de volver a guardar.",
            )


def sync_delivery_order_commercial_correction(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    executor: Callable[..., list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    documents = _document_orders(after)
    try:
        targets = [target for document in documents for target in targets_from_delivery_order(document, document["items"])]
    except ValueError as exc:
        raise BejermanRemitoPriceFixError(
            "BEJERMAN_COMMERCIAL_CORRECTION_REVIEW_REQUIRED",
            f"No se pudo identificar el remito de venta para corregir sus precios: {exc}",
        ) from exc
    previous_items = {clean_text(item.get("id")): item for item in before.get("items") or [] if isinstance(item, dict)}
    prices_changed = any(
        money_decimal(item.get("unitPrice") or 0) != money_decimal(previous_items.get(clean_text(item.get("id")), {}).get("unitPrice") or 0)
        or money_decimal(item.get("discountPercent") or 0) != money_decimal(previous_items.get(clean_text(item.get("id")), {}).get("discountPercent") or 0)
        for item in after.get("items") or [] if isinstance(item, dict)
    )
    result = perform_bejerman_remito_price_fix(
        targets, company_key=documents[0]["companyKey"], apply=prices_changed, executor=executor,
    )
    _verify_rows(targets, result["rows"])
    return {
        "correctionScope": "nexora_and_bejerman",
        "bejermanRemitoModified": prices_changed,
        "bejermanSync": {
            "verified": True,
            "pricesVerified": True,
            "pricesModified": prices_changed,
            "deadlineSynced": False,
            "deadlineChanged": clean_text(before.get("commercialDeadline")) != clean_text(after.get("commercialDeadline")),
            "companyKey": documents[0]["companyKey"],
            "lineCount": len(targets),
            "remitoNumbers": [document["remitoNumber"] for document in documents],
            "backupName": result.get("backupName") if prices_changed else None,
        },
    }
