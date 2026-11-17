"""Pruebas del protocolo SAL/ENT con SDK y lector simulados, sin red."""
from contextlib import ExitStack, nullcontext
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError

from service import production_orders as p


def exercise_pipeline(testcase, scenario):
    order = {"id": 44, "status": "reservada", "product_code": "1101003", "quantity": 1}
    req = [{"codigo":"001-02", "nombre":"Pieza", "requerido":Decimal(2), "repuesto_id":7,
            "controla_stock":True, "controla_partida":True, "factor_conversion":Decimal(1)}]
    catalog = {"001-02":{"id":7, "bejerman_controla_stock":True, "bejerman_controla_partida":True,
                         "bejerman_factor_conversion":Decimal(1)}}
    sal = [{"Comprobante_Tipo":"SAL", "Comprobante_Numero":"81000044",
            "Comprobante_IdOrigen":"NEXORA-PROD-44-SAL-VAL", "Comprobante_Art_CodGen":"001-02",
            "Comprobante_ArtDeposito":"VAL", "Comprobante_ArtPartida":"L1",
            "Comprobante_CantidadUM1":-2, "Comprobante_CantidadUM2":-2, p.CAUSA_KEY:"FAB"}]
    sal_evidence = [{"remote_company":"SEP", "remote_branch":"1", "remote_document_id":77,
                     "remote_line_id":1, "document_type":"SAL", "document_number":"81000044",
                     "circuit":"STOCK", "origin":"NEXORA-PROD-44-SAL-VAL",
                     "article_code":"001-02", "deposit_code":"VAL", "partida":"L1",
                     "quantity":-2, "quantity_um2":-2, "cause":"FAB"}]
    ent_evidence = [{"remote_company":"SEP", "remote_branch":"1", "remote_document_id":78,
                     "remote_line_id":1, "document_type":"ENT", "document_number":"81000044",
                     "circuit":"STOCK", "origin":"NEXORA-PROD-44-ENT-VAL",
                     "article_code":"1101003", "deposit_code":"VAL", "partida":"C9-42",
                     "quantity":1, "quantity_um2":1, "cause":"FAB"}]
    before = [{"articleCode":"001-02", "partida":"L1", "realQuantity":10, "realQuantityUM2":10}]
    after_sal = [{"articleCode":"001-02", "partida":"L1", "realQuantity":8, "realQuantityUM2":8}]
    if scenario == "sal_no_delta":
        after_sal = before
    after_ent = after_sal + [{"articleCode":"1101003", "partida":"C9-42", "realQuantity":1,
                              "realQuantityUM2":1}]
    if scenario == "ent_missing_um2":
        del after_ent[-1]["realQuantityUM2"]
    lookups = [[], [], [] if scenario == "sal_evidence_missing" else sal_evidence, [], ent_evidence]
    if scenario == "ent_bad_number":
        ent_evidence[0]["document_number"] = "81000045"
    connection = MagicMock()
    connection.in_atomic_block = False
    connection.get_autocommit.return_value = True
    client = MagicMock()
    lost = {"value":False}

    def send(payload, **kwargs):
        if scenario == "lost_after_sal" and payload[0]["Comprobante_Tipo"] == "SAL":
            lost["value"] = True
        if scenario == "ent_uncertain" and payload[0]["Comprobante_Tipo"] == "ENT":
            raise RuntimeError("respuesta incierta")
        return {"Resultado":"OK"}

    def owner(_order):
        if lost["value"]:
            raise RuntimeError("conexión perdida")

    def one(sql, _params):
        if sql.startswith("SELECT * FROM production_orders"):
            return order
        if "FROM production_finished_units" in sql:
            return None
        if "SELECT status FROM production_orders" in sql:
            return {"status":"reservada"}
        if sql.lstrip().startswith("UPDATE production_stock_documents"):
            return {"id":1}
        raise AssertionError(sql)

    client.ingresar_lista_comprobantes_stock_json.side_effect = send
    with ExitStack() as stack:
        stack.enter_context(override_settings(BEJERMAN_PRODUCTION_CAUSA="FAB", BEJERMAN_PRODUCTION_ENABLED=True))
        mocks = {}
        specs = {
            "connection": connection,
            "production_reservation_lock": MagicMock(return_value=nullcontext()),
            "stock_lock": MagicMock(return_value=nullcontext(True)),
            "production_guard_owner": MagicMock(return_value=nullcontext()),
            "require_production_guard_owner": MagicMock(side_effect=owner),
            "_one": MagicMock(side_effect=one),
            "_order_requirements": MagicMock(return_value=req),
            "_catalog_by_code": MagicMock(return_value=catalog),
            "inspect_finished_product": MagicMock(side_effect=[
                {"serials":["C9-42"], "controls_lot":True, "factor_conversion":"1", "max_lot_length":26},
                ValueError("partida ocupada") if scenario == "serial_taken" else
                {"serials":["C9-42"], "controls_lot":True, "factor_conversion":"1", "max_lot_length":26}]),
            "require_unused_finished_number": MagicMock(),
            "fetch_stock": MagicMock(side_effect=[before, after_sal, after_sal, after_ent]),
            "_evaluate": MagicMock(return_value={"puede_reservar":True}),
            "_lot_holds": MagicMock(return_value=[]),
            "_allocate_payload": MagicMock(return_value=("81000044", sal)),
            "lookup_repuestos_stock_document": MagicMock(side_effect=lookups),
            "_execute": MagicMock(), "_review": MagicMock(), "publish_stock":MagicMock(),
            "get_order": MagicMock(return_value={"estado":"confirmada" if scenario == "success" else "requiere_revision"}),
        }
        for name, mock in specs.items():
            mocks[name] = stack.enter_context(patch.object(p, name, mock))
        stack.enter_context(patch.object(p.transaction, "atomic", return_value=nullcontext()))
        result = p.confirm_order(44, 3, series=["C9-42"], client=client, reader=object())

    calls = client.ingresar_lista_comprobantes_stock_json.call_args_list
    expected_count = 2 if scenario in ("success", "ent_uncertain", "ent_bad_number", "ent_missing_um2") else 1
    testcase.assertEqual(len(calls), expected_count)
    testcase.assertEqual(calls[0].args[0][0]["Comprobante_Tipo"], "SAL")
    if expected_count == 2:
        testcase.assertEqual(calls[1].args[0][0]["Comprobante_Tipo"], "ENT")
        testcase.assertEqual(calls[1].args[0][0]["Comprobante_ArtPartida"], "C9-42")
        testcase.assertEqual(calls[1].args[0][0]["Comprobante_PrecioTotalMonLocal"], 0)
        testcase.assertEqual(calls[1].args[0][0][p.CAUSA_KEY], "FAB")
    sql = [str(call.args[0]) for call in mocks["_execute"].call_args_list]
    release = [item for item in sql if "movivac_guard_release" in item]
    if scenario == "success":
        testcase.assertEqual(result["estado"], "confirmada")
        testcase.assertEqual(len(release), 1)
        mocks["_review"].assert_not_called()
        mocks["publish_stock"].assert_called_once()
    else:
        testcase.assertEqual(result["estado"], "requiere_revision")
        testcase.assertFalse(release)
        mocks["publish_stock"].assert_not_called()
        if scenario != "lost_after_sal":
            mocks["_review"].assert_called_once()
            if scenario in ("sal_evidence_missing", "sal_no_delta"):
                testcase.assertEqual(mocks["_review"].call_args.args[2]["respuesta"], {"Resultado":"OK"})
                testcase.assertFalse(any("UPDATE catalogo_repuestos" in item for item in sql))
            if scenario == "sal_no_delta":
                testcase.assertEqual(mocks["_review"].call_args.args[2]["evidencia"], sal_evidence)
        else:
            mocks["_review"].assert_not_called()  # La barrera durable permanece intacta.
    return mocks, client


class ProductionPipelineTests(SimpleTestCase):
    def test_success_requires_verified_sal_and_ent(self):
        exercise_pipeline(self, "success")

    def test_uncertain_sal_never_sends_ent(self):
        exercise_pipeline(self, "sal_evidence_missing")

    def test_unchanged_component_stock_never_sends_ent(self):
        exercise_pipeline(self, "sal_no_delta")

    def test_uncertain_ent_never_resends_sal_or_releases(self):
        exercise_pipeline(self, "ent_uncertain")

    def test_ent_wrong_document_number_requires_review(self):
        exercise_pipeline(self, "ent_bad_number")

    def test_ent_without_actual_um2_requires_review(self):
        exercise_pipeline(self, "ent_missing_um2")

    def test_connection_loss_does_not_send_ent_or_release_guard(self):
        exercise_pipeline(self, "lost_after_sal")

    def test_serial_taken_after_sal_never_sends_ent(self):
        exercise_pipeline(self, "serial_taken")



class ProductionGateTests(SimpleTestCase):
    def test_feature_is_disabled_by_default_without_enabling_parts_movements(self):
        db = MagicMock()
        db.in_atomic_block = False
        db.get_autocommit.return_value = True
        with override_settings(BEJERMAN_PRODUCTION_ENABLED=False,
                               BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=True), \
             patch.object(p,"connection",db), patch.object(p,"_client") as client:
            with self.assertRaises(ValidationError):
                p.confirm_order(44, 3, series=["C9-42"])
            client.assert_not_called()

    def test_stock_lock_conflict_returns_409_without_sending(self):
        db = MagicMock()
        db.in_atomic_block = False
        db.get_autocommit.return_value = True
        client = MagicMock()
        with override_settings(BEJERMAN_PRODUCTION_ENABLED=True), \
             patch.object(p,"connection",db), \
             patch.object(p,"production_reservation_lock",return_value=nullcontext()), \
             patch.object(p,"stock_lock",return_value=nullcontext(False)) as stock, \
             patch.object(p,"production_guard_owner",return_value=nullcontext()):
            with self.assertRaises(p.ProductionReservationBusy) as raised:
                p.confirm_order(44,3,series=["C9-42"],client=client)
            self.assertEqual(raised.exception.status_code,409)
            stock.assert_called_once_with(blocking=False)
            client.ingresar_lista_comprobantes_stock_json.assert_not_called()


class ProductionConfigurationTests(SimpleTestCase):
    def test_preflight_disabled_independently_of_general_parts_movements(self):
        with override_settings(BEJERMAN_PRODUCTION_ENABLED=False,
                               BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=True,
                               BEJERMAN_PRODUCTION_CAUSA="FAB"):
            self.assertTrue(p._configuration_warnings())
        with override_settings(BEJERMAN_PRODUCTION_ENABLED=True,
                               BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=False,
                               BEJERMAN_PRODUCTION_CAUSA="FAB"):
            self.assertFalse(p._configuration_warnings())

    def test_preflight_rejects_any_cause_other_than_fab(self):
        with override_settings(BEJERMAN_PRODUCTION_ENABLED=True, BEJERMAN_PRODUCTION_CAUSA="REP"):
            self.assertTrue(p._configuration_warnings())
