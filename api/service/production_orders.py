"""Órdenes MoviVac: reserva, salida de componentes e ingreso de equipos en Bejerman."""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .bejerman_sdk import BejermanSDKClient, first_value
from .repuestos_bejerman_reader import validate_repuestos_environment
from .repuestos_bejerman_sync import code_key, fetch_stock, publish_stock, uncertain_stock_keys
from .repuestos_compras import lookup_repuestos_stock_document
from .repuestos_movimientos import CAUSA_KEY, verify_evidence
from .production_reservation_lock import (
    production_reservation_lock, production_guard_owner, require_production_guard_owner,
    ProductionReservationBusy,
)
from .production_finished_product import (
    SUPPORTED_PRODUCTS, inspect_finished_product, prepare_finished_entry,
    require_unused_finished_number, finished_stock_snapshot,
    finished_stock_increased_exactly, verify_finished_document,
)
from .device_identity import equipment_serial_key
from .repuestos_stock import decimal, get_stock_summary, json_value, stock_lock


COMPANY = "SEPID"
DEPOSIT = "VAL"
ACTIVE_STATUSES = ("reservada", "confirmando", "requiere_revision")
CATALOG_PATH = Path(__file__).resolve().parent / "data" / "movivac_catalog.json"
CONFIRM_LOCK = 8_106_202_611_050_001


def _rows(sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        if cursor.description is None:
            return []
        fields = [column[0] for column in cursor.description]
        return [dict(zip(fields, values)) for values in cursor.fetchall()]


def _one(sql, params=()):
    rows = _rows(sql, params)
    return rows[0] if rows else None


def _execute(sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)


@lru_cache(maxsize=1)
def _catalog():
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def public_catalog():
    source = _catalog()
    return {
        "productos": [p for p in source["productos"] if p["id"] in SUPPORTED_PRODUCTS],
        "variantes": source["variantes"],
        "empresa": COMPANY,
        "deposito": DEPOSIT,
    }


def _positive_int(value, field):
    try:
        result = int(str(value))
    except (TypeError, ValueError):
        raise ValidationError({field: "Debe ser un número entero positivo."})
    if result <= 0 or result > 10000:
        raise ValidationError({field: "Debe estar entre 1 y 10000."})
    return result


def _text(value):
    return str(value or "").strip()


def _selection(data):
    catalog = _catalog()
    product_code = _text(data.get("producto_id"))
    version_code = _text(data.get("version_id"))
    product = next((p for p in catalog["productos"] if p["id"] == product_code), None)
    if not product:
        raise ValidationError({"producto_id": "Producto no válido."})
    if product_code not in SUPPORTED_PRODUCTS:
        raise ValidationError({"producto_id": "La producción de placas todavía no admite órdenes de equipo terminado."})
    version = next((v for v in product["versiones"] if v["id"] == version_code), None)
    if not version or not version["activa"]:
        raise ValidationError({"version_id": "La versión no está activa para este producto."})
    quantity = _positive_int(data.get("cantidad"), "cantidad")
    if _text(data.get("empresa") or COMPANY).upper() != COMPANY:
        raise ValidationError({"empresa": "La empresa de esta producción debe ser SEPID."})
    if _text(data.get("deposito") or DEPOSIT).upper() != DEPOSIT:
        raise ValidationError({"deposito": "El depósito de esta producción debe ser VAL."})
    valve = _text(data.get("valvula_id"))
    power = _text(data.get("fuente_id"))
    if product.get("requiere_variantes", True):
        for field, chosen, family in (
            ("valvula_id", valve, "valvula"),
            ("fuente_id", power, "fuente"),
        ):
            if not any(option["id"] == chosen for option in catalog["variantes"][family]):
                raise ValidationError({field: "Elegí una variante válida."})
    elif valve or power:
        raise ValidationError("La placa no admite variantes de válvula o fuente.")
    return product, version, valve, power, quantity


def _requirements(product, version, valve, power, quantity):
    per_code = defaultdict(Decimal)
    names = {}
    for item in _catalog()["bom"]:
        if item["producto_id"] == product["id"] and item["version_id"] == version["id"]:
            code = item["codigo"]
            per_code[code] += Decimal(item["cantidad"])
            names.setdefault(code, item["nombre"])
    if not per_code:
        raise ValidationError("La versión seleccionada no tiene una receta cargada.")
    for family, option_id in (("valvula", valve), ("fuente", power)):
        if not option_id:
            continue
        option = next(v for v in _catalog()["variantes"][family] if v["id"] == option_id)
        for delta in option["deltas"]:
            code = delta["codigo"]
            if code == "-":
                continue
            per_code[code] += Decimal(delta["cantidad"])
            names.setdefault(code, delta.get("nombre") or code)
    result = []
    for code in sorted(per_code):
        per_unit = per_code[code]
        if per_unit < 0:
            raise ValidationError(f"La variante deja una cantidad negativa para el componente {code}.")
        if per_unit:
            result.append({
                "codigo": code,
                "nombre": names[code],
                "por_unidad": per_unit,
                "requerido": per_unit * quantity,
            })
    return result


def _catalog_by_code(codes, *, lock=False):
    if not codes:
        return {}
    suffix = " FOR UPDATE" if lock else ""
    rows = _rows(
        """SELECT id,codigo,nombre,bejerman_codigo,activo,
                  COALESCE(tipo_articulo,'nuevo') AS tipo_articulo,
                  bejerman_controla_stock,bejerman_controla_partida,bejerman_factor_conversion,
                  bejerman_tiene_um2
             FROM catalogo_repuestos
            WHERE UPPER(BTRIM(bejerman_codigo))=ANY(%s)
            ORDER BY id""" + suffix,
        [[code_key(code) for code in codes]],
    )
    result = {}
    for row in rows:
        key = code_key(row["bejerman_codigo"])
        if key in result:
            raise ValidationError(f"El código Bejerman {key} tiene más de un vínculo en NEXORA.")
        result[key] = row
    return result


def _available(row):
    value = row.get("availableQuantity")
    if value is None:
        real = row.get("realQuantity")
        if real is None:
            raise ValueError("La lectura de Bejerman no informa el stock real.")
        value = decimal(real) - decimal(row.get("committedQuantity"))
    return decimal(value)


def _remote_breakdown(rows, code, controls_lots):
    matched = [row for row in rows if code_key(row.get("articleCode")) == code_key(code)]
    totals = [row for row in matched if not _text(row.get("partida"))]
    details = [row for row in matched if _text(row.get("partida"))]
    effective = totals if totals else details
    real = sum((decimal(row["realQuantity"]) for row in effective), Decimal(0))
    available = sum((_available(row) for row in effective), Decimal(0))
    if real < 0:
        raise ValueError(f"El stock real de {code} en {DEPOSIT} es negativo.")
    if controls_lots:
        if real > 0 and not details:
            raise ValueError(f"El artículo {code} controla partida, pero Bejerman no informa sus partidas.")
        if totals and details:
            detail_real = sum((decimal(row["realQuantity"]) for row in details), Decimal(0))
            detail_available = sum((_available(row) for row in details), Decimal(0))
            if detail_real != real or detail_available != available:
                raise ValueError(f"El total y las partidas de {code} no coinciden en {DEPOSIT}.")
    elif any(decimal(row["realQuantity"]) != 0 or _available(row) != 0 for row in details):
        raise ValueError(f"El artículo {code} no controla partida, pero Bejerman informa stock por partida.")
    return real, available, details if controls_lots else totals


def _configuration_warnings():
    warnings = []
    if not bool(getattr(settings, "BEJERMAN_PRODUCTION_ENABLED", False)):
        warnings.append("La emisión de producción está deshabilitada.")
    cause = _text(getattr(settings, "BEJERMAN_PRODUCTION_CAUSA", "")).upper()
    if cause != "FAB":
        warnings.append("La causa de stock para producción debe ser FAB.")
    return warnings


def _evaluate(requirements, catalog, remote_rows, *, exclude_order_id=None):
    ids = [row["id"] for row in catalog.values()]
    summaries = get_stock_summary(ids, deposito=DEPOSIT, exclude_production_order_id=exclude_order_id)
    uncertain = uncertain_stock_keys()
    components = []
    warnings = _configuration_warnings()
    for item in requirements:
        code = code_key(item["codigo"])
        row = catalog.get(code)
        issues = []
        if not row:
            issues.append(f"El componente {code} no está vinculado con el código Bejerman en NEXORA.")
        elif not row.get("activo"):
            issues.append(f"El componente {code} está inactivo en NEXORA.")
        elif row.get("tipo_articulo") != "nuevo":
            issues.append(f"El componente {code} no está registrado como repuesto nuevo.")
        control = row.get("bejerman_controla_stock") if row else None
        if row and control is None:
            issues.append(f"No se conoce si el componente {code} controla stock en Bejerman.")
        no_control = control is False
        if row and control is True:
            if row.get("bejerman_controla_partida") not in (True, False):
                issues.append(f"No se conoce si el componente {code} controla partida.")
            factor = row.get("bejerman_factor_conversion")
            if factor is None:
                issues.append(f"Falta el factor de conversión de unidades de {code}.")
            elif decimal(factor) != 1:
                issues.append(f"El componente {code} tiene factor de conversión distinto de 1.")
            if (row["id"], DEPOSIT) in uncertain:
                issues.append(f"Hay un movimiento de {code} en {DEPOSIT} pendiente de conciliación.")
        real = available = final = None
        budget_reserved = production_reserved = pending = adjustment_out = Decimal(0)
        if row and control is True and not issues:
            try:
                real, available, _ = _remote_breakdown(remote_rows, code, row["bejerman_controla_partida"])
                summary = summaries.get(row["id"]) or {}
                deposit = next((d for d in summary.get("stock_depositos", []) if d.get("deposito") == DEPOSIT), None)
                if deposit is None:
                    raise ValueError(f"No se pudo proyectar la disponibilidad de {code} en {DEPOSIT}.")
                budget_reserved = decimal(deposit.get("reservado_presupuestos"))
                production_reserved = decimal(deposit.get("reservado_produccion"))
                pending = decimal(deposit.get("consumo_pendiente"))
                adjustment_out = decimal(deposit.get("ajuste_salida_pendiente"))
                final = available - budget_reserved - production_reserved - pending - adjustment_out
            except ValueError as exc:
                issues.append(str(exc))
        sufficient = bool(row and not issues and (no_control or (final is not None and final >= item["requerido"])))
        if row and control is True and final is not None and final < item["requerido"]:
            issues.append(f"Stock disponible insuficiente de {code} en {DEPOSIT}.")
        warnings.extend(issues)
        fmt = lambda value: str(value) if value is not None else None
        held = budget_reserved + production_reserved
        pending_out = pending + adjustment_out
        components.append({
            "codigo": code, "nombre": item["nombre"],
            "repuesto_id": row["id"] if row else None,
            "por_unidad": str(item["por_unidad"]), "requerido": str(item["requerido"]),
            "sin_control_stock": no_control, "suficiente": sufficient,
            "stock_real_val": fmt(real), "stock_disponible_val": fmt(available),
            "stock_val": fmt(available), "reservado_presupuestos": fmt(budget_reserved) if row else None,
            "reservado_produccion": fmt(production_reserved) if row else None,
            "consumo_pendiente": fmt(pending) if row else None,
            "ajuste_salida_pendiente": fmt(adjustment_out) if row else None,
            "operaciones_pendientes": fmt(pending_out) if row else None,
            "disponible_final": fmt(final), "disponible": fmt(final),
            "nexora_stock": fmt(real), "nexora_reservado": fmt(held),
            "nexora_disponible": fmt(final), "bejerman_stock": fmt(real),
            "bejerman_reservado": fmt(held), "bejerman_disponible": fmt(final),
        })
    return {"puede_reservar": bool(components) and all(c["suficiente"] for c in components) and not warnings,
            "componentes": components, "avisos": warnings, "empresa": COMPANY, "deposito": DEPOSIT}


def _client(actor_user_id):
    try:
        validate_repuestos_environment()
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return BejermanSDKClient(company_key=COMPANY, actor_user_id=actor_user_id, allow_system_credentials=True)


def preflight(data, actor_user_id, *, exclude_order_id=None, client=None):
    product, version, valve, power, quantity = _selection(data)
    requirements = _requirements(product, version, valve, power, quantity)
    owns_client = client is None
    client = client or _client(actor_user_id)
    try:
        with production_reservation_lock(), stock_lock(blocking=False) as stock_acquired:
            if not stock_acquired:
                raise ProductionReservationBusy()
            catalog = _catalog_by_code([item["codigo"] for item in requirements])
            try:
                rows = fetch_stock(client, DEPOSIT)
                snapshot = _evaluate(requirements, catalog, rows, exclude_order_id=exclude_order_id)
                return _check_lot_availability(requirements, catalog, rows, snapshot,
                                               exclude_order_id=exclude_order_id)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
    finally:
        if owns_client:
            client.close()


def _order_data(order):
    result = dict(order)
    catalog = _catalog()
    product = next((p for p in catalog["productos"] if p["id"] == order["product_code"]), None)
    version = next((v for v in product["versiones"] if v["id"] == order["version_code"]), None) if product else None
    result["estado"] = order["status"]
    result["producto_id"] = order["product_code"]
    result["producto_nombre"] = product["nombre"] if product else order["product_code"]
    result["version_id"] = order["version_code"]
    result["version_nombre"] = version["nombre"] if version else order["version_code"]
    result["valvula_id"] = order["valve_variant_code"]
    result["fuente_id"] = order["power_variant_code"]
    result["cantidad"] = order["quantity"]
    result["empresa"] = order["company_key"]
    result["deposito"] = order["deposit_code"]
    result["comentario"] = order["comment"]
    result["bejerman_comprobante"] = order["bejerman_document_number"]
    result["error"] = order["bejerman_error"]
    for field in ("bejerman_request", "bejerman_response", "bejerman_before"):
        result.pop(field, None)
    return result


def list_orders():
    orders = _rows(
        "SELECT * FROM production_orders ORDER BY id DESC LIMIT 100"
    )
    return {"ordenes": [_order_data(order) for order in orders]}


def get_order(order_id):
    order = _one("SELECT * FROM production_orders WHERE id=%s", [order_id])
    if not order:
        raise ValidationError("Orden de producción no encontrada.")
    result = _order_data(order)
    result["componentes"] = [
        {
            "codigo": row["codigo"],
            "nombre": row["nombre"],
            "por_unidad": str(row["por_unidad"]),
            "requerido": str(row["requerido"]),
            "sin_control_stock": row["controla_stock"] is False,
        }
        for row in _rows(
            "SELECT codigo, nombre, por_unidad, requerido, controla_stock FROM production_order_components "
            "WHERE order_id=%s ORDER BY codigo",
            [order_id],
        )
    ]
    result["series"] = [row["serial"] for row in _rows(
        "SELECT serial FROM production_finished_units WHERE order_id=%s ORDER BY position", [order_id])]
    result["documentos"] = [{"tipo": row["kind"], "numero": row["document_number"],
                             "estado": row["state"], "fecha": row["confirmed_at"],
                             "error": row["last_error"]} for row in _rows(
        "SELECT kind,document_number,state,confirmed_at,last_error FROM production_stock_documents "
        "WHERE order_id=%s ORDER BY CASE kind WHEN 'SAL' THEN 0 ELSE 1 END", [order_id])]
    return result


def create_order(data, actor_user_id, *, client=None):
    product, version, valve, power, quantity = _selection(data)
    requirements = _requirements(product, version, valve, power, quantity)
    owns_client = client is None
    client = client or _client(actor_user_id)
    try:
        # El mismo bloqueo se usa para lectura, reserva y envío de movimientos.
        with production_reservation_lock(), stock_lock(blocking=False) as stock_acquired:
            if not stock_acquired:
                raise ProductionReservationBusy()
            catalog = _catalog_by_code([item["codigo"] for item in requirements])
            rows = fetch_stock(client, DEPOSIT)
            snapshot = _evaluate(requirements, catalog, rows)
            snapshot = _check_lot_availability(requirements, catalog, rows, snapshot)
            if not snapshot["puede_reservar"]:
                raise ValidationError({"stock": snapshot})
            comment = _text(data.get("comentario"))[:1000]
            with transaction.atomic():
                order = _one(
                    """INSERT INTO production_orders
                       (product_code,version_code,valve_variant_code,power_variant_code,
                        quantity,company_key,deposit_code,status,comment,created_by)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,'reservada',%s,%s) RETURNING *""",
                    [product["id"], version["id"], valve or None, power or None,
                     quantity, COMPANY, DEPOSIT, comment, actor_user_id],
                )
                for item in requirements:
                    row = catalog[code_key(item["codigo"])]
                    _execute(
                        """INSERT INTO production_order_components
                           (order_id,repuesto_id,codigo,nombre,por_unidad,requerido,
                            controla_stock,controla_partida,factor_conversion)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        [order["id"],row["id"],item["codigo"],item["nombre"],
                         item["por_unidad"],item["requerido"],row["bejerman_controla_stock"],
                         row["bejerman_controla_partida"],row["bejerman_factor_conversion"]],
                    )
            return get_order(order["id"])
    finally:
        if owns_client:
            client.close()


def cancel_order(order_id):
    with transaction.atomic():
        order = _one("SELECT id, status FROM production_orders WHERE id=%s FOR UPDATE", [order_id])
        if not order:
            raise ValidationError("Orden de producción no encontrada.")
        if order["status"] != "reservada":
            raise ValidationError("Sólo se puede anular una orden reservada.")
        _execute(
            "UPDATE production_orders SET status='anulada', cancelled_at=NOW(), updated_at=NOW() WHERE id=%s",
            [order_id],
        )
    return get_order(order_id)


def _order_requirements(order_id):
    return _rows(
        "SELECT repuesto_id,codigo,nombre,por_unidad,requerido,controla_stock,"
        "controla_partida,factor_conversion FROM production_order_components "
        "WHERE order_id=%s ORDER BY codigo", [order_id])


def _lot_holds(repuesto_ids, *, exclude_order_id):
    """Compromisos en una sola foto; el lock de reservas debe estar adquirido."""
    if not repuesto_ids:
        return []
    ids = sorted({int(value) for value in repuesto_ids})
    return _rows("""
        WITH latest AS (
          SELECT id,ingreso_id,estado,
                 ROW_NUMBER() OVER (PARTITION BY ingreso_id ORDER BY COALESCE(version_num,1) DESC,id DESC) AS rn
            FROM quotes
        ), commitments AS (
          SELECT qi.repuesto_id,'presupuesto' AS clase,
                 BTRIM(COALESCE(qi.stock_partida,'')) AS partida,qi.qty AS cantidad
            FROM latest q
            JOIN ingresos i ON i.id=q.ingreso_id
            JOIN quote_items qi ON qi.quote_id=q.id
            JOIN catalogo_repuestos cr ON cr.id=qi.repuesto_id
           WHERE q.rn=1 AND CAST(q.estado AS TEXT) IN ('pendiente','presupuestado','emitido')
             AND CAST(i.estado AS TEXT) NOT IN
                 ('entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
             AND qi.tipo='repuesto' AND qi.qty>0 AND COALESCE(cr.bejerman_controla_stock,TRUE)
             AND qi.repuesto_id=ANY(%s::int[]) AND COALESCE(NULLIF(qi.stock_deposito,''),'VAL')=%s
          UNION ALL
          SELECT c.repuesto_id,'produccion','',c.requerido
            FROM production_order_components c JOIN production_orders o ON o.id=c.order_id
           WHERE o.status IN ('reservada','confirmando','requiere_revision')
             AND COALESCE(c.controla_stock,TRUE) AND (%s::bigint IS NULL OR o.id<>%s::bigint)
             AND c.repuesto_id=ANY(%s::int[]) AND o.deposit_code=%s
          UNION ALL
          SELECT NULLIF(item->>'repuesto_id','')::integer,
                 CASE WHEN o.tipo='consumo' THEN 'consumo' ELSE 'ajuste' END,
                 BTRIM(COALESCE(item->>'partida','')),
                 COALESCE(NULLIF(item->>'cantidad','')::numeric,0)
            FROM repuestos_presupuesto_operaciones o
            CROSS JOIN LATERAL jsonb_array_elements(COALESCE(o.request_payload->'items','[]'::jsonb)) item
           WHERE o.tipo IN ('consumo','ajuste_salida')
             AND o.estado NOT IN ('succeeded','cancelled')
             AND NULLIF(item->>'repuesto_id','')::integer=ANY(%s::int[])
             AND COALESCE(NULLIF(item->>'deposito',''),'VAL')=%s
             AND COALESCE(NULLIF(item->>'cantidad','')::numeric,0)>0
             AND COALESCE(o.response_payload #>>
                 ARRAY['documents',COALESCE(NULLIF(item->>'deposito',''),'VAL'),'status'],'')<>'confirmed'
        )
        SELECT repuesto_id,clase,partida,SUM(cantidad) AS cantidad
          FROM commitments GROUP BY repuesto_id,clase,partida
        """, [ids, DEPOSIT, exclude_order_id, exclude_order_id, ids, DEPOSIT, ids, DEPOSIT])


def _plan_lot_allocations(requirements, remote_rows, snapshot, holds):
    """Deja disponibles las partidas y cantidades comprometidas por otros circuitos."""
    categories = {
        "presupuesto": "reservado_presupuestos", "produccion": "reservado_produccion",
        "consumo": "consumo_pendiente", "ajuste": "ajuste_salida_pendiente",
    }
    summary = {}
    for item in snapshot.get("componentes", []):
        key = code_key(item.get("codigo"))
        if key in summary:
            raise ValidationError(f"El componente {key} figura más de una vez en la revisión de stock.")
        summary[key] = item
    grouped = defaultdict(lambda: defaultdict(Decimal))
    totals = defaultdict(lambda: defaultdict(Decimal))
    for hold in holds:
        rid = int(hold["repuesto_id"])
        category = hold["clase"]
        if category not in categories:
            raise ValidationError("No se reconoce una reserva de stock; requiere revisión.")
        amount = decimal(hold["cantidad"])
        if amount < 0:
            raise ValidationError("Una reserva de stock tiene cantidad negativa; requiere revisión.")
        partida = _text(hold.get("partida"))
        grouped[rid][partida] += amount
        totals[rid][category] += amount
    allocations = {}
    seen = set()
    for requirement in requirements:
        if requirement["controla_stock"] is False:
            continue
        code = code_key(requirement["codigo"])
        if code in seen:
            raise ValidationError(f"El componente {code} figura más de una vez en la orden.")
        seen.add(code)
        rid = int(requirement["repuesto_id"])
        component = summary.get(code)
        if not component or component.get("repuesto_id") != rid:
            raise ValidationError(f"La revisión de stock de {code} cambió; volvé a intentarlo.")
        for category, field in categories.items():
            if component.get(field) is None or decimal(component[field]) != totals[rid][category]:
                raise ValidationError(f"Las reservas de {code} cambiaron; volvé a revisar el stock.")
        _, _, rows = _remote_breakdown(remote_rows, code, requirement["controla_partida"])
        lots = defaultdict(Decimal)
        for row in rows:
            lots[_text(row.get("partida"))] += _available(row)
        if any(available < 0 for available in lots.values()):
            raise ValidationError(f"Una partida de {code} tiene disponibilidad negativa.")
        if requirement["controla_partida"] and "" in lots:
            raise ValidationError(f"Falta la partida del artículo {code}.")
        for partida, held in grouped[rid].items():
            if not partida:
                continue
            if not requirement["controla_partida"] or partida not in lots or held > lots[partida]:
                raise ValidationError(f"La reserva de {code}, partida {partida}, no coincide con Bejerman.")
            lots[partida] -= held
        unassigned = grouped[rid].get("", Decimal(0))
        free = sum(lots.values(), Decimal(0)) - unassigned
        remaining = decimal(requirement["requerido"])
        if remaining <= 0:
            raise ValidationError(f"La cantidad de {code} no es válida.")
        if free < remaining:
            raise ValidationError(f"El stock por partidas disponible de {code} es insuficiente.")
        allocations[code] = []
        for partida, available in sorted(lots.items()):
            take = min(available, remaining)
            if take > 0:
                allocations[code].append((partida, take))
                remaining -= take
            if remaining == 0:
                break
        if remaining:
            raise ValidationError(f"No se pudo asignar el stock por partidas de {code}.")
    return allocations


def _check_lot_availability(requirements, catalog, remote_rows, snapshot, *, exclude_order_id=None):
    if not snapshot.get("puede_reservar"):
        return snapshot
    requested = []
    for requirement in requirements:
        row = catalog.get(code_key(requirement["codigo"]))
        if not row:
            raise ValidationError("Falta la vinculación de un componente con Bejerman.")
        requested.append({**requirement, "repuesto_id": row["id"],
                          "controla_stock": row["bejerman_controla_stock"],
                          "controla_partida": row["bejerman_controla_partida"]})
    try:
        holds = _lot_holds([item["repuesto_id"] for item in requested if item["controla_stock"]],
                           exclude_order_id=exclude_order_id)
        _plan_lot_allocations(requested, remote_rows, snapshot, holds)
    except (ValidationError, ValueError) as exc:
        detail = getattr(exc, "detail", None)
        if isinstance(detail, list):
            message = " ".join(str(item) for item in detail)
        else:
            message = str(detail or exc)
        return {**snapshot, "puede_reservar": False,
                "avisos": [*snapshot.get("avisos", []), message]}
    return snapshot


def _allocate_payload(order, requirements, catalog, remote_rows, *, snapshot, holds):
    number = 81_000_000 + int(order["id"])
    if number > 89_999_999:
        raise ValidationError("Se agotó la numeración reservada para producción.")
    document_number = f"{number:08d}"
    origin = f"NEXORA-PROD-{order['id']}-SAL-{DEPOSIT}"
    cause = _text(getattr(settings, "BEJERMAN_PRODUCTION_CAUSA", "")).upper()
    planned = _plan_lot_allocations(requirements, remote_rows, snapshot, holds)
    items = []
    for requirement in requirements:
        if requirement["controla_stock"] is False:
            continue
        code = code_key(requirement["codigo"])
        article = catalog[code]
        for partida, take in planned[code]:
            amount = int(take) if take == take.to_integral_value() else float(take)
            # Una clase sin segunda unidad (Metros, Kilos) la registra en cero.
            amount_um2 = 0 if article.get("bejerman_tiene_um2") is False else amount
            items.append({
                "Comprobante_FechaEmision": timezone.localdate().isoformat(),
                "Comprobante_Tipo": "SAL", "Comprobante_Letra": "",
                "Comprobante_PtoVenta": "", "Comprobante_Numero": document_number,
                "Comprobante_Art_CodGen": code, "Comprobante_ArtPartida": partida,
                "Comprobante_DescArticulo": _text(article.get("nombre") or requirement["nombre"])[:50],
                "Comprobante_ArtCodTipo": "1", "Comprobante_ArtDeposito": DEPOSIT,
                "Comprobante_CantidadUM1": -amount, "Comprobante_CantidadUM2": -amount_um2,
                "Comprobante_PrecioTotalMonLocal": 0, CAUSA_KEY: cause,
                "Comprobante_IdOrigen": origin,
            })
    if not items:
        raise ValidationError("La orden no contiene componentes con control de stock para emitir.")
    return document_number, items


def _real_stock_for_payload(payload, rows):
    """Congela UM1 y UM2 reales de cada artículo y partida de la salida."""
    wanted = defaultdict(Decimal)
    wanted_um2 = defaultdict(Decimal)
    for item in payload:
        quantity = decimal(item.get("Comprobante_CantidadUM1"))
        if quantity >= 0:
            raise ValueError("La salida de producción contiene una cantidad inválida.")
        key = (code_key(item.get("Comprobante_Art_CodGen")),
               _text(item.get("Comprobante_ArtPartida")))
        if not key[0]:
            raise ValueError("La salida de producción no identifica el artículo.")
        wanted[key] -= quantity
        # Sin segunda unidad (Metros, Kilos) el payload la manda en cero y no baja.
        wanted_um2[key] -= decimal(item.get("Comprobante_CantidadUM2", quantity))
    matched = {}
    for row in rows:
        key = (code_key(row.get("articleCode")), _text(row.get("partida")))
        if key not in wanted:
            continue
        if key in matched:
            raise ValueError("Bejerman devolvió filas duplicadas para un componente y partida.")
        raw = row.get("raw") or {}
        um2 = first_value(raw, ("Art_RealUM2", "ArtRealUM2", "RealUM2", "realQuantityUM2"))
        if um2 is None:
            um2 = row.get("realQuantityUM2")
        if row.get("realQuantity") is None or um2 is None:
            raise ValueError("Bejerman no informa ambas unidades reales del componente.")
        value1, value2 = decimal(row["realQuantity"]), decimal(um2)
        if value1 < 0 or value2 < 0:
            raise ValueError("Bejerman informa stock real negativo de un componente.")
        matched[key] = (value1, value2)
    result = []
    for code, part in sorted(wanted):
        if (code, part) not in matched:
            raise ValueError(f"Bejerman no informa el stock real de {code}, partida {part}.")
        value1, value2 = matched[(code, part)]
        row = {"codigo": code, "partida": part, "stock_real": str(value1),
               "stock_real_um2": str(value2), "cantidad_salida": str(wanted[(code, part)])}
        if wanted_um2[(code, part)] != wanted[(code, part)]:
            row["cantidad_salida_um2"] = str(wanted_um2[(code, part)])
        result.append(row)
    return result


def _real_stock_decreased(before, after):
    previous = {(row["codigo"], row["partida"]): row for row in before}
    current = {(row["codigo"], row["partida"]): row for row in after}
    if not previous or len(previous) != len(before) or len(current) != len(after) or set(previous) != set(current):
        return False
    # La salida en UM2 se guarda sólo si difiere de la UM1 (clases sin segunda unidad).
    return all(decimal(current[key]["stock_real"]) ==
               decimal(row["stock_real"]) - decimal(row["cantidad_salida"]) and
               decimal(current[key]["stock_real_um2"]) ==
               decimal(row["stock_real_um2"]) - decimal(row.get("cantidad_salida_um2", row["cantidad_salida"]))
               for key, row in previous.items())


def _verify_production_evidence(evidence, payload):
    if not verify_evidence(evidence, payload):
        return False
    expected_number = _text(payload[0].get("Comprobante_Numero"))
    if any(_text(row.get("document_number")) != expected_number for row in evidence):
        raise ValueError("El número del comprobante de salida no coincide.")
    cause = _text(payload[0].get(CAUSA_KEY)).upper()
    if not cause or any(_text(row.get('cause')).upper() != cause for row in evidence):
        raise ValueError('El comprobante no registra la causa de producción solicitada.')
    return True


def _review(order_id, message, response=None):
    _execute(
        """
        UPDATE production_orders
           SET status='requiere_revision', bejerman_error=%s,
               bejerman_response=%s::jsonb, updated_at=NOW()
         WHERE id=%s AND status='confirmando'
        """,
        [str(message)[:1000], json_value(response if response is not None else {}), order_id],
    )


def confirm_order(order_id, actor_user_id, *, series=None, client=None, reader=None):
    """Emite SAL y ENT una sola vez; conserva barrera si cualquiera queda incierta."""
    if connection.in_atomic_block or not connection.get_autocommit():
        raise ValidationError("La confirmación requiere una transacción independiente.")
    if not bool(getattr(settings, "BEJERMAN_PRODUCTION_ENABLED", False)):
        raise ValidationError("La emisión de producción está deshabilitada.")
    owns_client = client is None
    client = client or _client(actor_user_id)
    if reader is None:
        from .repuestos_bejerman_reader import read_bejerman_rows
        reader = read_bejerman_rows
    try:
        with production_reservation_lock(), stock_lock(blocking=False) as stock_acquired, production_guard_owner(order_id):
            if not stock_acquired:
                raise ProductionReservationBusy()
            order = _one("SELECT * FROM production_orders WHERE id=%s", [order_id])
            if not order:
                raise ValidationError("Orden de producción no encontrada.")
            if order["status"] != "reservada":
                raise ValidationError("Esta orden ya no está reservada.")
            if order["product_code"] not in SUPPORTED_PRODUCTS:
                raise ValidationError("La producción de placas no admite ingreso de equipo terminado.")
            if _text(getattr(settings, "BEJERMAN_PRODUCTION_CAUSA", "")).upper() != "FAB":
                raise ValidationError("La causa de emisión de fabricación debe estar configurada como FAB.")
            requirements = _order_requirements(order_id)
            catalog = _catalog_by_code([item["codigo"] for item in requirements])
            for item in requirements:
                row = catalog.get(code_key(item["codigo"]))
                if (not row or row["id"] != item["repuesto_id"] or
                    item["controla_stock"] is None or
                    row["bejerman_controla_stock"] != item["controla_stock"] or
                    (item["controla_stock"] and
                     (item["controla_partida"] is None or
                      row["bejerman_controla_partida"] != item["controla_partida"] or
                      item["factor_conversion"] is None or
                      row["bejerman_factor_conversion"] != item["factor_conversion"]))):
                    raise ValidationError(f"Cambió el control del componente {item['codigo']}; requiere revisión.")

            # No se envía una SAL hasta comprobar que también se puede preparar la ENT.
            master = inspect_finished_product(order["product_code"], order["quantity"], series, reader=reader)
            require_production_guard_owner(order_id)
            keys = [equipment_serial_key(item) for item in master["serials"]]
            if _one("""SELECT id FROM production_finished_units
                       WHERE product_code=%s AND serial_key=ANY(%s) LIMIT 1""",
                    [order["product_code"], keys]):
                raise ValidationError({"series": "Un número de serie ya figura en una orden de este artículo."})
            remote = fetch_stock(client, DEPOSIT)
            require_production_guard_owner(order_id)
            snapshot = _evaluate(requirements, catalog, remote, exclude_order_id=order_id)
            if not snapshot["puede_reservar"]:
                raise ValidationError({"stock": snapshot})
            holds = _lot_holds([item["repuesto_id"] for item in requirements if item["controla_stock"]],
                               exclude_order_id=order_id)
            number, sal_payload = _allocate_payload(order, requirements, catalog, remote,
                                                    snapshot=snapshot, holds=holds)
            sal_before = _real_stock_for_payload(sal_payload, remote)
            ent_draft = prepare_finished_entry(
                order_id, order["product_code"], order["quantity"], master["serials"],
                controls_lot=master["controls_lot"], factor_conversion=master["factor_conversion"],
                max_lot_length=master["max_lot_length"], document_number=number,
            )
            ent_payload = ent_draft["renglones"]
            ent_pairs = {(code_key(row["Comprobante_Art_CodGen"]), _text(row["Comprobante_ArtPartida"]))
                         for row in ent_payload}
            if any((code_key(row.get("articleCode")), _text(row.get("partida"))) in ent_pairs for row in remote):
                raise ValidationError({"series": "El stock de Bejerman ya informa una de las partidas indicadas."})
            # La consulta completa de StockPar demostró que estas partidas no existen.
            ent_before = finished_stock_snapshot(ent_payload, remote, allow_absent=True)
            sal_origin = sal_payload[0]["Comprobante_IdOrigen"]
            ent_origin = ent_payload[0]["Comprobante_IdOrigen"]
            require_unused_finished_number(number, reader=reader, kind="SAL")
            require_production_guard_owner(order_id)
            require_unused_finished_number(number, reader=reader, kind="ENT")
            require_production_guard_owner(order_id)
            if lookup_repuestos_stock_document(sal_origin, reader=reader):
                raise ValidationError("Ya existe la salida de esta orden; requiere revisión.")
            if lookup_repuestos_stock_document(ent_origin, reader=reader):
                raise ValidationError("Ya existe la entrada de esta orden; requiere revisión.")
            require_production_guard_owner(order_id)

            component_ids = sorted({int(item["repuesto_id"]) for item in requirements if item["controla_stock"]})
            with transaction.atomic(durable=True):
                current = _one("SELECT status FROM production_orders WHERE id=%s FOR UPDATE", [order_id])
                if not current or current["status"] != "reservada":
                    raise ValidationError("Esta orden cambió de estado.")
                _execute("SELECT movivac_guard_mark(%s,%s::integer[])", [order_id, component_ids])
                for position, serial in enumerate(master["serials"], start=1):
                    _execute("""INSERT INTO production_finished_units(order_id,product_code,position,serial,serial_key)
                                VALUES (%s,%s,%s,%s,%s)""",
                             [order_id,order["product_code"],position,serial,equipment_serial_key(serial)])
                for kind, origin, payload, before, response in (
                    ("SAL", sal_origin, sal_payload, sal_before, {}),
                    ("ENT", ent_origin, ent_payload, ent_before,
                     {"valuacion": ent_draft["valuacion"], "registrar_ficha_nexora": False}),
                ):
                    _execute("""INSERT INTO production_stock_documents
                                (order_id,kind,state,origin,document_number,request_payload,stock_before,response_payload)
                                VALUES (%s,%s,'preparado',%s,%s,%s::jsonb,%s::jsonb,%s::jsonb)""",
                             [order_id,kind,origin,number,json_value(payload),json_value(before),json_value(response)])
                _execute("""UPDATE production_orders SET status='confirmando',
                            bejerman_document_number=%s,bejerman_request=%s::jsonb,
                            bejerman_before=%s::jsonb, updated_at=NOW() WHERE id=%s""",
                         [number,json_value({"SAL": sal_payload,"ENT": ent_payload,
                                            "valuacion": ent_draft["valuacion"]}),
                          json_value({"SAL": sal_before,"ENT": ent_before}),order_id])

            current_kind = "SAL"
            response = evidence = after = None
            try:
                require_production_guard_owner(order_id)
                with transaction.atomic(durable=True):
                    sent = _one("""UPDATE production_stock_documents SET state='enviando',sent_at=NOW()
                                    WHERE order_id=%s AND kind='SAL' AND state='preparado' RETURNING id""", [order_id])
                    if not sent:
                        raise RuntimeError("La salida ya no está preparada; requiere revisión.")
                response = client.ingresar_lista_comprobantes_stock_json(sal_payload, numera_flex="N")
                require_production_guard_owner(order_id)
                evidence = lookup_repuestos_stock_document(sal_origin, reader=reader)
                require_production_guard_owner(order_id)
                if not _verify_production_evidence(evidence, sal_payload):
                    raise ValueError("Bejerman no confirmó la salida; requiere revisión.")
                fresh = fetch_stock(client, DEPOSIT)
                require_production_guard_owner(order_id)
                after = _real_stock_for_payload(sal_payload, fresh)
                if not _real_stock_decreased(sal_before, after):
                    raise ValueError("La baja real en ambas unidades no coincide con la salida.")
                with transaction.atomic(durable=True):
                    confirmed = _one("""UPDATE production_stock_documents SET state='confirmado',confirmed_at=NOW(),
                                    response_payload=%s::jsonb,evidence_payload=%s::jsonb,stock_after=%s::jsonb
                                    WHERE order_id=%s AND kind='SAL' AND state='enviando' RETURNING id""",
                                     [json_value({"respuesta":response}),json_value(evidence),json_value(after),order_id])
                    sent = _one("""UPDATE production_stock_documents SET state='enviando',sent_at=NOW()
                                    WHERE order_id=%s AND kind='ENT' AND state='preparado' RETURNING id""", [order_id])
                    if not confirmed or not sent:
                        raise RuntimeError("Los comprobantes cambiaron de estado; requieren revisión.")

                current_kind = "ENT"
                response = evidence = after = None
                require_production_guard_owner(order_id)
                # Un usuario de Bejerman pudo ocupar una partida después de la SAL.
                # Una nueva lectura de historial y stock debe confirmar que aún está libre.
                inspect_finished_product(order["product_code"], order["quantity"], master["serials"], reader=reader)
                require_production_guard_owner(order_id)
                before_ent_now = fetch_stock(client, DEPOSIT)
                require_production_guard_owner(order_id)
                if any((code_key(row.get("articleCode")), _text(row.get("partida"))) in ent_pairs
                       for row in before_ent_now):
                    raise ValueError("Una partida del equipo se ocupó durante la producción; requiere revisión.")
                if lookup_repuestos_stock_document(ent_origin, reader=reader):
                    raise ValueError("Ya existe la entrada de esta orden; requiere conciliación.")
                require_production_guard_owner(order_id)
                response = client.ingresar_lista_comprobantes_stock_json(ent_payload, numera_flex="N")
                require_production_guard_owner(order_id)
                evidence = lookup_repuestos_stock_document(ent_origin, reader=reader)
                require_production_guard_owner(order_id)
                if not verify_finished_document(evidence, ent_payload):
                    raise ValueError("Bejerman no confirmó la entrada; requiere revisión.")
                fresh = fetch_stock(client, DEPOSIT)
                require_production_guard_owner(order_id)
                after = finished_stock_snapshot(ent_payload, fresh)
                if not finished_stock_increased_exactly(ent_before, after):
                    raise ValueError("El ingreso real en ambas unidades no coincide con el comprobante.")
                with transaction.atomic(durable=True):
                    confirmed = _one("""UPDATE production_stock_documents SET state='confirmado',confirmed_at=NOW(),
                                    response_payload=%s::jsonb,evidence_payload=%s::jsonb,stock_after=%s::jsonb
                                    WHERE order_id=%s AND kind='ENT' AND state='enviando' RETURNING id""",
                                     [json_value({"respuesta":response,"valuacion":ent_draft["valuacion"],
                                                  "registrar_ficha_nexora":False}),
                                      json_value(evidence),json_value(after),order_id])
                    if not confirmed:
                        raise RuntimeError("La entrada cambió de estado; requiere revisión.")
                    publish_stock({DEPOSIT:fresh},skip_keys=set(),only_ids=set(component_ids))
                    _execute("""UPDATE production_orders SET status='confirmada',confirmed_at=NOW(),
                                updated_at=NOW(),bejerman_error=NULL WHERE id=%s AND status='confirmando'""",
                             [order_id])
                    _execute("SELECT movivac_guard_release(%s)", [order_id])
            except Exception as exc:
                # La barrera nunca se libera ante fallo. Si se perdió la sesión, permanece
                # la marca durable y no se intenta escribir con un dueño distinto.
                try:
                    require_production_guard_owner(order_id)
                    with transaction.atomic(durable=True):
                        _execute("""UPDATE production_stock_documents SET state='requiere_revision',
                                    last_error=%s,evidence_payload=%s::jsonb,stock_after=%s::jsonb
                                    WHERE order_id=%s AND kind=%s AND state='enviando'""",
                                 [str(exc)[:1000],json_value(evidence),json_value(after),order_id,current_kind])
                        _review(order_id,str(exc),{"etapa":current_kind,"respuesta":response,
                                                   "evidencia":evidence,"stock_posterior":after})
                except Exception:
                    pass
            return get_order(order_id)
    finally:
        if owns_client:
            client.close()
