"""Orden de entrega de cambio de equipos ('swap').

Cubre lo propio de la orden: alta y edición con equipos recibidos, reserva de las OS,
permisos del destino, candidatos, pie del RT y su tope de renglones, controles antes de
emitir, cancelación, entrega y registro de los equipos entregados. La toma en sí (qué le
pasa a cada OS) la cubre `test_device_swap.py`.

No sale a Bejerman: el stock de STR y los encolados se simulan.
"""

from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import TestCase
from rest_framework.test import APIClient

from service.auth import issue_token
from service.models import User
from service.tests.schema_helpers import apply_application_schema


ARTICLE = "1105003"


class SwapDeliveryOrderTests(TestCase):
    @classmethod
    def setUpClass(cls):
        apply_application_schema()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        key = uuid4().hex
        cls.users = {}
        for role in ("jefe", "recepcion", "ventas"):
            cls.users[role] = User.objects.create(
                nombre=f"{role} {key}", email=f"{role}-{key}@example.invalid", hash_pw="", rol=role, activo=True
            )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO customers (razon_social, cod_empresa) VALUES (%s, %s) RETURNING id",
                [f"Clínica {key}", f"C{key[:6]}"],
            )
            cls.customer_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO customers (razon_social, cod_empresa) VALUES (%s, %s) RETURNING id",
                [f"Otro {key}", f"O{key[:6]}"],
            )
            cls.other_customer_id = cur.fetchone()[0]
            cur.execute("SELECT id FROM customers WHERE LOWER(razon_social) LIKE %s ORDER BY id LIMIT 1", ["%mg%bio%"])
            row = cur.fetchone()
            if row:
                cls.mg_owner_id = row[0]
            else:
                cur.execute("INSERT INTO customers (razon_social) VALUES ('MG BIO SRL') RETURNING id")
                cls.mg_owner_id = cur.fetchone()[0]
        cls.key = key

    def setUp(self):
        self.client = APIClient()
        patches = {
            "venta": patch("service.bejerman_sync.enqueue_stock_venta_for_ingreso", return_value={"status": "pending"}),
            "baja": patch("service.bejerman_sync.enqueue_stock_baja_for_ingreso", return_value={"status": "pending"}),
            "str": patch("service.delivery_order_swaps.serie_en_deposito_de_taller", return_value=True),
            "particular": patch("service.delivery_orders.disable_particular_customer_if_idle"),
        }
        self.mocks = {}
        for name, patcher in patches.items():
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)

    # --- datos ------------------------------------------------------------------------------

    def _os(self, *, customer_id=None, estado="reparado", presupuesto="no_aplica", serial=None):
        serial = serial or f"RECIB-{uuid4().hex[:10]}"
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO devices (customer_id, numero_serie, tipo_equipo) VALUES (%s, %s, 'CPAP') RETURNING id",
                [customer_id or self.customer_id, serial],
            )
            device_id = cur.fetchone()[0]
            cur.execute(
                """INSERT INTO ingresos (device_id, estado, motivo, presupuesto_estado)
                   VALUES (%s, %s, 'reparación', %s) RETURNING id""",
                [device_id, estado, presupuesto],
            )
            return cur.fetchone()[0], device_id, serial

    def _item(self, partida=None, **extra):
        return {
            "articleCode": ARTICLE,
            "articleName": "CPAP AirSense 11",
            "description": "CPAP AirSense 11",
            "quantity": 1,
            "unitPrice": 1000,
            "articleRequiresPartida": True,
            "stockDepositCode": "VAL",
            "partidas": [{"partida": partida or f"NUEVO-{uuid4().hex[:8]}", "assignedQuantity": 1, "stockDepositCode": "VAL"}],
            **extra,
        }

    def _payload(self, received, *, items=None, customer_id=None):
        return {
            "deliveryType": "swap",
            "customerId": customer_id or self.customer_id,
            "companyKey": "SEPID",
            "sellerCode": "ADM",
            "items": items or [self._item()],
            "receivedDevices": received,
        }

    def _create(self, received, *, actor="jefe", **kwargs):
        from service.delivery_orders import create_delivery_order

        return create_delivery_order(self._payload(received, **kwargs), self.users[actor].id, validate_partida_stock=False)

    def _error(self, func, *args, **kwargs):
        from service.delivery_orders import DeliveryOrderError

        with self.assertRaises(DeliveryOrderError) as raised:
            func(*args, **kwargs)
        return raised.exception

    def _owner(self, device_id):
        with connection.cursor() as cur:
            cur.execute("SELECT customer_id FROM devices WHERE id = %s", [device_id])
            return cur.fetchone()[0]

    def _ingreso(self, ingreso_id):
        with connection.cursor() as cur:
            cur.execute(
                """SELECT estado::text, resolucion, cambio_destino_viejo, remito_salida, presupuesto_estado::text
                     FROM ingresos WHERE id = %s""",
                [ingreso_id],
            )
            return dict(zip(("estado", "resolucion", "destino", "remito", "presupuesto"), cur.fetchone()))

    def _set_remito(self, order_id, remito="RT R 00004-00012345"):
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE delivery_orders SET remito_number = %s, status = 'armado_pendiente_entrega' WHERE id = %s",
                [remito, order_id],
            )
        return remito

    # --- alta, reserva y validaciones --------------------------------------------------------

    def test_crea_la_orden_con_lo_recibido_y_reserva_la_os(self):
        ingreso_id, device_id, serial = self._os()
        order = self._create([{"ingresoId": ingreso_id, "destino": "venta"}])
        self.assertEqual(order["deliveryType"], "swap")
        [recibido] = order["receivedDevices"]
        self.assertEqual(recibido["ingresoId"], ingreso_id)
        self.assertEqual(recibido["equipmentSerial"], serial)
        self.assertEqual(recibido["destino"], "venta")
        self.assertEqual(recibido["status"], "pendiente_rt")
        self.assertEqual(order["swapSummary"]["applyPending"], 1)
        # La reserva no cambia nada todavía: el equipo sigue siendo del cliente.
        self.assertEqual(self._owner(device_id), self.customer_id)
        error = self._error(self._create, [{"ingresoId": ingreso_id, "destino": "venta"}])
        self.assertEqual(error.code, "SWAP_INGRESO_NOT_ELIGIBLE")
        self.assertIn(order["orderNumber"], str(error))

    def test_sin_cliente_o_sin_equipos_recibidos_no_se_crea(self):
        from service.delivery_orders import create_delivery_order

        ingreso_id, _, _ = self._os()
        payload = self._payload([{"ingresoId": ingreso_id}])
        payload.pop("customerId")
        payload["customerName"] = "Cliente sin registrar"
        error = self._error(create_delivery_order, payload, self.users["jefe"].id, validate_partida_stock=False)
        self.assertEqual(error.code, "SWAP_CUSTOMER_REQUIRED")
        error = self._error(self._create, [])
        self.assertEqual(error.code, "SWAP_RECEIVED_REQUIRED")

    def test_no_se_toma_la_os_de_otro_cliente_ni_con_presupuesto_aprobado(self):
        ajeno, _, _ = self._os(customer_id=self.other_customer_id)
        error = self._error(self._create, [{"ingresoId": ajeno}])
        self.assertEqual(error.code, "SWAP_INGRESO_NOT_ELIGIBLE")
        self.assertIn("no del cliente de la orden", str(error))
        aprobado, _, _ = self._os(presupuesto="aprobado")
        error = self._error(self._create, [{"ingresoId": aprobado}])
        self.assertIn("presupuesto aprobado", str(error))
        cerrada, _, _ = self._os(estado="entregado")
        error = self._error(self._create, [{"ingresoId": cerrada}])
        self.assertIn("siguen en el taller", str(error))

    def test_la_serie_recibida_no_puede_ser_tambien_la_entregada(self):
        ingreso_id, _, serial = self._os()
        error = self._error(self._create, [{"ingresoId": ingreso_id}], items=[self._item(partida=serial)])
        self.assertEqual(error.code, "SWAP_SERIAL_IN_BOTH_SIDES")

    def test_el_cambio_tiene_que_entrar_en_un_solo_rt(self):
        ingreso_id, _, _ = self._os()
        items = [self._item() for _ in range(21)]
        error = self._error(self._create, [{"ingresoId": ingreso_id}], items=items)
        self.assertEqual(error.code, "SWAP_RT_TOO_LONG")

    def test_el_destino_lo_define_quien_tiene_el_permiso_patrimonial(self):
        from service.delivery_order_swaps import set_received_device_destination

        ingreso_id, _, _ = self._os()
        error = self._error(self._create, [{"ingresoId": ingreso_id, "destino": "mg"}], actor="recepcion")
        self.assertEqual(error.code, "SWAP_DESTINATION_FORBIDDEN")
        order = self._create([{"ingresoId": ingreso_id}], actor="recepcion")
        [recibido] = order["receivedDevices"]
        self.assertEqual(recibido["status"], "sin_destino")
        error = self._error(
            set_received_device_destination, order["id"], recibido["id"], {"destino": "venta"}, self.users["recepcion"].id
        )
        self.assertEqual(error.code, "SWAP_DESTINATION_FORBIDDEN")
        actualizada = set_received_device_destination(
            order["id"], recibido["id"], {"destino": "venta"}, self.users["ventas"].id
        )
        self.assertEqual(actualizada["receivedDevices"][0]["destino"], "venta")
        self.assertEqual(actualizada["receivedDevices"][0]["status"], "pendiente_rt")

    def test_editar_conserva_los_recibidos_si_no_se_envian(self):
        from service.delivery_orders import update_delivery_order

        ingreso_id, _, _ = self._os()
        order = self._create([{"ingresoId": ingreso_id, "destino": "desguace"}])
        payload = self._payload([])
        payload.pop("receivedDevices")
        # La edición valida las partidas contra el stock de Bejerman: acá se simula.
        with patch("service.delivery_orders._validate_delivery_partidas_stock"):
            updated = update_delivery_order(order["id"], payload, self.users["jefe"].id)
        self.assertEqual([d["ingresoId"] for d in updated["receivedDevices"]], [ingreso_id])
        self.assertEqual(updated["receivedDevices"][0]["destino"], "desguace")

    def test_cancelar_la_orden_libera_la_os(self):
        from service.delivery_orders import cancel_order
        from service.toma_equipos import toma_de_la_os

        ingreso_id, _, _ = self._os()
        order = self._create([{"ingresoId": ingreso_id, "destino": "venta"}])
        cancelled = cancel_order(order["id"], self.users["jefe"].id)
        self.assertEqual(cancelled["receivedDevices"][0]["status"], "descartado")
        self.assertIsNone(toma_de_la_os(ingreso_id))
        nueva = self._create([{"ingresoId": ingreso_id, "destino": "venta"}])
        self.assertEqual(nueva["receivedDevices"][0]["ingresoId"], ingreso_id)

    # --- candidatos ----------------------------------------------------------------------------

    def test_los_candidatos_dicen_por_que_una_os_no_se_puede_tomar(self):
        libre, _, _ = self._os()
        aprobado, _, _ = self._os(presupuesto="aprobado")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_token(self.users['ventas'])}")
        response = self.client.get(
            f"/api/ordenes-entrega/cambio/candidatos/?customerId={self.customer_id}&companyKey=SEPID"
        )
        self.assertEqual(response.status_code, 200, response.data)
        by_id = {item["ingresoId"]: item for item in response.data["items"]}
        self.assertTrue(by_id[libre]["available"])
        self.assertTrue(by_id[libre]["inStr"])
        self.assertFalse(by_id[aprobado]["available"])
        self.assertTrue(any("presupuesto aprobado" in reason for reason in by_id[aprobado]["reasons"]))
        self.assertTrue(response.data["canSetDestination"])

    # --- RT ------------------------------------------------------------------------------------

    def test_el_rt_lleva_lo_vendido_y_al_pie_lo_recibido(self):
        from service.bejerman_delivery import _assert_remito_payload_print_limits, _bridge_order
        from service.bejerman_sdk import build_delivery_remito_comprobante, delivery_remito_config
        from service.delivery_orders import get_delivery_order

        ingreso_id, _, serial = self._os()
        order = self._create([{"ingresoId": ingreso_id, "destino": "venta"}])
        comprobante = build_delivery_remito_comprobante(
            {
                "groupId": "brg-cambio",
                "issueDate": "2026-10-29",
                "customerCode": "CLI",
                "customerName": "Clínica",
                "sellerCode": "ADM",
                "paymentTermCode": "30",
                "orders": [_bridge_order(get_delivery_order(order["id"]))],
            },
            delivery_remito_config({"type": "RT", "operation": "MC", "deposit": "VAL"}),
        )["comprobante"]
        items = comprobante["Comprobante_Items"]
        self.assertEqual(comprobante["Comprobante_Tipo"], "RT")
        self.assertEqual(items[0]["Item_Tipo"], "A")
        self.assertEqual(items[0]["Item_CodigoArticulo"], ARTICLE)
        self.assertEqual([item["Item_Tipo"] for item in items[-2:]], ["L", "L"])
        self.assertEqual(items[-2]["Item_DescripArticulo"], "Se reciben en parte de pago:")
        self.assertIn(f"NS {serial}", items[-1]["Item_DescripArticulo"])
        self.assertIn(f"OS {ingreso_id:05d}", items[-1]["Item_DescripArticulo"])
        # Lo recibido no es un renglón de artículo: no mueve stock.
        self.assertTrue(all(item["Item_CantidadUM1"] == 0 for item in items[-2:]))
        _assert_remito_payload_print_limits("swap", comprobante)

    def test_no_se_emite_sin_destino_ni_con_la_serie_fuera_de_str(self):
        from service.delivery_order_swaps import assert_swap_ready_for_remito
        from service.delivery_orders import get_delivery_order

        ingreso_id, _, _ = self._os()
        order = self._create([{"ingresoId": ingreso_id}], actor="recepcion")
        error = self._error(assert_swap_ready_for_remito, get_delivery_order(order["id"]))
        self.assertEqual(error.code, "SWAP_DESTINATION_PENDING")
        with connection.cursor() as cur:
            cur.execute("UPDATE delivery_order_received_devices SET destino = 'venta' WHERE order_id = %s", [order["id"]])
        assert_swap_ready_for_remito(get_delivery_order(order["id"]))
        self.mocks["str"].return_value = False
        error = self._error(assert_swap_ready_for_remito, get_delivery_order(order["id"]))
        self.assertEqual(error.code, "SWAP_RECEIVED_NOT_IN_STR")

    def test_un_cambio_no_se_agrupa_con_otras_ordenes_en_el_rt(self):
        from service.bejerman_delivery import _validate_remito_orders
        from service.delivery_orders import get_delivery_order

        primero, _, _ = self._os()
        segundo, _, _ = self._os()
        a = get_delivery_order(self._create([{"ingresoId": primero, "destino": "venta"}])["id"])
        b = get_delivery_order(self._create([{"ingresoId": segundo, "destino": "venta"}])["id"])
        error = self._error(_validate_remito_orders, [a, b])
        self.assertEqual(error.code, "SWAP_REMITO_SINGLE_ORDER")

    # --- aplicación con el RT y entrega ---------------------------------------------------------

    def test_con_el_rt_se_aplica_la_toma_y_se_fichan_los_entregados(self):
        from service.delivery_order_swaps import apply_swap_after_remito

        ingreso_id, device_id, _ = self._os(presupuesto="pendiente")
        entregado = f"NUEVO-{uuid4().hex[:8]}"
        order = self._create([{"ingresoId": ingreso_id, "destino": "venta"}], items=[self._item(partida=entregado)])
        remito = self._set_remito(order["id"])
        [result] = apply_swap_after_remito([order["id"]], None, self.users["jefe"].id, remito)
        self.assertEqual(len(result["applied"]), 1)
        self.assertEqual(result["failed"], [])
        self.assertEqual(self._owner(device_id), self.mg_owner_id)
        estado = self._ingreso(ingreso_id)
        self.assertEqual(estado["estado"], "entregado")
        self.assertEqual(estado["resolucion"], "cambio")
        self.assertEqual(estado["destino"], "venta")
        self.assertEqual(estado["remito"], remito)
        self.assertEqual(estado["presupuesto"], "no_aplica")
        self.mocks["venta"].assert_called_once()
        self.assertEqual(result["delivered"][0]["result"], "creado")
        with connection.cursor() as cur:
            cur.execute("SELECT customer_id FROM devices WHERE numero_serie = %s", [entregado])
            self.assertEqual(cur.fetchone()[0], self.customer_id)
        # Idempotente: una segunda confirmación (conciliación) no vuelve a aplicar nada.
        [again] = apply_swap_after_remito([order["id"]], None, self.users["jefe"].id, remito)
        self.assertEqual(again["applied"], [])
        self.mocks["venta"].assert_called_once()

    def test_la_os_tomada_no_queda_para_facturar_al_cliente(self):
        from service.delivery_order_swaps import apply_swap_after_remito
        from service.service_order_billing import (
            get_service_order_billing_item,
            list_service_orders_to_bill,
        )

        ingreso_id, _, _ = self._os(presupuesto="pendiente")
        order = self._create([{"ingresoId": ingreso_id, "destino": "venta"}])
        apply_swap_after_remito([order["id"]], None, self.users["jefe"].id, self._set_remito(order["id"]))
        # La OS quedó entregada y sin factura, que es justo lo que lista cobranzas.
        self.assertEqual(self._ingreso(ingreso_id)["estado"], "entregado")
        self.assertIsNone(get_service_order_billing_item(ingreso_id, include_invoiced=False))
        ids = [item["id"] for item in list_service_orders_to_bill({"limit": 500})["items"]]
        self.assertNotIn(ingreso_id, ids)

    def test_el_equipo_propio_entregado_queda_vendido_al_cliente(self):
        from service.delivery_order_swaps import apply_swap_after_remito

        ingreso_id, _, _ = self._os()
        serial = f"MGV-{uuid4().hex[:8]}"
        with connection.cursor() as cur:
            cur.execute(
                """INSERT INTO devices (customer_id, numero_serie, numero_interno, tipo_equipo)
                   VALUES (%s, %s, 'MG 0777', 'CPAP') RETURNING id""",
                [self.mg_owner_id, serial],
            )
            mg_device = cur.fetchone()[0]
        order = self._create([{"ingresoId": ingreso_id, "destino": "desguace"}], items=[self._item(partida=serial)])
        remito = self._set_remito(order["id"])
        [result] = apply_swap_after_remito([order["id"]], None, self.users["jefe"].id, remito)
        self.assertEqual(result["delivered"][0]["result"], "venta_mg")
        self.assertEqual(self._ingreso(ingreso_id)["estado"], "baja")
        self.mocks["baja"].assert_called_once()
        with connection.cursor() as cur:
            cur.execute(
                "SELECT mg_estado, mg_venta_customer_id, mg_venta_remito_numero FROM devices WHERE id = %s", [mg_device]
            )
            self.assertEqual(cur.fetchone(), ("inactivo_venta", self.customer_id, remito))
            cur.execute("SELECT source FROM device_mg_events WHERE device_id = %s", [mg_device])
            self.assertEqual(cur.fetchone()[0], "orden_entrega")

    def test_la_entrega_espera_a_que_se_aplique_la_toma(self):
        from service.delivery_order_swaps import apply_swap_after_remito
        from service.delivery_orders import mark_delivered

        ingreso_id, _, _ = self._os()
        order = self._create([{"ingresoId": ingreso_id, "destino": "mg"}])
        remito = self._set_remito(order["id"])
        error = self._error(mark_delivered, order["id"], self.users["jefe"].id, remito)
        self.assertEqual(error.code, "SWAP_APPLY_PENDING")
        apply_swap_after_remito([order["id"]], None, self.users["jefe"].id, remito)
        # Parque propio: la OS sigue abierta como reparación interna y no se mueve stock.
        estado = self._ingreso(ingreso_id)
        self.assertEqual(estado["estado"], "reparado")
        self.assertEqual(estado["destino"], "mg")
        self.mocks["venta"].assert_not_called()
        self.mocks["baja"].assert_not_called()
        delivered = mark_delivered(order["id"], self.users["jefe"].id, remito)
        self.assertEqual(delivered["status"], "entregado_pendiente_facturacion")

    def test_la_os_reservada_no_se_libera_ni_se_entrega(self):
        ingreso_id, _, _ = self._os()
        order = self._create([{"ingresoId": ingreso_id, "destino": "venta"}])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_token(self.users['jefe'])}")
        response = self.client.get(f"/api/ingresos/{ingreso_id}/remito/")
        self.assertEqual(response.status_code, 409)
        self.assertIn(order["orderNumber"], response.data["detail"])
        response = self.client.post(
            f"/api/ingresos/{ingreso_id}/entregar/", {"remito_salida": "RSS 00004-00000001"}, format="json"
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn(order["orderNumber"], response.data["detail"])
