"""NEXORA: el RSS R 00001-00026345 es de las OS 29669 y 29670, no de la OS 29870 de SIED.

El 02/11/2026 a las 17:17 se usó «Cargar remito» con el 26345 en la orden OS-29870 (SIED, Movi-vac
B8-0906). Ese remito de papel es el de la entrega de julio a RAQUEL VALERIO RODRIGUES DA SILVA:
la FC A 00002-00000494 del 30/07/2026 dice «Según RT N° 26345» con las series E2123202226 /
H2123218316. El comprobante de SIED ya se borró en Bejerman con
sql/ops/bejerman_borrar_rss_00001_00026345_sied_20261103.sql: correr esto DESPUÉS de ese script.

Pasos:
1. SIED: se desvincula el grupo del remito de la orden OS-29870 (queda `failed` y `superseded`,
   sin reintento), la orden vuelve a pendiente sin remito y la OS 29870 vuelve a `liberado`. Se
   borra el evento «entregado» de las 17:17: esa entrega nunca pasó.
2. El renglón del CPAP de la orden OS-29669 pasa de 1105002 «Auto CPAP BMC G2S A20» a 1103001
   «CPAP RESmart BMC GII E-20C-H-O», que es donde Bejerman tiene la partida (la FC de julio y la
   venta de 2023 usan ese artículo).
3. Se registra el RSS R 00001-00026345 en la orden OS-29669 por el mismo camino que «Cargar
   remito» (crea el comprobante en Bejerman y saca las dos partidas de STC) y se la da por
   entregada. La OS 29670 queda entregada con la fecha de la OS 29669 (28/07/2026).

Correr dentro del contenedor de producción (dev escribe en SBDPSEP):
    docker exec -i nexora-api python manage.py shell < regularizar_rss_00001_00026345_20261103.py
Por defecto es un ensayo: hace el paso 1 y el 2 dentro de una transacción que se revierte y
valida el remito sin mandarlo. APPLY=1 aplica todo.
"""
import json
import os

from django.db import connection, transaction

from service.bejerman_delivery import (
    _validate_remito_orders,
    normalize_delivery_order_manual_remito_number,
    register_delivery_order_remitos,
)
from service.delivery_orders import (
    create_event,
    get_delivery_order,
    mark_delivered,
    sync_delivery_order_remito_projection,
    update_item_article,
)

APPLY = os.environ.get("APPLY") == "1"
ACTOR = 2  # Lautaro, el mismo usuario que cargó el remito en la orden equivocada.
REGULARIZACION = "rss-00001-00026345-20261103"
REMITO = "RSS R 00001-00026345"

SIED_ORDER = "do-6fb35c36-4469-4d57-823d-656d0c0be648"
SIED_GROUP = "brg-239793ca-f2c2-45f3-b0c2-0402c59c35c3"
SIED_OS = 29870
RVRDS_ORDER = "do-d80777b4-ae1a-42fc-aa29-5814c61a51b5"
OS_CPAP, OS_HUMIDIFICADOR = 29669, 29670
CPAP_ARTICULO_MAL, CPAP_ARTICULO = "1105002", "1103001"
CPAP_DESCRIPCION = "CPAP RESmart BMC GII E-20C-H-O"


class Ensayo(Exception):
    pass


def rows(sql, params=None):
    with connection.cursor() as cur:
        cur.execute(sql, params or [])
        columns = [column[0] for column in cur.description or []]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


def one(sql, params=None):
    found = rows(sql, params)
    return found[0] if found else None


def foto():
    return {
        "grupo_sied": rows("SELECT * FROM bejerman_remito_groups WHERE id = %s", [SIED_GROUP]),
        "vinculos_sied": rows(
            "SELECT * FROM delivery_order_remito_links WHERE order_id = %s", [SIED_ORDER]
        ),
        "asignaciones_sied": rows(
            """
            SELECT a.* FROM delivery_order_remito_item_allocations a
              JOIN delivery_order_remito_links l ON l.id = a.link_id
             WHERE l.order_id = %s
            """,
            [SIED_ORDER],
        ),
        "ordenes": rows(
            "SELECT * FROM delivery_orders WHERE id IN (%s, %s)", [SIED_ORDER, RVRDS_ORDER]
        ),
        "renglones_rvrds": rows("SELECT * FROM delivery_order_items WHERE order_id = %s", [RVRDS_ORDER]),
        "partidas_rvrds": rows(
            """
            SELECT p.* FROM delivery_order_item_partidas p
              JOIN delivery_order_items i ON i.id = p.order_item_id
             WHERE i.order_id = %s
            """,
            [RVRDS_ORDER],
        ),
        "ingresos": rows(
            "SELECT id, estado, remito_salida, fecha_entrega, ubicacion_id FROM ingresos WHERE id IN (%s, %s, %s)",
            [OS_CPAP, OS_HUMIDIFICADOR, SIED_OS],
        ),
        "evento_entrega_sied": rows(
            "SELECT * FROM ingreso_events WHERE ticket_id = %s AND a_estado = 'entregado'", [SIED_OS]
        ),
    }


def revertir_sied():
    grupo = one(
        """
        SELECT status, remito_number, customer_code, order_ids
          FROM bejerman_remito_groups WHERE id = %s FOR UPDATE
        """,
        [SIED_GROUP],
    )
    orden = one("SELECT status, remito_number FROM delivery_orders WHERE id = %s FOR UPDATE", [SIED_ORDER])
    ingreso = one("SELECT estado, remito_salida FROM ingresos WHERE id = %s FOR UPDATE", [SIED_OS])
    if grupo and grupo["status"] == "failed" and ingreso and ingreso["estado"] == "liberado":
        print("SIED: ya revertido")
        return
    order_ids = grupo["order_ids"] if grupo else None
    if isinstance(order_ids, str):
        order_ids = json.loads(order_ids)
    if not (
        grupo
        and grupo["status"] == "generated"
        and grupo["remito_number"] == REMITO
        and grupo["customer_code"] == "SIED"
        and order_ids == [SIED_ORDER]
        and orden
        and orden["status"] == "armado_pendiente_entrega"
        and orden["remito_number"] == REMITO
        and ingreso
        and ingreso["estado"] == "entregado"
        and ingreso["remito_salida"] == REMITO
    ):
        raise RuntimeError(f"Guarda SIED fallida: grupo={grupo} orden={orden} ingreso={ingreso}")

    evento = rows(
        """
        SELECT id, ts, usuario_id, comentario FROM ingreso_events
         WHERE ticket_id = %s AND a_estado = 'entregado'
           AND comentario = 'Entrega registrada por RSS Bejerman'
           AND ts >= '2026-11-02 17:17:00-03' AND ts < '2026-11-02 17:18:00-03'
        """,
        [SIED_OS],
    )
    if len(evento) != 1:
        raise RuntimeError(f"Guarda SIED fallida: se esperaba un evento de entrega y hay {len(evento)}")

    with connection.cursor() as cur:
        cur.execute(
            """
            DELETE FROM delivery_order_remito_item_allocations
             WHERE link_id IN (
               SELECT id FROM delivery_order_remito_links WHERE order_id = %s AND remito_group_id = %s
             )
            """,
            [SIED_ORDER, SIED_GROUP],
        )
        cur.execute(
            "DELETE FROM delivery_order_remito_links WHERE order_id = %s AND remito_group_id = %s",
            [SIED_ORDER, SIED_GROUP],
        )
        cur.execute(
            """
            UPDATE bejerman_remito_groups
               SET status = 'failed',
                   next_retry_at = NULL,
                   last_error = %s,
                   response_summary = COALESCE(response_summary, '{}'::jsonb) || %s::jsonb
             WHERE id = %s
            """,
            [
                "Anulado: el RSS 00001-00026345 es de las OS 29669/29670 y se borró de Bejerman el 03/11/2026.",
                json.dumps(
                    {
                        "reviewState": "superseded",
                        "voidedInBejerman": True,
                        "voidedReason": "remito de papel de otra entrega cargado en esta orden",
                        "previousStatus": "generated",
                        "regularizationId": REGULARIZACION,
                    }
                ),
                SIED_GROUP,
            ],
        )
    sync_delivery_order_remito_projection([SIED_ORDER], ACTOR)
    with connection.cursor() as cur:
        cur.execute(
            """
            UPDATE ingresos
               SET estado = 'liberado'::ticket_state, remito_salida = NULL, fecha_entrega = NULL
             WHERE id = %s AND estado = 'entregado'
            """,
            [SIED_OS],
        )
        cur.execute("DELETE FROM ingreso_events WHERE id = %s", [evento[0]["id"]])
    create_event(
        SIED_ORDER,
        ACTOR,
        "bejerman_remito_voided",
        note=(
            "El RSS R 00001-00026345 se había cargado en esta orden por error: es el remito de papel "
            "de las OS 29669 y 29670. Se borró de Bejerman (B8-0906 volvió a STC) y la orden vuelve "
            "a esperar su remito."
        ),
        metadata={
            "groupId": SIED_GROUP,
            "remitoNumber": REMITO,
            "regularizationId": REGULARIZACION,
            "ingresoEventoBorrado": {k: str(v) for k, v in evento[0].items()},
        },
    )

    despues = one(
        "SELECT status, remito_number, bejerman_remito_group_id FROM delivery_orders WHERE id = %s",
        [SIED_ORDER],
    )
    ingreso = one("SELECT estado, remito_salida, fecha_entrega FROM ingresos WHERE id = %s", [SIED_OS])
    if despues["remito_number"] or despues["bejerman_remito_group_id"] or despues["status"] != "armado_pendiente_entrega":
        raise RuntimeError(f"La orden de SIED no quedó pendiente sin remito: {despues}")
    if ingreso["estado"] != "liberado" or ingreso["remito_salida"] or ingreso["fecha_entrega"]:
        raise RuntimeError(f"La OS 29870 no quedó liberada: {ingreso}")
    print("SIED: orden", despues, "| OS 29870", ingreso)


def renglon_cpap(order):
    renglones = [item for item in order.get("items") or [] if item.get("ingresoId") == OS_CPAP]
    if len(renglones) != 1:
        raise RuntimeError(f"Se esperaba un renglón de la OS {OS_CPAP} y hay {len(renglones)}")
    return renglones[0]


def corregir_articulo_cpap():
    order = get_delivery_order(RVRDS_ORDER, include_events=False)
    item = renglon_cpap(order)
    if item["articleCode"] == CPAP_ARTICULO:
        print("CPAP: el renglón ya tiene", CPAP_ARTICULO)
        return
    if item["articleCode"] != CPAP_ARTICULO_MAL or item["partida"] != "E2123202226":
        raise RuntimeError(f"Renglón del CPAP inesperado: {item}")
    update_item_article(
        RVRDS_ORDER,
        item["id"],
        ACTOR,
        {
            "articleCode": CPAP_ARTICULO,
            "articleName": CPAP_DESCRIPCION,
            "articleRequiresPartida": True,
            "unitPrice": item.get("unitPrice"),
            "partida": item["partida"],
            "partidaExpirationDate": item.get("partidaExpirationDate"),
            "stockDepositCode": "STC",
        },
    )
    item = renglon_cpap(get_delivery_order(RVRDS_ORDER, include_events=False))
    print(
        "CPAP: renglón",
        {k: item.get(k) for k in ("articleCode", "articleName", "partida", "stockDepositCode", "stockAvailableQuantity")},
    )
    if item["articleCode"] != CPAP_ARTICULO:
        raise RuntimeError("El artículo del CPAP no quedó corregido")


def validar_remito():
    order = get_delivery_order(RVRDS_ORDER, include_events=False)
    if order.get("status") != "armado_pendiente_entrega" or order.get("remitoNumber") or order.get("bejermanRemitoGroupId"):
        raise RuntimeError(f"La orden OS-29669 no está pendiente sin remito: {order.get('status')} {order.get('remitoNumber')}")
    documento = normalize_delivery_order_manual_remito_number(order, REMITO)
    compatibilidad = _validate_remito_orders([order])
    print(
        "Remito:",
        {k: documento.get(k) for k in ("remitoNumber", "documentMode", "companyKey")},
        "| cliente:",
        {k: compatibilidad.get(k) for k in ("customerCode", "customerName", "propietarioNombre", "propietarioDoc")},
        "| renglones:",
        [(i.get("ingresoId"), i.get("articleCode"), [p.get("partida") for p in i.get("partidas") or []]) for i in order["items"]],
    )
    if documento.get("documentMode") != "register":
        raise RuntimeError("El 00001 debería registrarse (documentMode=register)")


print("FOTO_ANTES=" + json.dumps(foto(), default=str, ensure_ascii=False))

try:
    with transaction.atomic():
        revertir_sied()
        corregir_articulo_cpap()
        validar_remito()
        if not APPLY:
            raise Ensayo()
except Ensayo:
    print("ENSAYO: pasos 1 y 2 revertidos, no se mandó nada a Bejerman.")
else:
    resultado = register_delivery_order_remitos(RVRDS_ORDER, ACTOR, {"remitos": [{"remitoNumber": REMITO}]})
    print(
        "Registro:",
        {k: resultado.get(k) for k in ("success", "partial", "remitoNumbers", "remitoSetStatus", "error")},
    )
    if not resultado.get("success") or resultado.get("remitoSetStatus") != "complete":
        raise RuntimeError("El registro del RSS no quedó completo: revisar antes de entregar")
    with transaction.atomic():
        mark_delivered(RVRDS_ORDER, ACTOR, None)
        with connection.cursor() as cur:
            cur.execute(
                """
                UPDATE ingresos
                   SET fecha_entrega = (SELECT fecha_entrega FROM ingresos WHERE id = %s)
                 WHERE id = %s AND estado = 'entregado'
                """,
                [OS_CPAP, OS_HUMIDIFICADOR],
            )
    print("FOTO_DESPUES=" + json.dumps(foto(), default=str, ensure_ascii=False))
