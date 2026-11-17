"""Conciliación explícita de órdenes MoviVac sin reenvío a Bejerman."""
import json
from contextlib import contextmanager

from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .production_orders import (
    DEPOSIT, _client, _execute, _one, _order_requirements, _real_stock_decreased,
    _real_stock_for_payload, _rows, _verify_production_evidence, get_order,
)
from .production_finished_product import (
    finished_stock_increased_exactly, finished_stock_snapshot, verify_finished_document,
)
from .production_reservation_lock import (
    ProductionReservationBusy, production_guard_owner, production_reservation_lock,
    require_production_guard_owner,
)
from .repuestos_bejerman_sync import fetch_stock, publish_stock
from .repuestos_compras import lookup_repuestos_stock_document
from .repuestos_stock import json_value, stock_lock


@contextmanager
def _try_stock_lock():
    with stock_lock(blocking=False) as acquired:
        if not acquired:
            raise ProductionReservationBusy("El stock está ocupado. Volvé a intentarlo.")
        yield


def _normalize_document(row):
    """Los cursores Django pueden devolver JSONB como texto en vez de objetos."""
    result = dict(row)
    for field, expected in (("request_payload", list), ("stock_before", list), ("response_payload", dict)):
        value = result.get(field)
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (ValueError, TypeError) as exc:
                raise ValidationError(f"El campo {field} del documento no es JSON válido.") from exc
        if value is None and field == "response_payload":
            value = {}
        if not isinstance(value, expected):
            raise ValidationError(f"El campo {field} del documento tiene formato inválido.")
        result[field] = value
    return result


def reconcile_production_order(order_id, actor_user_id, *, apply=False, client=None, reader=None):
    """Consulta comprobantes y saldos; solo libera si ambos coinciden exactamente.

    Nunca emite movimientos. La SAL o la ENT ausente requieren revisión humana;
    no se considera autorización para volver a enviar ninguno de los documentos.
    """
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id <= 0:
        raise ValidationError("La orden de producción no es válida.")
    if isinstance(actor_user_id, bool) or not isinstance(actor_user_id, int) or actor_user_id <= 0:
        raise ValidationError("La conciliación requiere identificar al usuario responsable.")
    if connection.in_atomic_block or not connection.get_autocommit():
        raise ValidationError("La conciliación requiere una transacción independiente.")
    owns_client = client is None
    client = client or _client(actor_user_id)
    if reader is None:
        from .repuestos_bejerman_reader import read_bejerman_rows
        reader = read_bejerman_rows
    try:
        with production_reservation_lock(), _try_stock_lock(), production_guard_owner(order_id):
            actor = _one("SELECT id FROM users WHERE id=%s AND activo=TRUE", [actor_user_id])
            if not actor:
                raise ValidationError("El usuario responsable no existe o está inactivo.")
            order = _one("SELECT * FROM production_orders WHERE id=%s", [order_id])
            if not order or order["status"] not in ("confirmando", "requiere_revision"):
                raise ValidationError("La orden no está pendiente de conciliación.")
            documents = [_normalize_document(row) for row in _rows(
                "SELECT * FROM production_stock_documents WHERE order_id=%s", [order_id])]
            docs = {doc["kind"]: doc for doc in documents}
            if len(documents) != 2 or set(docs) != {"SAL", "ENT"}:
                raise ValidationError("Faltan los documentos congelados de salida o entrada.")
            if any(doc["state"] not in ("enviando", "confirmado", "requiere_revision") or doc.get("sent_at") is None
                   for doc in docs.values()):
                raise ValidationError("Un documento aún no registra intento de envío; requiere revisión manual.")
            for kind, doc in docs.items():
                payload = doc.get("request_payload")
                before = doc.get("stock_before")
                if not isinstance(payload, list) or not payload or not isinstance(before, list) or not before:
                    raise ValidationError(f"Faltan payload o saldo previo del documento {kind}.")
                if any(row.get("Comprobante_IdOrigen") != doc["origin"] for row in payload):
                    raise ValidationError(f"El origen congelado del documento {kind} es inconsistente.")

            evidence = {}
            for kind in ("SAL", "ENT"):
                doc = docs[kind]
                evidence[kind] = lookup_repuestos_stock_document(doc["origin"], reader=reader)
                require_production_guard_owner(order_id)
                verify = _verify_production_evidence if kind == "SAL" else verify_finished_document
                if not verify(evidence[kind], doc["request_payload"]):
                    raise ValidationError(f"Bejerman aún no acredita el documento {kind}; la barrera permanece activa.")

            fresh = fetch_stock(client, DEPOSIT)
            require_production_guard_owner(order_id)
            after = {
                "SAL": _real_stock_for_payload(docs["SAL"]["request_payload"], fresh),
                "ENT": finished_stock_snapshot(docs["ENT"]["request_payload"], fresh),
            }
            if not _real_stock_decreased(docs["SAL"]["stock_before"], after["SAL"]):
                raise ValidationError("La baja real de componentes no coincide; la barrera permanece activa.")
            if not finished_stock_increased_exactly(docs["ENT"]["stock_before"], after["ENT"]):
                raise ValidationError("El ingreso real de equipos no coincide; la barrera permanece activa.")
            requirements = _order_requirements(order_id)
            component_ids = {int(item["repuesto_id"]) for item in requirements if item["controla_stock"] is True}
            if not component_ids:
                raise ValidationError("La orden no tiene componentes controlados para conciliar.")

            if not apply:
                return {"orden_id": order_id, "estado": order["status"],
                        "lecturas_coinciden": True, "aplicado": False,
                        "documentos": {kind: docs[kind]["origin"] for kind in ("SAL", "ENT")}}

            with transaction.atomic(durable=True):
                locked_order = _one("SELECT status FROM production_orders WHERE id=%s FOR UPDATE", [order_id])
                current_rows = [_normalize_document(row) for row in _rows(
                    "SELECT * FROM production_stock_documents WHERE order_id=%s FOR UPDATE", [order_id])]
                current = {doc["kind"]: doc for doc in current_rows}
                if not locked_order or locked_order["status"] not in ("confirmando", "requiere_revision") or set(current) != {"SAL", "ENT"}:
                    raise ValidationError("La orden cambió mientras se conciliaba.")
                frozen_fields = ("origin", "document_number", "request_payload", "stock_before", "state", "response_payload")
                if any(any(current[kind].get(field) != docs[kind].get(field) for field in frozen_fields)
                       for kind in ("SAL", "ENT")):
                    raise ValidationError("Los documentos cambiaron mientras se conciliaban.")
                require_production_guard_owner(order_id)
                for kind in ("SAL", "ENT"):
                    response = dict(current[kind].get("response_payload") or {})
                    response["conciliacion"] = {"actor_user_id": actor_user_id,
                                                "fecha": timezone.now().isoformat(),
                                                "metodo": "consulta_sin_reenvio"}
                    _execute("""UPDATE production_stock_documents SET state='confirmado',confirmed_at=NOW(),
                                response_payload=%s::jsonb,evidence_payload=%s::jsonb,stock_after=%s::jsonb,
                                last_error=NULL WHERE order_id=%s AND kind=%s""",
                             [json_value(response), json_value(evidence[kind]), json_value(after[kind]), order_id, kind])
                publish_stock({DEPOSIT: fresh}, skip_keys=set(), only_ids=component_ids)
                _execute("""UPDATE production_orders SET status='confirmada', confirmed_at=NOW(),
                            updated_at=NOW(), bejerman_error=NULL WHERE id=%s""", [order_id])
                _execute("SELECT movivac_guard_release(%s)", [order_id])
            return get_order(order_id)
    finally:
        if owns_client:
            client.close()
