"""Toma de la OS 29313 (MG 7985) en la OE-00541 y presupuesto de la OS 29034 (25/11/2026).

OS 29313: el Movi-vac A-220 A1-0137 (MG 7985) lo entregó PAN AS en parte de pago por el D2-1522, que está en la
misma venta que los otros cinco equipos tomados el 02/11 (OE-00541: RT R 00004-00005360 y FC 2-10249 del 25/09,
NC 2-615 del 29/09). La MADRE lo tiene como «TOMADO PANAS». El 29/10 se liberó como equipo de cliente: quedó a
nombre de NOVAMED e «inactivo por venta», con una orden de salida OS-29313 a MG BIO y la partida en STC. Este
script hace lo mismo que la toma del 02/11:
  1. cancela la orden de salida OS-29313 (no tiene remito);
  2. pasa la ficha a MG BIO y reactiva el MG (conserva a PAN AS como cliente que trajo el equipo);
  3. registra la toma en la OE-00541 con destino parque propio;
  4. deja la OS «reparado» en la Estantería de Alquiler, como las otras cinco;
  5. encola el traslado STC -> STL con control estricto del stock de origen (si Bejerman no confirma la
     partida en STC, el trabajo se bloquea sin emitir nada).
OS 29034: es una toma de parte de pago sin entrega, como la 29028 y la 29029, pero conservaba el presupuesto 8803
«presupuestado» por $281.050 + IVA. Se anula por canje: la versión emitida queda como historial y la nueva en
«no aplica».

Se corre dentro de nexora-api:
    docker exec -i nexora-api python manage.py shell < scripts/ops/toma_os29313_presupuesto_os29034_20261125.py
Sin APLICAR=1 hace todo dentro de una transacción y la deshace al final (ensayo).
"""
import json
import os

from django.db import connection, transaction

from service import bejerman_sync
from service.delivery_orders import cancel_order, create_event
from service.rental_shelf import rental_shelf_location
from service.views.ingresos_views import _mg_owner_customer_id, convertir_device_a_propio_mg
from service.views.quotes_views import anular_quote_por_canje

APLICAR = os.environ.get("APLICAR") == "1"
ACTOR = 2
OS_TOMA = 29313
DEVICE = 27911
MG = "MG 7985"
ORDEN_TOMA = "do-212cab66-669c-4ba2-af0d-70262ac4e38f"     # OE-00541
ORDEN_SALIDA = "do-b8eb7efa-2cbb-4715-a67b-477542004602"   # OS-29313
RT = "RT R 00004-00005360"
OS_PRESUPUESTO = 29034


class Ensayo(Exception):
    pass


def una(sql, params=()):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        fila = cur.fetchone()
        if fila is None:
            return None
        return dict(zip([c[0] for c in cur.description], fila))


def todas(sql, params=()):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        nombres = [c[0] for c in cur.description]
        return [dict(zip(nombres, f)) for f in cur.fetchall()]


resultado = {}
try:
    with transaction.atomic():
        # 0. Guardas: todo tiene que estar como se vio el 25/11/2026.
        os_toma = una("SELECT estado::text AS estado, device_id, presupuesto_estado::text AS presupuesto, cliente_original_id "
                      "FROM ingresos WHERE id = %s FOR UPDATE", [OS_TOMA])
        ficha = una("SELECT customer_id, numero_interno, mg_estado FROM devices WHERE id = %s FOR UPDATE", [DEVICE])
        salida = una("SELECT status, remito_number FROM delivery_orders WHERE id = %s FOR UPDATE", [ORDEN_SALIDA])
        ya_tomada = una("SELECT id FROM delivery_order_received_devices WHERE ingreso_id = %s", [OS_TOMA])
        presupuesto = una("SELECT q.id, q.estado::text AS estado, i.estado::text AS os_estado FROM quotes q "
                          "JOIN ingresos i ON i.id = q.ingreso_id WHERE q.ingreso_id = %s ORDER BY q.version_num DESC, q.id DESC LIMIT 1",
                          [OS_PRESUPUESTO])
        esperado = (
            os_toma == {"estado": "liberado", "device_id": DEVICE, "presupuesto": "no_aplica", "cliente_original_id": 163}
            and ficha == {"customer_id": 12, "numero_interno": MG, "mg_estado": "inactivo_venta"}
            and salida and salida["status"] == "armado_pendiente_entrega" and not salida["remito_number"]
            and not ya_tomada
            and presupuesto == {"id": 8803, "estado": "presupuestado", "os_estado": "baja"}
        )
        if not esperado:
            raise RuntimeError(f"No está como se vio el 25/11: {os_toma} {ficha} {salida} {ya_tomada} {presupuesto}")

        # 1. La orden de salida no corresponde: el equipo es nuestro.
        cancel_order(ORDEN_SALIDA, ACTOR, note="Regularización 25/11/2026: el MG 7985 quedó para SEPID por la toma de la "
                                               "OE-00541 (parte de pago por el D2-1522); no se entrega.")

        # 2. La ficha pasa al patrimonio de MG BIO y el MG vuelve a estar activo.
        mg_bio = _mg_owner_customer_id()
        convertir_device_a_propio_mg(DEVICE, MG, mg_bio, ingreso_id=OS_TOMA)

        # 3. La toma queda registrada en la OE-00541, con el mismo formato que las del 02/11.
        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO delivery_order_received_devices
                  (id, order_id, ingreso_id, device_id, equipment_label, equipment_serial, equipment_internal_number,
                   destino, numero_interno_mg, destino_definido_por, destino_definido_at, sort_order, applied_at,
                   applied_remito_number, apply_attempts, created_at, updated_at)
                SELECT 'dor-' || gen_random_uuid(), %s, %s, %s, 'Movi-vac A-220', 'A1-0137', %s, 'mg', %s, %s, now(),
                       COALESCE(MAX(sort_order), 0) + 1, now(), %s, 1, now(), now()
                  FROM delivery_order_received_devices WHERE order_id = %s
                """,
                [ORDEN_TOMA, OS_TOMA, DEVICE, MG, MG, ACTOR, RT, ORDEN_TOMA],
            )

        # 4. La OS deja de estar liberada: queda reparada en la estantería, como las otras cinco.
        estanteria = rental_shelf_location()
        with connection.cursor() as cur:
            cur.execute(
                """
                UPDATE ingresos
                   SET estado = 'reparado', ubicacion_id = %s, cambio_destino_viejo = 'mg', cambio_fecha = now(),
                       cambio_registrado_por = %s, cambio_sin_entrega = FALSE, device_cambio_id = NULL, serial_cambio = NULL
                 WHERE id = %s
                """,
                [estanteria["id"], ACTOR, OS_TOMA],
            )
            cur.execute(
                "INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario) VALUES (%s, 'liberado', 'reparado', %s, %s)",
                [OS_TOMA, ACTOR,
                 f"Cambio de equipos OE-00541 ({RT}): PAN AS S.R.L. entregó este equipo en parte de pago por el D2-1522. "
                 "Queda para SEPID con destino parque propio (MG 7985) y pasa a la estantería de alquiler (STL). "
                 "Registrado el 25/11/2026: el 29/10 se había liberado como equipo de cliente; su orden de salida "
                 "OS-29313 quedó cancelada."],
            )
        create_event(ORDEN_TOMA, ACTOR, "swap_received_devices_applied",
                     note="Equipo recibido en parte de pago registrado el 25/11/2026: MG 7985 (A1-0137, OS 29313) por el D2-1522.")

        # 5. Stock: la partida está en STC; el traslado a STL controla el origen antes de emitir.
        job = bejerman_sync.enqueue_location_transfer_for_ingreso(
            OS_TOMA, source_deposit="STC", target_deposit="STL", source_location="Taller",
            target_location="Estantería de Alquiler", actor_user_id=ACTOR,
        )
        resultado["job"] = {k: job.get(k) for k in ("id", "status", "sync_type", "source_deposit", "target_deposit")} if isinstance(job, dict) else job

        # 6. OS 29034: el presupuesto de la reparación ya no corresponde.
        resultado["presupuesto_29034_anulado"] = anular_quote_por_canje(
            OS_PRESUPUESTO, actor_user_id=ACTOR,
            motivo="Anulación por canje: el equipo de la OS 29034 se tomó en parte de pago sin entrega y quedó para "
                   "SEPID; la reparación presupuestada ya no corresponde.",
        )

        # 7. Cómo quedó.
        resultado["os"] = todas(
            "SELECT i.id, i.estado::text AS estado, l.nombre AS ubicacion, i.presupuesto_estado::text AS presupuesto, "
            "i.cambio_destino_viejo, i.cliente_original_id FROM ingresos i LEFT JOIN locations l ON l.id = i.ubicacion_id "
            "WHERE i.id IN (%s, %s) ORDER BY i.id", [OS_PRESUPUESTO, OS_TOMA])
        resultado["ficha"] = una("SELECT d.customer_id, c.razon_social, d.numero_interno, d.mg_estado FROM devices d "
                                 "JOIN customers c ON c.id = d.customer_id WHERE d.id = %s", [DEVICE])
        resultado["orden_salida"] = una("SELECT order_number, status FROM delivery_orders WHERE id = %s", [ORDEN_SALIDA])
        resultado["tomas_oe00541"] = [f["ingreso_id"] for f in todas(
            "SELECT ingreso_id FROM delivery_order_received_devices WHERE order_id = %s ORDER BY sort_order", [ORDEN_TOMA])]
        resultado["presupuestos_29034"] = todas(
            "SELECT id, version_num, estado::text AS estado, subtotal FROM quotes WHERE ingreso_id = %s ORDER BY version_num",
            [OS_PRESUPUESTO])
        if not APLICAR:
            raise Ensayo()
    resultado["aplicado"] = True
except Ensayo:
    resultado["aplicado"] = False
print(json.dumps(resultado, ensure_ascii=False, default=str, indent=1))
print("APLICADO" if resultado["aplicado"] else "ENSAYO: no quedó nada aplicado (se deshizo la transacción)")
