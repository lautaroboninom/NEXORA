from contextlib import nullcontext
from copy import deepcopy
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from service.repuestos_movimientos import CAUSA_KEY, movement_payload, process_operation, verify_evidence


def item(deposit="VAL"):
    return {"repuesto_id": 1, "codigo": "1501001", "deposito": deposit, "partida": "",
            "cantidad": 2, "controla_stock": True, "controla_partida": False, "vinculado": True}


def evidence(**overrides):
    # Contrato leído en CabMovS/MovStock TEST y producción: en circuito STOCK,
    # CantUM1/2 lleva el signo; CantStockUM1/2 queda en cero.
    return {"origin": "NEXORA-REP-12-SAL-VAL", "remote_company": "SEP", "remote_branch": "", "remote_document_id": 8,
            "remote_line_id": 9, "document_type": "SAL", "circuit": "S",
            "article_code": "1501001", "deposit_code": "VAL", "partida": "",
            "quantity": -2, "quantity_um2": -2, "stock_quantity": 0,
            "stock_quantity_um2": 0, **overrides}


class RepuestosMovementEvidenceTests(SimpleTestCase):
    def test_depositos_tienen_numero_distinto_e_identidad_estable(self):
        operation = {'id': 12, 'tipo': 'consumo'}
        origin, val = movement_payload(operation, 'VAL', [item()])
        _, sar = movement_payload(operation, 'SAR', [item('SAR')])
        self.assertNotEqual(val[0]['Comprobante_Numero'], sar[0]['Comprobante_Numero'])
        self.assertEqual(movement_payload(operation, 'VAL', [item()])[0], origin)
        self.assertEqual(movement_payload(operation, 'VAL', [item()])[1], val)

    def test_stock_salida_signed_units_confirm_even_when_cantstock_is_zero(self):
        _origin, payload = movement_payload({"id": 12, "tipo": "consumo"}, "VAL", [item()])
        self.assertTrue(verify_evidence([evidence()], payload))

    def test_reversal_confirms_positive_units_with_same_article_deposit_and_partida(self):
        _origin, payload = movement_payload({"id": 13, "tipo": "reversion"}, "VAL", [item()])
        self.assertTrue(verify_evidence([evidence(origin="NEXORA-REP-13-ENT-VAL", document_type="ENT", quantity=2, quantity_um2=2)], payload))

    def test_article_without_second_unit_sends_and_expects_zero_um2(self):
        # Las clases Metros y Kilos no tienen segunda unidad: Bejerman la registra en cero.
        cm = {**item(), "cantidad": "0.07"}
        _origin, payload = movement_payload({"id": 12, "tipo": "consumo"}, "VAL", [cm], um2={1: False})
        self.assertEqual((payload[0]["Comprobante_CantidadUM1"], payload[0]["Comprobante_CantidadUM2"]), (-0.07, 0.0))
        self.assertTrue(verify_evidence([evidence(quantity=-0.07, quantity_um2=0)], payload))
        with self.assertRaises(ValueError):
            verify_evidence([evidence(quantity=-0.07, quantity_um2=-0.07)], payload)
        _origin, unknown = movement_payload({"id": 12, "tipo": "consumo"}, "VAL", [item()], um2={})
        self.assertEqual(unknown[0]["Comprobante_CantidadUM2"], -2.0)

    def test_wrong_sign_second_unit_or_multiple_headers_are_not_success(self):
        _origin, payload = movement_payload({"id": 12, "tipo": "consumo"}, "VAL", [item()])
        for rows in ([evidence(quantity=2)], [evidence(quantity_um2=-1)],
                     [evidence(), evidence(remote_document_id=99, remote_line_id=10)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                verify_evidence(rows, payload)


@override_settings(BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=True)
class RepuestosMovementRetryTests(SimpleTestCase):
    def _run(self, operation, *, client, lookup, reversal=None):
        def query(sql, *args, **kwargs):
            if "production_component_guards" in sql:
                return {"existe": False}
            if "id<>%s" in sql:
                return []
            if "origen_operacion_id=%s" in sql:
                return reversal
            if "FOR UPDATE" in sql:
                return operation if kwargs.get("one") else [operation]
            return None

        def save(row, state, response, error=None):
            operation["estado"] = state
            operation["response_payload"] = deepcopy(response)
            operation["last_error"] = error

        with patch("service.repuestos_movimientos.stock_lock", side_effect=lambda: nullcontext()), \
             patch("service.repuestos_movimientos.transaction.atomic", side_effect=lambda: nullcontext()), \
             patch("service.repuestos_movimientos.query", side_effect=query), \
             patch("service.repuestos_movimientos.save_operation", side_effect=save), \
             patch("service.repuestos_movimientos.lookup_repuestos_stock_document", side_effect=lookup), \
             patch("service.repuestos_movimientos.production_reservations", return_value={}), \
             patch("service.repuestos_movimientos.fetch_stock", return_value=[
                 {"articleCode": "1501001", "partida": "", "availableQuantity": 10, "realQuantity": 10}
             ]), patch("service.repuestos_movimientos.publish_stock"):
            process_operation(operation["id"], client=client)

    def test_timeout_is_saved_and_following_pass_only_verifies_without_resending(self):
        operation = {"id": 12, "tipo": "consumo", "estado": "pending", "response_payload": {},
                     "request_payload": {"items": [item()]}}
        client = Mock()
        client.ingresar_lista_comprobantes_stock_json.side_effect = TimeoutError("Resultado incierto")
        self._run(operation, client=client, lookup=lambda *args, **kwargs: [])
        self.assertEqual(operation["estado"], "failed_review")
        self.assertEqual(operation["response_payload"]["documents"]["VAL"]["status"], "uncertain")
        self._run(operation, client=client, lookup=lambda *args, **kwargs: [])
        self.assertEqual(client.ingresar_lista_comprobantes_stock_json.call_count, 1)
        self.assertEqual(operation["estado"], "failed_review")

    def test_pending_reversal_verifies_uncertain_salida_without_new_deposit_emissions(self):
        origin, payload = movement_payload({"id": 12, "tipo": "consumo"}, "SAR", [item("SAR")])
        operation = {"id": 12, "tipo": "consumo", "estado": "failed_review",
                     "response_payload": {"documents": {"SAR": {
                         "status": "uncertain", "origin": origin, "payload": payload, "items": [item("SAR")],
                     }}}, "request_payload": {"items": [item("SAR"), item("VAL")]}}
        client = Mock()
        self._run(operation, client=client, lookup=lambda *args, **kwargs: [], reversal={"id": 13})
        client.ingresar_lista_comprobantes_stock_json.assert_not_called()


@override_settings(BEJERMAN_REPUESTOS_CAUSA_CONTEO="DS", BEJERMAN_REPUESTOS_CAUSA_EMISION="REP")
class RepuestosAjusteConteoTests(SimpleTestCase):
    def test_ajustes_por_conteo_usan_entrada_o_salida_con_causa_ds(self):
        _, entrada = movement_payload({"id": 40, "tipo": "ajuste_entrada"}, "VAL", [item()])
        _, salida = movement_payload({"id": 41, "tipo": "ajuste_salida"}, "VAL", [item()])
        _, consumo = movement_payload({"id": 42, "tipo": "consumo"}, "VAL", [item()])
        self.assertEqual((entrada[0]["Comprobante_Tipo"], entrada[0]["Comprobante_CantidadUM1"]), ("ENT", 2.0))
        self.assertEqual((salida[0]["Comprobante_Tipo"], salida[0]["Comprobante_CantidadUM1"]), ("SAL", -2.0))
        self.assertEqual(entrada[0][CAUSA_KEY], "DS")
        self.assertEqual(consumo[0][CAUSA_KEY], "REP")
        self.assertEqual(entrada[0]["Comprobante_IdOrigen"], "NEXORA-REP-40-ENT-VAL")
        self.assertEqual(CAUSA_KEY, "Comprobante_CausaEmisión")
        self.assertNotIn("Comprobante_CodigoCausaEmision", entrada[0])

    def test_evidencia_con_otra_causa_no_confirma(self):
        _, payload = movement_payload({"id": 12, "tipo": "consumo"}, "VAL", [item()])
        self.assertTrue(verify_evidence([evidence(cause="REP")], payload))
        self.assertTrue(verify_evidence([evidence(cause="")], payload))
        with self.assertRaisesMessage(ValueError, "otra causa"):
            verify_evidence([evidence(cause="DS")], payload)

    def _run(self, operation, factor="1"):
        def query(sql, *args, **kwargs):
            if "production_component_guards" in sql:
                return {"existe": False}
            if "bejerman_factor_conversion" in sql:
                return [{"id": 1, "bejerman_codigo": "1501001", "bejerman_factor_conversion": factor}]
            if "FOR UPDATE" in sql:
                return operation if kwargs.get("one") else [operation]
            return [] if "id<>%s" in sql else None

        def save(row, state, response, error=None):
            operation.update(estado=state, response_payload=deepcopy(response), last_error=error)

        client = Mock()
        client.ingresar_lista_comprobantes_stock_json.side_effect = TimeoutError("Resultado incierto")
        with patch("service.repuestos_movimientos.stock_lock", side_effect=lambda: nullcontext()), \
             patch("service.repuestos_movimientos.transaction.atomic", side_effect=lambda: nullcontext()), \
             patch("service.repuestos_movimientos.query", side_effect=query), \
             patch("service.repuestos_movimientos.save_operation", side_effect=save), \
             patch("service.repuestos_movimientos.lookup_repuestos_stock_document", return_value=[]), \
             patch("service.repuestos_movimientos.fetch_stock", return_value=[
                 {"articleCode": "1501001", "partida": "", "availableQuantity": 10, "realQuantity": 10}
             ]), patch("service.repuestos_movimientos.publish_stock"):
            process_operation(operation["id"], client=client)
        return client

    @override_settings(BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=False, BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED=True)
    def test_interruptor_de_conteos_es_independiente_de_los_consumos(self):
        ajuste = {"id": 50, "tipo": "ajuste_entrada", "estado": "pending", "response_payload": {},
                  "request_payload": {"items": [item()]}}
        client = self._run(ajuste)
        self.assertEqual(client.ingresar_lista_comprobantes_stock_json.call_count, 1)
        self.assertEqual(ajuste["estado"], "failed_review")
        consumo = {"id": 51, "tipo": "consumo", "estado": "pending", "response_payload": {},
                   "request_payload": {"items": [item()]}}
        client = self._run(consumo)
        client.ingresar_lista_comprobantes_stock_json.assert_not_called()
        self.assertIn("deshabilitada", consumo["last_error"])

    @override_settings(BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED=False)
    def test_conteos_apagados_quedan_bloqueados_sin_enviar(self):
        ajuste = {"id": 52, "tipo": "ajuste_salida", "estado": "pending", "response_payload": {},
                  "request_payload": {"items": [item()]}}
        client = self._run(ajuste)
        client.ingresar_lista_comprobantes_stock_json.assert_not_called()
        self.assertEqual(ajuste["estado"], "blocked")
        self.assertIn("ajustes por conteo", ajuste["last_error"])

    @override_settings(BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED=True)
    def test_factor_de_conversion_distinto_de_uno_retiene_el_ajuste(self):
        for factor, mensaje in (("50", "factor de conversión 50"), (None, "Falta leer el factor")):
            ajuste = {"id": 53, "tipo": "ajuste_entrada", "estado": "pending", "response_payload": {},
                      "request_payload": {"items": [item()]}}
            with self.subTest(factor=factor):
                client = self._run(ajuste, factor=factor)
                client.ingresar_lista_comprobantes_stock_json.assert_not_called()
                self.assertEqual(ajuste["estado"], "blocked")
                self.assertIn(mensaje, ajuste["last_error"])
