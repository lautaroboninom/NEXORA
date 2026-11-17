"""Reservas y operaciones de repuestos de las versiones de presupuesto.

Las reservas son una proyección de los renglones guardados; las operaciones
físicas se conservan como snapshots para que el worker las registre una vez.
Este módulo nunca llama a Bejerman ni modifica sus existencias confirmadas.
Los repuestos usados son la excepción local: no existen en Bejerman y se
descuentan o reponen del depósito TALLER en la misma transacción.
"""

import json
from decimal import Decimal, InvalidOperation

from django.db import connection
from rest_framework.exceptions import ValidationError


RESERVATION_STATES = ("pendiente", "presupuestado", "emitido")
CLOSED_INGRESO_STATES = (
    "entregado", "alquilado", "baja", "vendido_pendiente_entrega", "vendido_entregado",
)
DEPOSITS = ("VAL", "SAR")
TALLER = "TALLER"


def _rows(sql, params=()):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        names = [column[0] for column in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]


def _lock_suffix():
    return " FOR UPDATE" if connection.vendor == "postgresql" else ""


def lock_ingreso(ingreso_id):
    """Primero se bloquea la OS, después su quote: también durante el clonado."""
    rows = _rows("SELECT id FROM ingresos WHERE id=%s" + _lock_suffix(), [ingreso_id])
    if not rows:
        raise ValidationError("Ingreso no encontrado")


def _tipo_articulo(data, current):
    for source in (data, current):
        tipo = str(source.get("tipo_articulo") or "").strip().lower()
        if tipo in ("nuevo", "usado"):
            return tipo
    raw = data.get("repuesto_id") if data.get("repuesto_id") not in (None, "") else current.get("repuesto_id")
    try:
        repuesto_id = int(raw)
    except (TypeError, ValueError):
        return None
    rows = _rows("SELECT tipo_articulo FROM catalogo_repuestos WHERE id=%s", [repuesto_id])
    return str((rows[0].get("tipo_articulo") if rows else None) or "nuevo").lower()


def parse_stock_assignment(data, *, current=None):
    """Nuevos: VAL o SAR, con partida si corresponde. Usados: siempre TALLER, sin partida."""
    current = current or {}
    if _tipo_articulo(data, current) == "usado":
        return TALLER, None
    deposit = str(data.get("stock_deposito", current.get("stock_deposito")) or "VAL").strip().upper()
    if deposit == TALLER:
        raise ValidationError("El depósito Taller es sólo para repuestos usados.")
    if deposit not in DEPOSITS:
        raise ValidationError("El depósito de repuestos debe ser VAL o SAR.")
    partida = str(data.get("stock_partida", current.get("stock_partida")) or "").strip()
    if len(partida) > 100:
        raise ValidationError("La partida no puede superar los 100 caracteres.")
    return deposit, partida or None


def get_reservations(repuesto_ids=None, exclude_quote_id=None):
    """Cantidad positiva reservada por repuesto y depósito, una versión por OS."""
    if repuesto_ids is not None and not repuesto_ids:
        return {}
    filters = ["qi.tipo='repuesto'", "qi.qty>0", "qi.repuesto_id IS NOT NULL", "COALESCE(cr.bejerman_controla_stock,TRUE)"]
    params = []
    if repuesto_ids is not None:
        ids = sorted({int(value) for value in repuesto_ids})
        filters.append("qi.repuesto_id IN (" + ",".join(["%s"] * len(ids)) + ")")
        params.extend(ids)
    if exclude_quote_id is not None:
        filters.append("q.id<>%s")
        params.append(exclude_quote_id)
    rows = _rows(
        """
        WITH latest AS (
          SELECT id, ingreso_id, estado,
                 ROW_NUMBER() OVER (PARTITION BY ingreso_id ORDER BY COALESCE(version_num,1) DESC,id DESC) AS rn
          FROM quotes
        )
        SELECT qi.repuesto_id,
               CASE WHEN COALESCE(cr.tipo_articulo,'nuevo')='usado' THEN 'TALLER'
                    ELSE COALESCE(NULLIF(qi.stock_deposito,''),'VAL') END AS deposito,
               SUM(qi.qty) AS cantidad
          FROM latest q
          JOIN ingresos i ON i.id=q.ingreso_id
          JOIN quote_items qi ON qi.quote_id=q.id
          JOIN catalogo_repuestos cr ON cr.id=qi.repuesto_id
         WHERE q.rn=1 AND CAST(q.estado AS TEXT) IN ('pendiente','presupuestado','emitido')
           AND CAST(i.estado AS TEXT) NOT IN ('entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
           AND """ + " AND ".join(filters) + " GROUP BY 1,2",
        params,
    )
    return {(int(row["repuesto_id"]), row["deposito"]): Decimal(str(row["cantidad"])) for row in rows}


def _positive_quantity(value):
    try:
        quantity = Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")
    return quantity if quantity.is_finite() and quantity > 0 else Decimal("0")


def _snapshot_items(rows):
    grouped = {}
    for row in rows:
        if row.get("bejerman_controla_stock") in (False, 0):
            continue
        quantity = _positive_quantity(row.get("qty"))
        if not quantity:
            continue
        deposit, partida = parse_stock_assignment(row)
        codigo = str(row.get("bejerman_codigo") or row.get("codigo") or row.get("repuesto_codigo") or "").strip()
        key = (row.get("repuesto_id"), codigo, deposit, partida)
        if key not in grouped:
            grouped[key] = {
                "repuesto_id": row.get("repuesto_id"), "codigo": codigo,
                "cantidad": Decimal("0"), "deposito": deposit, "partida": partida,
                "vinculado": bool(row.get("bejerman_codigo")),
                "controla_stock": row.get("bejerman_controla_stock"),
                "controla_partida": row.get("bejerman_controla_partida"),
            }
        grouped[key]["cantidad"] += quantity
    return [{**item, "cantidad": str(item["cantidad"])} for item in grouped.values()]


def _mover_taller(quote_id, ingreso_id, items, tipo, actor_user_id=None):
    """Descuenta (consumo) o repone (devolucion) usados del taller, una sola vez por presupuesto."""
    signo = -1 if tipo == "consumo" else 1
    nota = f"{'Presupuesto aprobado' if tipo == 'consumo' else 'Presupuesto anulado'} · OS {ingreso_id}"
    with connection.cursor() as cur:
        for item in items:
            repuesto_id = int(item["repuesto_id"])
            quantity = _positive_quantity(item.get("cantidad"))
            if not quantity:
                continue
            cur.execute(
                "INSERT INTO repuestos_stock_local(repuesto_id,deposito,cantidad) VALUES (%s,'TALLER',0) ON CONFLICT DO NOTHING",
                [repuesto_id],
            )
            cur.execute(
                "SELECT cantidad FROM repuestos_stock_local WHERE repuesto_id=%s AND deposito='TALLER'" + _lock_suffix(),
                [repuesto_id],
            )
            previo = Decimal(str(cur.fetchone()[0] or 0))
            nuevo = previo + signo * quantity
            cur.execute(
                """
                INSERT INTO repuestos_movimientos
                  (repuesto_id,tipo,qty,stock_prev,stock_new,ref_tipo,ref_id,nota,created_by,deposito)
                VALUES (%s,%s,%s,%s,%s,'quote',%s,%s,%s,'TALLER') ON CONFLICT DO NOTHING
                """,
                [repuesto_id, tipo, signo * quantity, previo, nuevo, quote_id, nota, actor_user_id],
            )
            if cur.rowcount != 1:
                continue  # Ya se movió con este presupuesto.
            cur.execute(
                "UPDATE repuestos_stock_local SET cantidad=%s,updated_at=CURRENT_TIMESTAMP WHERE repuesto_id=%s AND deposito='TALLER'",
                [nuevo, repuesto_id],
            )
            cur.execute("UPDATE catalogo_repuestos SET stock_on_hand=%s WHERE id=%s", [nuevo, repuesto_id])


def enqueue_quote_consumption(quote_id, ingreso_id, actor_user_id=None):
    """Se invoca en la transacción de aprobación; no impide aprobar por faltantes."""
    rows = _rows(
        """
        SELECT qi.repuesto_id,qi.repuesto_codigo,qi.qty,qi.stock_deposito,qi.stock_partida,
               cr.codigo,cr.bejerman_codigo,cr.bejerman_controla_stock,cr.bejerman_controla_partida,
               COALESCE(cr.tipo_articulo,'nuevo') AS tipo_articulo
          FROM quote_items qi LEFT JOIN catalogo_repuestos cr ON cr.id=qi.repuesto_id
         WHERE qi.quote_id=%s AND qi.tipo='repuesto' ORDER BY qi.id
        """, [quote_id],
    )
    snapshot = _snapshot_items(rows)
    taller = [item for item in snapshot if item["deposito"] == TALLER]
    if taller:
        _mover_taller(quote_id, ingreso_id, taller, "consumo", actor_user_id)
    items = [item for item in snapshot if item["deposito"] != TALLER]
    if not items:
        return {"items": taller, "warnings": []} if taller else None
    warnings = []
    for item in items:
        if not item["vinculado"]:
            warnings.append(f"El repuesto {item['codigo'] or 'sin código'} está pendiente de vínculo con Bejerman.")
        elif item["controla_partida"] and not item["partida"]:
            warnings.append(f"Falta seleccionar la partida de {item['codigo']} en {item['deposito']}.")
    payload = json.dumps({"items": items, "warnings": warnings}, ensure_ascii=False)
    json_sql = "%s::jsonb" if connection.vendor == "postgresql" else "%s"
    with connection.cursor() as cur:
        cur.execute(
            """
            INSERT INTO repuestos_presupuesto_operaciones
              (ingreso_id,quote_id,tipo,estado,company_key,request_payload,created_by)
            VALUES (%s,%s,'consumo','pending','SEPID',""" + json_sql + """,%s)
            ON CONFLICT (quote_id,tipo) DO NOTHING
            """, [ingreso_id, quote_id, payload, actor_user_id],
        )
    return {"items": items, "warnings": warnings}


def reverse_quote_consumption(quote_id, ingreso_id, actor_user_id=None):
    """Una anulación legacy nunca crea una entrada que no tenga salida propia."""
    consumidos = _rows(
        "SELECT repuesto_id,qty FROM repuestos_movimientos WHERE ref_tipo='quote' AND ref_id=%s "
        "AND tipo='consumo' AND deposito='TALLER'",
        [quote_id],
    )
    if consumidos:
        _mover_taller(quote_id, ingreso_id,
                      [{"repuesto_id": row["repuesto_id"], "cantidad": abs(Decimal(str(row["qty"])))} for row in consumidos],
                      "devolucion", actor_user_id)
    rows = _rows(
        "SELECT * FROM repuestos_presupuesto_operaciones WHERE quote_id=%s AND tipo='consumo'" + _lock_suffix(),
        [quote_id],
    )
    if not rows:
        return
    operation = rows[0]
    response = operation.get("response_payload") or {}
    if isinstance(response, str):
        response = json.loads(response)
    if operation["estado"] == "cancelled":
        return
    with connection.cursor() as cur:
        if operation["estado"] == "pending" and not response:
            cur.execute(
                "UPDATE repuestos_presupuesto_operaciones SET estado='cancelled',updated_at=CURRENT_TIMESTAMP WHERE id=%s",
                [operation["id"]],
            )
            return
        payload = operation.get("request_payload") or {}
        if isinstance(payload, str):
            payload = json.loads(payload)
        json_sql = "%s::jsonb" if connection.vendor == "postgresql" else "%s"
        cur.execute(
            """
            INSERT INTO repuestos_presupuesto_operaciones
              (ingreso_id,quote_id,tipo,origen_operacion_id,estado,company_key,request_payload,created_by)
            VALUES (%s,%s,'reversion',%s,'pending','SEPID',""" + json_sql + """,%s)
            ON CONFLICT (quote_id,tipo) DO NOTHING
            """, [ingreso_id, quote_id, operation["id"], json.dumps(payload, ensure_ascii=False), actor_user_id],
        )


def extend_quote_stock(items, quote_id):
    from .repuestos_stock import get_stock_summary

    repuesto_ids = {int(item["repuesto_id"]) for item in items if item.get("tipo") == "repuesto" and item.get("repuesto_id")}
    summaries = get_stock_summary(repuesto_ids=repuesto_ids, exclude_quote_id=quote_id)
    warnings = []
    demand = {}
    for item in items:
        if item.get("tipo") != "repuesto":
            continue
        item["stock"] = summaries.get(item.get("repuesto_id"))
        summary = item.get("stock") or {}
        usado = summary.get("tipo_articulo") == "usado"
        item["stock_deposito"] = TALLER if usado else (item.get("stock_deposito") or "VAL")
        item["stock_partida"] = None if usado else (item.get("stock_partida") or None)
        quantity = _positive_quantity(item.get("qty"))
        if not quantity:
            continue
        if not usado and not summary.get("bejerman_vinculado"):
            warnings.append(f"{item.get('descripcion') or 'Repuesto'}: pendiente de vínculo con Bejerman.")
        if summary.get("controla_partida") and not item["stock_partida"]:
            warnings.append(f"{item.get('descripcion') or 'Repuesto'}: falta seleccionar la partida.")
        key = (item.get("repuesto_id"), item["stock_deposito"])
        demand[key] = demand.get(key, Decimal("0")) + quantity
    for (repuesto_id, deposito), quantity in demand.items():
        summary = summaries.get(repuesto_id) or {}
        if summary.get("controla_stock") is False:
            continue
        stock = next((row for row in summary.get("stock_depositos", []) if row.get("deposito") == deposito), {})
        available = stock.get("disponible")
        if available is None:
            warnings.append(f"No hay una lectura confirmada de stock en {deposito}; podés continuar y revisar el movimiento después.")
        elif quantity > Decimal(str(available)):
            warnings.append(f"Stock insuficiente para el repuesto {repuesto_id} en {deposito}: solicitado {quantity}, disponible {available}. Podés continuar.")
    operations = _rows(
        "SELECT id,tipo,estado,last_error FROM repuestos_presupuesto_operaciones WHERE quote_id=%s ORDER BY id",
        [quote_id],
    )
    for operation in operations:
        if operation["estado"] not in {"succeeded", "cancelled"}:
            warnings.append(operation.get("last_error") or "El movimiento de repuestos está pendiente de confirmación en Bejerman.")
    return {"stock_advertencias": list(dict.fromkeys(warnings)), "stock_operaciones": operations}
