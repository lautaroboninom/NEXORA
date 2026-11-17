"""Orden de entrega de cambio de equipos (tipo 'swap').

Es una venta en la que el cliente deja equipos en parte de pago. Los renglones de venta son
los de cualquier orden; acá vive lo propio del cambio:

- los equipos que recibimos: OS del cliente cuyo equipo sigue en el taller (STR), cada una
  con su destino (parque propio, venta o desguace);
- la reserva de esas OS mientras la orden está abierta;
- el control de que el cambio entre en un solo RT, con la leyenda de lo recibido;
- la aplicación de la toma cuando se confirma el RT, y el registro de los equipos que
  entregamos a nombre del cliente.

Qué le pasa a cada OS lo decide `toma_equipos`, que comparte la regla con la parte de pago
sin entrega que se registra desde la OS.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from django.db import IntegrityError, connection, transaction

from .delivery_orders import (
    DeliveryOrderError,
    _assert_order_editable,
    _iso,
    _one,
    _optional_int,
    _optional_text,
    _rows,
    create_event,
    get_delivery_order,
    normalize_company_key,
    normalize_delivery_type,
)
from .toma_equipos import (
    DESTINO_TOMA_EFECTOS,
    DESTINO_TOMA_LABELS,
    DESTINOS_TOMA,
    ESTADOS_OS_TOMABLES,
    TomaEquipoError,
    advertencias_de_toma,
    deposito_de_taller,
    estado_label,
    etiqueta_equipo,
    foto_de_la_os,
    motivos_no_tomable,
    normalizar_numero_mg,
    os_ref,
    puede_definir_destino,
    serie_en_deposito_de_taller,
    tabla_de_tomas_disponible,
    validar_os_para_toma,
)


logger = logging.getLogger(__name__)

SWAP_DELIVERY_TYPE = "swap"

RECEIVED_STATUS_SIN_DESTINO = "sin_destino"
RECEIVED_STATUS_PENDIENTE_RT = "pendiente_rt"
RECEIVED_STATUS_APLICADO = "aplicado"
RECEIVED_STATUS_ERROR = "error"
RECEIVED_STATUS_DESCARTADO = "descartado"

# Estados en los que la OS de un equipo ya terminó. Si el equipo que se vende tiene una OS
# en cualquier otro estado, primero hay que cerrarla: no se vende un equipo que sigue en el
# taller o esperando su entrega.
CLOSED_INGRESO_STATES = ("entregado", "baja", "vendido_entregado", "alquilado")

SWAP_ORDER_PERMISSIONS = (
    "action.delivery_order.create",
    "action.delivery_order.assign_articles",
    "action.ingreso.device_swap",
)
SWAP_NOTIFICATION_KEY = "sales_order_swap_destination_pending"
SWAP_NOTIFICATION_ROLES = ("jefe", "jefe_veedor", "jefe_suplente", "admin", "supervisor")


def is_swap_order(order: dict[str, Any] | None) -> bool:
    return normalize_delivery_type((order or {}).get("deliveryType") or (order or {}).get("delivery_type")) == SWAP_DELIVERY_TYPE


def require_swap_order_permission(actor_user_id: int | None) -> None:
    """Quién arma una orden de cambio.

    Alcanza con poder crear o editar órdenes de entrega, que es lo que la vista ya exige: el
    cambio lo arman ventas y el mostrador. Armarla sólo reserva las OS; lo que pasa el equipo
    a nuestro patrimonio es el destino, y ese sí pide el permiso patrimonial
    (`puede_definir_destino`).
    """
    if actor_user_id is None:
        return
    from .permissions import resolve_effective_permissions

    with connection.cursor() as cur:
        cur.execute("SELECT rol FROM users WHERE id = %s AND activo = TRUE", [actor_user_id])
        row = cur.fetchone()
    role = (row[0] if row else "") or ""
    permisos = resolve_effective_permissions(user_id=actor_user_id, role=str(role).strip().lower())
    if not any(permisos.get(code) for code in SWAP_ORDER_PERMISSIONS):
        raise DeliveryOrderError(
            "SWAP_ORDER_FORBIDDEN",
            "No tenés permiso para armar órdenes de cambio de equipos.",
            status_code=403,
        )


def _toma_error(exc: TomaEquipoError) -> DeliveryOrderError:
    return DeliveryOrderError(exc.code, exc.message, status_code=exc.status_code)


def _received_status(row: dict[str, Any]) -> str:
    if row.get("discarded_at"):
        return RECEIVED_STATUS_DESCARTADO
    if row.get("applied_at"):
        return RECEIVED_STATUS_APLICADO
    if row.get("apply_error"):
        return RECEIVED_STATUS_ERROR
    if not _optional_text(row.get("destino")):
        return RECEIVED_STATUS_SIN_DESTINO
    return RECEIVED_STATUS_PENDIENTE_RT


def serialize_received_device(row: dict[str, Any]) -> dict[str, Any]:
    destino = _optional_text(row.get("destino")) or ""
    return {
        "id": row.get("id"),
        "orderId": row.get("order_id"),
        "ingresoId": row.get("ingreso_id"),
        "deviceId": row.get("device_id"),
        "osLabel": os_ref(row.get("ingreso_id")),
        "equipmentLabel": row.get("equipment_label") or "",
        "equipmentSerial": row.get("equipment_serial") or "",
        "equipmentInternalNumber": row.get("equipment_internal_number") or "",
        "destino": destino,
        "destinoLabel": DESTINO_TOMA_LABELS.get(destino, ""),
        "destinoEfecto": DESTINO_TOMA_EFECTOS.get(destino, ""),
        "numeroInternoMg": row.get("numero_interno_mg") or "",
        "destinoDefinidoPor": row.get("destino_definido_por"),
        "destinoDefinidoPorNombre": row.get("destino_definido_por_nombre") or "",
        "destinoDefinidoAt": _iso(row.get("destino_definido_at")),
        "sortOrder": row.get("sort_order") or 0,
        "appliedAt": _iso(row.get("applied_at")),
        "appliedRemitoNumber": row.get("applied_remito_number") or "",
        "applyError": row.get("apply_error") or "",
        "applyAttempts": int(row.get("apply_attempts") or 0),
        "discardedAt": _iso(row.get("discarded_at")),
        "status": _received_status(row),
    }


def load_received_devices_by_order(order_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Equipos recibidos por orden, incluidos los descartados (quedan como historia)."""
    ids = [str(order_id) for order_id in order_ids if order_id]
    if not ids or not tabla_de_tomas_disponible():
        return {}
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT r.*,
                   COALESCE(u.nombre, '') AS destino_definido_por_nombre
              FROM delivery_order_received_devices r
              LEFT JOIN users u ON u.id = r.destino_definido_por
             WHERE r.order_id = ANY(%s)
             ORDER BY r.order_id, r.discarded_at NULLS FIRST, r.sort_order, r.created_at, r.id
            """,
            [ids],
        )
        rows = _rows(cur)
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(row["order_id"], []).append(serialize_received_device(row))
    return out


def active_received_devices(order: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        device
        for device in (order.get("receivedDevices") or [])
        if isinstance(device, dict) and device.get("status") != RECEIVED_STATUS_DESCARTADO
    ]


def swap_summary(received: list[dict[str, Any]]) -> dict[str, int]:
    activos = [device for device in received if device.get("status") != RECEIVED_STATUS_DESCARTADO]
    return {
        "total": len(activos),
        "destinationsPending": sum(
            1 for device in activos if not _optional_text(device.get("destino"))
        ),
        "applyPending": sum(
            1
            for device in activos
            if device.get("status") in {RECEIVED_STATUS_SIN_DESTINO, RECEIVED_STATUS_PENDIENTE_RT, RECEIVED_STATUS_ERROR}
        ),
        "applied": sum(1 for device in activos if device.get("status") == RECEIVED_STATUS_APLICADO),
        "errors": sum(1 for device in activos if device.get("status") == RECEIVED_STATUS_ERROR),
    }


def normalize_received_payload(raw: Any) -> list[dict[str, Any]]:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise DeliveryOrderError("INVALID_RECEIVED_DEVICES", "Los equipos recibidos deben enviarse como lista")
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise DeliveryOrderError("INVALID_RECEIVED_DEVICES", "Cada equipo recibido debe ser un objeto")
        ingreso_id = _optional_int(entry.get("ingresoId") or entry.get("ingreso_id"))
        if not ingreso_id:
            raise DeliveryOrderError("RECEIVED_DEVICE_INGRESO_REQUIRED", "Cada equipo recibido necesita su OS")
        if ingreso_id in seen:
            raise DeliveryOrderError(
                "RECEIVED_DEVICE_DUPLICATED", f"La {os_ref(ingreso_id)} está repetida entre los equipos recibidos"
            )
        seen.add(ingreso_id)
        destino = (_optional_text(entry.get("destino")) or "").lower() or None
        if destino and destino not in DESTINOS_TOMA:
            raise DeliveryOrderError(
                "INVALID_RECEIVED_DEVICE_DESTINATION",
                "El destino de un equipo recibido es parque propio, venta o desguace",
            )
        out.append(
            {
                "ingresoId": ingreso_id,
                "destino": destino,
                "numeroInternoMg": (
                    _optional_text(entry.get("numeroInternoMg") or entry.get("numero_interno_mg")) or ""
                ),
                "sortOrder": index,
            }
        )
    return out


def _serial_key(value: Any) -> str:
    from .bejerman_sdk import normalize_serial_for_lookup

    return normalize_serial_for_lookup(value)


def _item_serials(item: dict[str, Any]) -> list[str]:
    partidas = [
        partida.get("partida")
        for partida in (item.get("partidas") or [])
        if isinstance(partida, dict) and _optional_text(partida.get("partida"))
    ]
    if partidas:
        return [str(value).strip() for value in partidas]
    single = _optional_text(item.get("partida"))
    return [single] if single else []


def _equipment_prefix() -> str:
    from .views.ingresos_views import _swap_equipment_article_prefix

    return _swap_equipment_article_prefix().upper()


def _is_equipment_item(item: dict[str, Any], prefix: str) -> bool:
    code = (_optional_text(item.get("articleCode") or item.get("article_code")) or "").upper()
    return bool(code and prefix and code.startswith(prefix))


def _existing_received_by_ingreso(order_id: str) -> dict[int, dict[str, Any]]:
    if not order_id or not tabla_de_tomas_disponible():
        return {}
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT *
              FROM delivery_order_received_devices
             WHERE order_id = %s
               AND discarded_at IS NULL
             FOR UPDATE
            """,
            [order_id],
        )
        return {int(row["ingreso_id"]): row for row in _rows(cur)}


def prepare_received_devices(
    *,
    order_id: str,
    customer_id: Any,
    company_key: Any,
    items: list[dict[str, Any]],
    received_payload: Any,
    actor_user_id: int | None,
) -> list[dict[str, Any]]:
    """Valida los equipos recibidos de una orden de cambio y los deja listos para guardar.

    Bloquea cada OS (`FOR UPDATE`) hasta el final de la transacción: dos órdenes que quieren
    la misma OS se ordenan en ese bloqueo y la segunda ve la reserva de la primera.
    """
    if not customer_id:
        raise DeliveryOrderError(
            "SWAP_CUSTOMER_REQUIRED",
            "El cambio de equipos necesita un cliente registrado: los equipos que se reciben "
            "tienen que estar a su nombre.",
        )
    if not tabla_de_tomas_disponible():
        raise DeliveryOrderError(
            "SWAP_SCHEMA_MISSING",
            "Falta aplicar el esquema de órdenes de entrega (apply_delivery_orders_schema).",
            status_code=500,
        )
    if not any(_optional_text(item.get("articleCode")) for item in items or []):
        raise DeliveryOrderError("SWAP_OUTGOING_REQUIRED", "Cargá al menos un equipo que se entrega en venta.")
    entries = normalize_received_payload(received_payload)
    if not entries:
        raise DeliveryOrderError(
            "SWAP_RECEIVED_REQUIRED", "Elegí al menos un equipo que se recibe en parte de pago."
        )
    company = normalize_company_key(company_key)
    existing = _existing_received_by_ingreso(order_id)
    outgoing_keys = {_serial_key(serial) for item in items or [] for serial in _item_serials(item)}
    outgoing_keys.discard("")
    puede_destino: bool | None = None
    numeros_mg: set[str] = set()
    prepared: list[dict[str, Any]] = []
    for entry in entries:
        try:
            foto = validar_os_para_toma(
                entry["ingresoId"],
                customer_id=customer_id,
                company_key=company,
                order_id=order_id,
                for_update=True,
                permitir_presupuesto_sin_respuesta=True,
            )
        except TomaEquipoError as exc:
            raise _toma_error(exc) from exc
        serial = _optional_text(foto.get("numero_serie")) or ""
        if serial and _serial_key(serial) in outgoing_keys:
            raise DeliveryOrderError(
                "SWAP_SERIAL_IN_BOTH_SIDES",
                f"La serie {serial} figura como equipo recibido y como equipo entregado.",
            )
        previous = existing.get(int(foto["ingreso_id"])) or {}
        destino = entry["destino"]
        numero = entry["numeroInternoMg"] if destino == "mg" else ""
        previous_destino = _optional_text(previous.get("destino")) or None
        previous_numero = _optional_text(previous.get("numero_interno_mg")) or ""
        destino_changed = destino != previous_destino or (destino == "mg" and numero != previous_numero)
        if destino_changed and (destino or previous_destino):
            if puede_destino is None:
                puede_destino = puede_definir_destino(actor_user_id)
            if not puede_destino:
                raise DeliveryOrderError(
                    "SWAP_DESTINATION_FORBIDDEN",
                    "El destino de los equipos recibidos lo define jefatura o administración. "
                    "Guardá la orden sin destino y quedan avisados.",
                    status_code=403,
                )
        if numero:
            try:
                numero = normalizar_numero_mg(foto["device_id"], numero)
            except TomaEquipoError as exc:
                raise _toma_error(exc) from exc
            if numero in numeros_mg:
                raise DeliveryOrderError(
                    "MG_DUPLICATE", f"El número interno {numero} está repetido entre los equipos recibidos."
                )
            numeros_mg.add(numero)
        prepared.append(
            {
                "existingId": previous.get("id"),
                "ingresoId": int(foto["ingreso_id"]),
                "deviceId": int(foto["device_id"]),
                "equipmentLabel": etiqueta_equipo(foto),
                "equipmentSerial": serial,
                "equipmentInternalNumber": _optional_text(foto.get("numero_interno")),
                "destino": destino,
                "numeroInternoMg": numero or None,
                "destinoChanged": destino_changed,
                "sortOrder": entry["sortOrder"],
            }
        )
    return prepared


def assert_outgoing_devices_free(items: list[dict[str, Any]]) -> None:
    """El equipo que se vende no puede tener una OS abierta: primero se cierra esa OS.

    La excepción es un equipo que ya tomamos para venta: su OS se cierra como vendida
    cuando se confirma el RT (ver `register_delivered_devices`).
    """
    prefix = _equipment_prefix()
    serials: dict[str, str] = {}
    for item in items or []:
        if not _is_equipment_item(item, prefix):
            continue
        for serial in _item_serials(item):
            key = _serial_key(serial)
            if key:
                serials.setdefault(key, serial)
    if not serials:
        return
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT d.numero_serie,
                   i.id AS ingreso_id,
                   i.estado::text AS estado
              FROM devices d
              JOIN ingresos i ON i.device_id = d.id
             WHERE UPPER(REGEXP_REPLACE(COALESCE(d.numero_serie, ''), '[[:space:]_./-]+', '', 'g')) = ANY(%s)
               AND i.estado::text <> ALL(%s)
               AND LOWER(COALESCE(to_jsonb(i)->>'cambio_destino_viejo', '')) <> 'venta'
             ORDER BY i.id DESC
             LIMIT 1
            """,
            [list(serials), list(CLOSED_INGRESO_STATES)],
        )
        row = _one(cur)
    if row:
        raise DeliveryOrderError(
            "SWAP_OUTGOING_DEVICE_OPEN_OS",
            f"El equipo {row.get('numero_serie') or ''} que se entrega tiene la {os_ref(row.get('ingreso_id'))} "
            f"abierta (estado {estado_label(row.get('estado'))}): cerrala antes de venderlo.",
            status_code=409,
        )


def _remito_order_like(
    *,
    items: list[dict[str, Any]],
    general_legend: Any,
    received: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "deliveryType": SWAP_DELIVERY_TYPE,
        "items": items,
        "remitoGeneralLegend": general_legend,
        "receivedDevices": received,
    }


def assert_swap_fits_one_remito(order: dict[str, Any]) -> None:
    """El cambio sale en un solo RT: lo vendido y lo recibido tienen que verse juntos."""
    from .bejerman_delivery import swap_order_print_line_count, swap_order_print_line_limit

    count = swap_order_print_line_count(order)
    limit = swap_order_print_line_limit()
    if count > limit:
        raise DeliveryOrderError(
            "SWAP_RT_TOO_LONG",
            f"El cambio no entra en un solo RT: ocupa {count} renglones y el formulario tiene {limit}. "
            "Sacá equipos de esta orden y armá otra orden de cambio con el resto.",
            status_code=409,
        )


def validate_swap_order_payload(
    *,
    order_id: str,
    customer_id: Any,
    company_key: Any,
    items: list[dict[str, Any]],
    general_legend: Any,
    received_payload: Any,
    actor_user_id: int | None,
) -> list[dict[str, Any]]:
    """Todo lo que se valida al crear o editar una orden de cambio, en un solo lugar."""
    prepared = prepare_received_devices(
        order_id=order_id,
        customer_id=customer_id,
        company_key=company_key,
        items=items,
        received_payload=received_payload,
        actor_user_id=actor_user_id,
    )
    assert_outgoing_devices_free(items)
    assert_swap_fits_one_remito(
        _remito_order_like(items=items, general_legend=general_legend, received=prepared)
    )
    return prepared


def save_received_devices(order_id: str, prepared: list[dict[str, Any]], actor_user_id: int | None) -> None:
    """Deja en la tabla exactamente los equipos recibidos de `prepared`."""
    keep_ids = [row["existingId"] for row in prepared if row.get("existingId")]
    with connection.cursor() as cur:
        cur.execute(
            """
            DELETE FROM delivery_order_received_devices
             WHERE order_id = %s
               AND discarded_at IS NULL
               AND applied_at IS NULL
               AND NOT (id = ANY(%s))
            """,
            [order_id, keep_ids],
        )
        for row in prepared:
            changed = bool(row.get("destinoChanged"))
            if row.get("existingId"):
                cur.execute(
                    """
                    UPDATE delivery_order_received_devices
                       SET device_id = %s,
                           equipment_label = %s,
                           equipment_serial = %s,
                           equipment_internal_number = %s,
                           destino = %s,
                           numero_interno_mg = %s,
                           sort_order = %s,
                           destino_definido_por = CASE WHEN %s THEN %s ELSE destino_definido_por END,
                           destino_definido_at = CASE WHEN %s THEN CURRENT_TIMESTAMP ELSE destino_definido_at END,
                           apply_error = NULL
                     WHERE id = %s
                    """,
                    [
                        row["deviceId"],
                        row["equipmentLabel"],
                        row["equipmentSerial"],
                        row["equipmentInternalNumber"],
                        row["destino"],
                        row["numeroInternoMg"],
                        row["sortOrder"],
                        changed,
                        actor_user_id if row["destino"] else None,
                        changed,
                        row["existingId"],
                    ],
                )
                continue
            try:
                with transaction.atomic():
                    cur.execute(
                        """
                        INSERT INTO delivery_order_received_devices (
                          id, order_id, ingreso_id, device_id, equipment_label, equipment_serial,
                          equipment_internal_number, destino, numero_interno_mg,
                          destino_definido_por, destino_definido_at, sort_order
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                CASE WHEN %s IS NOT NULL THEN CURRENT_TIMESTAMP ELSE NULL END, %s)
                        """,
                        [
                            f"dor-{uuid4()}",
                            order_id,
                            row["ingresoId"],
                            row["deviceId"],
                            row["equipmentLabel"],
                            row["equipmentSerial"],
                            row["equipmentInternalNumber"],
                            row["destino"],
                            row["numeroInternoMg"],
                            actor_user_id if row["destino"] else None,
                            row["destino"],
                            row["sortOrder"],
                        ],
                    )
            except IntegrityError as exc:
                raise DeliveryOrderError(
                    "SWAP_INGRESO_RESERVED",
                    f"La {os_ref(row['ingresoId'])} ya está en otra orden de cambio.",
                    status_code=409,
                ) from exc


def delete_received_devices(order_id: str) -> int:
    """Quita los equipos recibidos de una orden que deja de ser un cambio (todavía sin RT)."""
    if not tabla_de_tomas_disponible():
        return 0
    with connection.cursor() as cur:
        cur.execute(
            """
            DELETE FROM delivery_order_received_devices
             WHERE order_id = %s
               AND applied_at IS NULL
            """,
            [order_id],
        )
        return cur.rowcount


def discard_received_devices(order_id: str) -> int:
    """Libera las OS reservadas por una orden que se cancela. Las filas quedan como historia."""
    if not tabla_de_tomas_disponible():
        return 0
    with connection.cursor() as cur:
        cur.execute(
            """
            UPDATE delivery_order_received_devices
               SET discarded_at = CURRENT_TIMESTAMP
             WHERE order_id = %s
               AND discarded_at IS NULL
               AND applied_at IS NULL
            """,
            [order_id],
        )
        return cur.rowcount


@transaction.atomic
def set_received_device_destination(
    order_id: str,
    received_id: str,
    payload: dict[str, Any],
    actor_user_id: int | None,
) -> dict[str, Any]:
    order = get_delivery_order(order_id, include_events=False, for_update=True)
    if not is_swap_order(order):
        raise DeliveryOrderError("NOT_A_SWAP_ORDER", "La orden no es un cambio de equipos.", status_code=409)
    # Una vez emitido el RT, jefatura todavía debe poder definir el destino de
    # los equipos que Recepción dejó pendientes.
    remito_emitido = _optional_text(order.get("remitoNumber"))
    if not remito_emitido:
        _assert_order_editable(order)
    if not puede_definir_destino(actor_user_id):
        raise DeliveryOrderError(
            "SWAP_DESTINATION_FORBIDDEN",
            "El destino de los equipos recibidos lo define jefatura o administración.",
            status_code=403,
        )
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT *
              FROM delivery_order_received_devices
             WHERE id = %s
               AND order_id = %s
               AND discarded_at IS NULL
             FOR UPDATE
            """,
            [received_id, order_id],
        )
        row = _one(cur)
    if not row:
        raise DeliveryOrderError("RECEIVED_DEVICE_NOT_FOUND", "Equipo recibido no encontrado.", status_code=404)
    if row.get("applied_at"):
        raise DeliveryOrderError(
            "RECEIVED_DEVICE_APPLIED", "La toma de este equipo ya se aplicó con el RT.", status_code=409
        )
    destino = (_optional_text((payload or {}).get("destino")) or "").lower() or None
    if destino and destino not in DESTINOS_TOMA:
        raise DeliveryOrderError(
            "INVALID_RECEIVED_DEVICE_DESTINATION",
            "El destino de un equipo recibido es parque propio, venta o desguace",
        )
    numero = ""
    if destino == "mg":
        crudo = (payload or {}).get("numeroInternoMg") or (payload or {}).get("numero_interno_mg")
        try:
            numero = normalizar_numero_mg(row["device_id"], crudo)
        except TomaEquipoError as exc:
            raise _toma_error(exc) from exc
    with connection.cursor() as cur:
        cur.execute(
            """
            UPDATE delivery_order_received_devices
               SET destino = %s,
                   numero_interno_mg = %s,
                   destino_definido_por = %s,
                   destino_definido_at = CASE WHEN %s IS NULL THEN NULL ELSE CURRENT_TIMESTAMP END,
                   apply_error = NULL
             WHERE id = %s
            """,
            [destino, numero or None, actor_user_id if destino else None, destino, received_id],
        )
    create_event(
        order_id,
        actor_user_id,
        "swap_received_device_destination_set",
        metadata={
            "receivedId": received_id,
            "ingresoId": row.get("ingreso_id"),
            "previousDestino": row.get("destino"),
            "destino": destino,
            "numeroInternoMg": numero,
        },
    )
    updated = get_delivery_order(order_id, include_events=False)
    remito_pendiente = remito_emitido or _optional_text(row.get("applied_remito_number"))
    if remito_pendiente:
        _apply_swap_order(
            updated,
            actor_user_id,
            remito_pendiente,
            received_ids={str(received_id)},
            register_delivered=False,
        )
    notify_swap_destinations_pending(order_id, actor_user_id)
    return get_delivery_order(order_id)


def swap_candidates(
    *,
    customer_id: Any,
    company_key: Any,
    order_id: str | None = None,
    actor_user_id: int | None = None,
) -> dict[str, Any]:
    """OS del cliente que pueden entrar en un cambio, con el motivo cuando no se puede."""
    customer = _optional_int(customer_id)
    company = normalize_company_key(company_key)
    response: dict[str, Any] = {
        "items": [],
        "deposit": deposito_de_taller(),
        "canSetDestination": puede_definir_destino(actor_user_id),
    }
    if not customer:
        return response
    ids: list[int] = []
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT i.id
              FROM ingresos i
              JOIN devices d ON d.id = i.device_id
             WHERE d.customer_id = %s
               AND i.estado::text = ANY(%s)
             ORDER BY i.id DESC
             LIMIT 100
            """,
            [customer, list(ESTADOS_OS_TOMABLES)],
        )
        ids = [int(row[0]) for row in cur.fetchall()]
    if order_id and tabla_de_tomas_disponible():
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT ingreso_id
                  FROM delivery_order_received_devices
                 WHERE order_id = %s AND discarded_at IS NULL
                """,
                [order_id],
            )
            for row in cur.fetchall():
                if int(row[0]) not in ids:
                    ids.append(int(row[0]))
    for ingreso_id in ids:
        foto = foto_de_la_os(ingreso_id)
        if not foto:
            continue
        motivos = motivos_no_tomable(
            foto,
            customer_id=customer,
            company_key=company,
            order_id=order_id,
            permitir_presupuesto_sin_respuesta=True,
        )
        advertencias = advertencias_de_toma(foto)
        en_str = None
        if not motivos:
            en_str = serie_en_deposito_de_taller(company, foto.get("numero_serie"), actor_user_id=actor_user_id)
            if en_str is False:
                advertencias.append(
                    f"La serie no figura en {deposito_de_taller()} en Bejerman: revisá el remito de "
                    "ingreso antes de emitir el RT."
                )
            elif en_str is None:
                advertencias.append(
                    f"No se pudo consultar {deposito_de_taller()} en Bejerman: se vuelve a verificar al emitir el RT."
                )
        response["items"].append(
            {
                "ingresoId": int(foto["ingreso_id"]),
                "osLabel": os_ref(foto["ingreso_id"]),
                "estado": foto.get("estado") or "",
                "estadoLabel": estado_label(foto.get("estado")),
                "presupuestoEstado": foto.get("presupuesto_estado") or "",
                "equipmentLabel": etiqueta_equipo(foto),
                "equipmentSerial": foto.get("numero_serie") or "",
                "equipmentInternalNumber": foto.get("numero_interno") or "",
                "available": not motivos,
                "reasons": motivos,
                "warnings": advertencias,
                "inStr": en_str,
            }
        )
    return response


def assert_swap_ready_for_remito(
    order: dict[str, Any],
    *,
    actor_user_id: int | None = None,
    client: Any = None,
    check_stock: bool = True,
) -> None:
    """Lo que tiene que cumplir una orden de cambio antes de emitir (o registrar) su RT.

    Si el destino sigue pendiente, el RT puede salir igualmente: la OS queda reservada y
    la toma se aplica cuando jefatura define el destino. El resto de las validaciones evita
    emitir un RT que después no se pueda completar.
    """
    from .views.ingresos_views import _mg_owner_customer_id

    received = active_received_devices(order)
    if not received:
        raise DeliveryOrderError(
            "SWAP_RECEIVED_REQUIRED", "El cambio no tiene equipos recibidos en parte de pago.", status_code=409
        )
    if any(device.get("destino") == "mg" for device in received) and not _mg_owner_customer_id():
        raise DeliveryOrderError(
            "MG_OWNER_CUSTOMER_MISSING", "No existe el cliente base 'MG BIO'.", status_code=409
        )
    for device in received:
        if device.get("status") == RECEIVED_STATUS_APLICADO:
            continue
        try:
            foto = validar_os_para_toma(
                device.get("ingresoId"),
                customer_id=order.get("customerId"),
                company_key=order.get("companyKey") or "SEPID",
                order_id=order.get("id"),
                permitir_presupuesto_sin_respuesta=True,
            )
            if device.get("destino") == "mg" and device.get("numeroInternoMg"):
                normalizar_numero_mg(foto["device_id"], device.get("numeroInternoMg"))
        except TomaEquipoError as exc:
            raise _toma_error(exc) from exc
        if check_stock:
            en_str = serie_en_deposito_de_taller(
                order.get("companyKey") or "SEPID",
                foto.get("numero_serie"),
                client=client,
                actor_user_id=actor_user_id,
                force_refresh=True,
            )
            if en_str is False:
                raise DeliveryOrderError(
                    "SWAP_RECEIVED_NOT_IN_STR",
                    f"La serie {foto.get('numero_serie') or ''} ({os_ref(foto['ingreso_id'])}) no figura en "
                    f"{deposito_de_taller()} en Bejerman. Revisá su remito de ingreso antes de emitir el RT.",
                    status_code=409,
                )
    assert_swap_fits_one_remito(order)


def _pending_received_rows(order_id: str) -> list[dict[str, Any]]:
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT *
              FROM delivery_order_received_devices
             WHERE order_id = %s
               AND discarded_at IS NULL
               AND applied_at IS NULL
             ORDER BY sort_order, created_at, id
             FOR UPDATE
            """,
            [order_id],
        )
        return _rows(cur)


def count_pending_swap_application(order_id: str) -> int:
    if not tabla_de_tomas_disponible():
        return 0
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
              FROM delivery_order_received_devices
             WHERE order_id = %s
               AND discarded_at IS NULL
               AND applied_at IS NULL
            """,
            [order_id],
        )
        return int(cur.fetchone()[0] or 0)


def _apply_swap_order(
    order: dict[str, Any],
    actor_user_id: int | None,
    remito_number: str,
    *,
    received_ids: set[str] | None = None,
    register_delivered: bool = True,
) -> dict[str, Any]:
    from .toma_equipos import aplicar_toma

    applied: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    awaiting_destination: list[dict[str, Any]] = []
    for row in _pending_received_rows(order["id"]):
        if received_ids is not None and str(row.get("id")) not in received_ids:
            continue
        try:
            with transaction.atomic():
                if not _optional_text(row.get("destino")):
                    # El RT confirma el canje aunque el destino interno siga pendiente.
                    # Se anula cualquier presupuesto emitido y se deja marcada la recepción;
                    # la toma patrimonial y la resolución de la OS esperan a jefatura.
                    from .toma_equipos import foto_de_la_os
                    from .views.quotes_views import anular_quote_por_canje

                    foto = foto_de_la_os(row["ingreso_id"])
                    if _optional_text((foto or {}).get("presupuesto_estado")).lower() in {"emitido", "presupuestado"}:
                        numero_orden = order.get("orderNumber") or order.get("id")
                        anular_quote_por_canje(
                            row["ingreso_id"],
                            actor_user_id=actor_user_id,
                            motivo=f"Anulación automática por cambio de equipo en orden {numero_orden}.",
                        )
                    with connection.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE delivery_order_received_devices
                               SET applied_remito_number = %s, apply_error = NULL
                             WHERE id = %s
                            """,
                            [remito_number or None, row["id"]],
                        )
                    result = None
                else:
                    result = aplicar_toma(
                        row["ingreso_id"],
                        row.get("destino"),
                        actor_user_id=actor_user_id,
                        numero_interno_mg=row.get("numero_interno_mg") or "",
                        orden={"id": order["id"], "order_number": order.get("orderNumber")},
                        remito=remito_number,
                        customer_id=order.get("customerId"),
                        company_key=order.get("companyKey") or "SEPID",
                    )
                    with connection.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE delivery_order_received_devices
                               SET applied_at = CURRENT_TIMESTAMP,
                                   applied_remito_number = %s,
                                   apply_error = NULL,
                                   apply_attempts = apply_attempts + 1
                             WHERE id = %s
                            """,
                            [remito_number or None, row["id"]],
                        )
            if result is None:
                awaiting_destination.append({"receivedId": row["id"], "ingresoId": row.get("ingreso_id")})
                continue
            applied.append({"receivedId": row["id"], **result})
        except Exception as exc:
            message = exc.message if isinstance(exc, TomaEquipoError) else f"No se pudo aplicar la toma: {exc}"
            logger.exception(
                "No se pudo aplicar la toma de un equipo recibido",
                extra={"order_id": order["id"], "ingreso_id": row.get("ingreso_id")},
            )
            with connection.cursor() as cur:
                cur.execute(
                    """
                    UPDATE delivery_order_received_devices
                       SET apply_error = %s,
                           apply_attempts = apply_attempts + 1
                     WHERE id = %s
                    """,
                    [str(message)[:500], row["id"]],
                )
            failed.append({"receivedId": row["id"], "ingresoId": row.get("ingreso_id"), "error": str(message)[:500]})
    if applied:
        create_event(
            order["id"],
            actor_user_id,
            "swap_received_devices_applied",
            metadata={
                "remitoNumber": remito_number,
                "devices": [
                    {
                        "ingresoId": item.get("ingresoId"),
                        "destino": item.get("destino"),
                        "estado": item.get("estado"),
                        "paseEstanteria": bool(item.get("paseEstanteria")),
                    }
                    for item in applied
                ],
            },
        )
    if failed:
        create_event(
            order["id"],
            actor_user_id,
            "swap_received_devices_apply_failed",
            metadata={"remitoNumber": remito_number, "devices": failed},
        )
    if awaiting_destination:
        create_event(
            order["id"],
            actor_user_id,
            "swap_received_devices_awaiting_destination",
            metadata={"remitoNumber": remito_number, "devices": awaiting_destination},
        )
    delivered: list[dict[str, Any]] = []
    if register_delivered:
        try:
            with transaction.atomic():
                delivered = register_delivered_devices(order, actor_user_id, remito_number)
        except Exception:
            logger.exception("No se pudieron registrar los equipos entregados", extra={"order_id": order["id"]})
            create_event(
                order["id"],
                actor_user_id,
                "swap_delivered_devices_failed",
                metadata={"remitoNumber": remito_number},
            )
    return {
        "applied": applied,
        "failed": failed,
        "awaitingDestination": awaiting_destination,
        "delivered": delivered,
    }


def apply_swap_after_remito(
    order_ids: list[str],
    group_id: str | None,
    actor_user_id: int | None,
    remito_number: str | None,
) -> list[dict[str, Any]]:
    """Aplica las tomas con destino definido después de confirmar el RT.

    Se llama desde los tres lugares donde se confirma un remito (emisión en línea con su
    conciliación, carga manual y carga dentro de `mark_prepared`). Lo ya aplicado no se
    vuelve a tocar; los equipos sin destino quedan en STR reservados y esperan a jefatura.
    """
    if not tabla_de_tomas_disponible():
        return []
    results = []
    for order_id in order_ids or []:
        order = get_delivery_order(order_id, include_events=False)
        if not is_swap_order(order):
            continue
        number = _optional_text(remito_number) or _optional_text(order.get("remitoNumber")) or ""
        results.append({"orderId": order_id, **_apply_swap_order(order, actor_user_id, number)})
        notify_swap_destinations_pending(order_id, actor_user_id)
    return results


@transaction.atomic
def retry_swap_application(order_id: str, actor_user_id: int | None) -> dict[str, Any]:
    order = get_delivery_order(order_id, include_events=False, for_update=True)
    if not is_swap_order(order):
        raise DeliveryOrderError("NOT_A_SWAP_ORDER", "La orden no es un cambio de equipos.", status_code=409)
    remito_number = _optional_text(order.get("remitoNumber"))
    if not remito_number or order.get("remitoSetStatus") != "complete":
        raise DeliveryOrderError(
            "SWAP_REMITO_REQUIRED",
            "La toma se aplica cuando el RT está confirmado, y esta orden todavía no lo tiene.",
            status_code=409,
        )
    _apply_swap_order(order, actor_user_id, remito_number)
    return get_delivery_order(order_id)


def _find_device_by_serial(serial: str, tipo_equipo: str = "") -> dict[str, Any] | None:
    key = _serial_key(serial)
    if not key:
        return None
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT d.id,
                   d.customer_id,
                   COALESCE(d.numero_interno, '') AS numero_interno,
                   LOWER(COALESCE(to_jsonb(d)->>'mg_estado', 'activo')) AS mg_estado,
                   LOWER(COALESCE(TRIM(d.tipo_equipo), '')) AS tipo_equipo
              FROM devices d
             WHERE UPPER(REGEXP_REPLACE(COALESCE(d.numero_serie, ''), '[[:space:]_./-]+', '', 'g')) = %s
             ORDER BY CASE WHEN LOWER(COALESCE(TRIM(d.tipo_equipo), '')) = LOWER(%s) THEN 0 ELSE 1 END,
                      d.id
             LIMIT 1
            """,
            [key, tipo_equipo or ""],
        )
        return _one(cur)


def _register_mg_sale(
    device: dict[str, Any],
    *,
    order: dict[str, Any],
    actor_user_id: int | None,
    remito_number: str,
) -> None:
    """La venta de un equipo propio queda igual que en la venta MG desde Equipos."""
    from .views.ingresos_views import _has_table_column

    sets = [
        "mg_estado = 'inactivo_venta'",
        "mg_inactivo_desde = CURRENT_TIMESTAMP",
        "mg_venta_fecha = CURRENT_TIMESTAMP",
        "mg_venta_remito_numero = NULLIF(%s, '')",
        "mg_venta_usuario_id = %s",
        "mg_venta_customer_id = %s",
        "mg_venta_observaciones = %s",
    ]
    params: list[Any] = [
        remito_number,
        actor_user_id,
        order.get("customerId"),
        f"Vendido en el cambio de equipos {order.get('orderNumber') or ''}".strip(),
    ]
    if _has_table_column("devices", "alquilado"):
        sets.append("alquilado = FALSE")
    if _has_table_column("devices", "alquiler_a"):
        sets.append("alquiler_a = NULL")
    params.append(device["id"])
    with connection.cursor() as cur:
        cur.execute(f"UPDATE devices SET {', '.join(sets)} WHERE id = %s", params)
        cur.execute(
            """
            INSERT INTO device_mg_events(
              device_id, accion, numero_interno_snapshot, fecha_evento, remito_numero,
              observaciones, usuario_id, venta_customer_id, source
            )
            VALUES (%s, 'venta', NULLIF(%s, ''), CURRENT_TIMESTAMP, NULLIF(%s, ''), %s, %s, %s, 'orden_entrega')
            """,
            [
                device["id"],
                device.get("numero_interno") or "",
                remito_number,
                f"Vendido en el cambio de equipos {order.get('orderNumber') or ''}".strip(),
                actor_user_id,
                order.get("customerId"),
            ],
        )
        # Un equipo que ya habíamos tomado para venta conservaba su OS abierta en el
        # circuito anterior: con el RT queda cerrada como vendida.
        cur.execute(
            """
            UPDATE ingresos
               SET estado = 'vendido_entregado',
                   remito_salida = COALESCE(NULLIF(remito_salida, ''), %s),
                   fecha_entrega = COALESCE(fecha_entrega, CURRENT_TIMESTAMP)
             WHERE device_id = %s
               AND estado::text <> ALL(%s)
               AND LOWER(COALESCE(to_jsonb(ingresos)->>'cambio_destino_viejo', '')) = 'venta'
            RETURNING id
            """,
            [remito_number, device["id"], list(CLOSED_INGRESO_STATES)],
        )
        closed = [int(row[0]) for row in cur.fetchall()]
        for ingreso_id in closed:
            cur.execute(
                """
                INSERT INTO ingreso_events (ticket_id, a_estado, usuario_id, comentario)
                VALUES (%s, 'vendido_entregado', %s, %s)
                """,
                [
                    ingreso_id,
                    actor_user_id,
                    f"Vendido en el cambio de equipos {order.get('orderNumber') or ''} (RT {remito_number}).",
                ],
            )


def register_delivered_devices(
    order: dict[str, Any],
    actor_user_id: int | None,
    remito_number: str,
) -> list[dict[str, Any]]:
    """Los equipos que entregamos en el cambio quedan registrados a nombre del cliente.

    Si el equipo no tenía ficha, se crea. Si era nuestro (MG BIO), se registra la venta MG.
    Si figura a nombre de otro cliente no se toca: queda un aviso en la orden.
    """
    from .views.ingresos_views import _mg_owner_customer_id, _swap_article_model_map

    customer_id = _optional_int(order.get("customerId"))
    if not customer_id:
        return []
    prefix = _equipment_prefix()
    mg_owner_id = _mg_owner_customer_id()
    results: list[dict[str, Any]] = []
    for item in order.get("items") or []:
        if not isinstance(item, dict) or not _is_equipment_item(item, prefix):
            continue
        article_code = (_optional_text(item.get("articleCode")) or "").upper()
        mapping = (_swap_article_model_map([article_code]) or {}).get(article_code) or {}
        partidas = [partida for partida in (item.get("partidas") or []) if isinstance(partida, dict)]
        if not partidas and _optional_text(item.get("partida")):
            partidas = [{"id": None, "partida": item.get("partida")}]
        for partida in partidas:
            serial = _optional_text(partida.get("partida"))
            if not serial:
                continue
            device = _find_device_by_serial(serial, mapping.get("tipo_equipo") or "")
            if not device:
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO devices (customer_id, marca_id, model_id, numero_serie, tipo_equipo)
                        VALUES (%s, %s, %s, %s, NULLIF(%s, ''))
                        RETURNING id
                        """,
                        [
                            customer_id,
                            mapping.get("marca_id"),
                            mapping.get("model_id"),
                            serial,
                            mapping.get("tipo_equipo") or "",
                        ],
                    )
                    device = {"id": cur.fetchone()[0], "customer_id": customer_id}
                result = "creado"
            elif _optional_int(device.get("customer_id")) == customer_id:
                result = "ya_del_cliente"
            elif mg_owner_id and _optional_int(device.get("customer_id")) == int(mg_owner_id):
                if device.get("mg_estado") == "inactivo_venta":
                    result = "otro_cliente"
                else:
                    _register_mg_sale(device, order=order, actor_user_id=actor_user_id, remito_number=remito_number)
                    result = "venta_mg"
            else:
                result = "otro_cliente"
            if partida.get("id"):
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE delivery_order_item_partidas
                           SET device_id = %s
                         WHERE id = %s
                           AND device_id IS NULL
                        """,
                        [device["id"], partida["id"]],
                    )
            results.append({"serial": serial, "deviceId": device["id"], "result": result})
    if results:
        create_event(
            order["id"],
            actor_user_id,
            "swap_delivered_devices_registered",
            metadata={"remitoNumber": remito_number, "devices": results},
        )
        foreign = [entry["serial"] for entry in results if entry["result"] == "otro_cliente"]
        if foreign:
            create_event(
                order["id"],
                actor_user_id,
                "swap_delivered_device_owner_mismatch",
                note=(
                    "Equipos entregados que en NEXORA figuran a nombre de otro cliente: "
                    + ", ".join(foreign)
                    + ". Revisá su ficha en Equipos."
                ),
                metadata={"serials": foreign},
            )
    return results


def swap_email_lines(order: dict[str, Any]) -> list[str]:
    received = active_received_devices(order)
    if not received:
        return []
    lines = ["", "Parte de pago (equipos que se reciben):"]
    for device in received:
        label = device.get("equipmentLabel") or "Equipo"
        serial = device.get("equipmentSerial")
        destino = device.get("destinoLabel") or "sin destino"
        lines.append(
            f"- {label}{f' NS {serial}' if serial else ''} ({device.get('osLabel')}): destino {destino}"
        )
    return lines


def notify_swap_destinations_pending(order_id: str, actor_user_id: int | None = None) -> int:
    """Avisa a quienes pueden definir el destino que hay equipos recibidos esperándolo."""
    from .notifications import active_users_for_notification, emit_notification, resolve_notifications

    try:
        order = get_delivery_order(order_id, include_events=False)
        if not is_swap_order(order):
            return 0
        pendientes = [device for device in active_received_devices(order) if not _optional_text(device.get("destino"))]
        if not pendientes:
            resolve_notifications(SWAP_NOTIFICATION_KEY, entity_type="delivery_order", entity_id=order_id)
            return 0
        users = active_users_for_notification(SWAP_NOTIFICATION_KEY, roles=list(SWAP_NOTIFICATION_ROLES), channel="any")
        user_ids = [int(row["id"]) for row in users if puede_definir_destino(int(row["id"]))]
        if not user_ids:
            return 0
        return emit_notification(
            SWAP_NOTIFICATION_KEY,
            user_ids=user_ids,
            title=f"Falta el destino de equipos en {order.get('orderNumber') or order_id}",
            body=(
                f"{order.get('customerName') or '-'}: {len(pendientes)} equipo(s) recibido(s) en parte de pago "
                "sin destino. El RT puede emitirse; la toma y resolución de la OS quedan pendientes "
                "hasta que jefatura o administración definan qué hacer con el equipo."
            ),
            href=f"/administracion/ordenes-entrega?orderId={order_id}",
            entity_type="delivery_order",
            entity_id=order_id,
            dedupe_key=f"{SWAP_NOTIFICATION_KEY}:sales_order:{order_id}",
            payload={"orderId": order_id, "orderNumber": order.get("orderNumber"), "pending": len(pendientes)},
            push=True,
            refresh=True,
        )
    except Exception:
        logger.exception("No se pudo avisar los destinos pendientes del cambio", extra={"order_id": order_id})
        return 0
