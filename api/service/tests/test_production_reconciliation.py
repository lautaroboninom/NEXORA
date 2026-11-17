from contextlib import ExitStack, nullcontext
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from service import production_reconciliation as reconciliation


def documents():
    return [
        {"kind": "SAL", "state": "requiere_revision", "sent_at": "2026-11-13T00:00:00Z", "origin": "SAL-1", "document_number": "81000001",
         "request_payload": [{"Comprobante_IdOrigen": "SAL-1"}], "stock_before": [{"codigo": "C"}],
         "response_payload": {"respuesta": {"previa": True}}},
        {"kind": "ENT", "state": "requiere_revision", "sent_at": "2026-11-13T00:00:00Z", "origin": "ENT-1", "document_number": "81000001",
         "request_payload": [{"Comprobante_IdOrigen": "ENT-1"}], "stock_before": [{"codigo": "P"}],
         "response_payload": {"registrar_ficha_nexora": False, "valuacion": {"tipo": "costo_cero_provisional"}}},
    ]


class ProductionReconciliationTests(SimpleTestCase):
    def setUp(self):
        self.docs = documents()
        self.client = Mock()
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.patch("connection", SimpleNamespace(in_atomic_block=False, get_autocommit=lambda: True))
        self.patch("production_reservation_lock", lambda: nullcontext())
        self.patch("stock_lock", lambda **kwargs: nullcontext(True))
        self.patch("production_guard_owner", lambda order_id: nullcontext())
        self.guard = self.patch("require_production_guard_owner", Mock())
        self.stack.enter_context(patch.object(reconciliation.transaction, "atomic", side_effect=lambda **kw: nullcontext()))
        self.one = self.patch("_one", Mock(side_effect=[{"id": 7}, {"id": 1, "status": "requiere_revision"},
                                                      {"status": "requiere_revision"}]))
        self.rows = self.patch("_rows", Mock(side_effect=lambda *a: deepcopy(self.docs)))
        self.lookup = self.patch("lookup_repuestos_stock_document", Mock(side_effect=lambda origin, **kw: [{"origen": origin}]))
        self.patch("_verify_production_evidence", Mock(return_value=True))
        self.patch("verify_finished_document", Mock(return_value=True))
        self.patch("fetch_stock", Mock(return_value=[{"saldo": 1}]))
        self.patch("_real_stock_for_payload", Mock(return_value=[{"codigo": "C"}]))
        self.patch("finished_stock_snapshot", Mock(return_value=[{"codigo": "P"}]))
        self.sal_delta = self.patch("_real_stock_decreased", Mock(return_value=True))
        self.ent_delta = self.patch("finished_stock_increased_exactly", Mock(return_value=True))
        self.patch("_order_requirements", Mock(return_value=[{"repuesto_id": 11, "controla_stock": True}]))
        self.execute = self.patch("_execute", Mock())
        self.publish = self.patch("publish_stock", Mock())
        self.patch("get_order", Mock(return_value={"id": 1, "status": "confirmada"}))

    def patch(self, name, value):
        return self.stack.enter_context(patch.object(reconciliation, name, value))

    def run_reconcile(self, **kwargs):
        return reconciliation.reconcile_production_order(1, 7, client=self.client, reader=Mock(), **kwargs)

    def assert_no_external_send(self):
        self.client.ingresar_lista_comprobantes_stock_json.assert_not_called()

    def test_preview_verifies_both_without_writes_or_sends(self):
        result = self.run_reconcile()
        self.assertTrue(result["lecturas_coinciden"])
        self.assertFalse(result["aplicado"])
        self.assertEqual(self.lookup.call_count, 2)
        self.execute.assert_not_called()
        self.publish.assert_not_called()
        self.assert_no_external_send()

    def test_partial_evidence_does_not_write_release_or_send(self):
        self.lookup.side_effect = [[{"origen": "SAL-1"}], []]
        with patch.object(reconciliation, "verify_finished_document", return_value=False):
            with self.assertRaises(ValidationError):
                self.run_reconcile(apply=True)
        self.execute.assert_not_called()
        self.publish.assert_not_called()
        self.assert_no_external_send()

    def test_absent_or_incorrect_real_delta_does_not_release(self):
        self.ent_delta.return_value = False
        with self.assertRaises(ValidationError):
            self.run_reconcile(apply=True)
        self.execute.assert_not_called()
        self.assert_no_external_send()

    def test_prepared_never_sent_document_stays_for_manual_review(self):
        self.docs[1]["state"] = "preparado"
        with self.assertRaises(ValidationError):
            self.run_reconcile(apply=True)
        self.lookup.assert_not_called()
        self.execute.assert_not_called()
        self.assert_no_external_send()

    def test_missing_send_timestamp_stays_pending_without_external_reads(self):
        self.docs[1]["sent_at"] = None
        with self.assertRaises(ValidationError):
            self.run_reconcile(apply=True)
        self.lookup.assert_not_called()
        self.execute.assert_not_called()
        self.assert_no_external_send()

    def test_apply_persists_both_then_releases_without_sending(self):
        result = self.run_reconcile(apply=True)
        self.assertEqual(result["status"], "confirmada")
        calls = [call.args[0] for call in self.execute.call_args_list]
        self.assertEqual(sum("UPDATE production_stock_documents" in sql for sql in calls), 2)
        self.assertIn("UPDATE production_orders", calls[-2])
        self.assertIn("movivac_guard_release", calls[-1])
        self.publish.assert_called_once()
        self.assert_no_external_send()

    def test_changed_frozen_payload_never_writes_or_releases(self):
        changed = deepcopy(self.docs)
        changed[1]["origin"] = "OTHER"
        self.rows.side_effect = [deepcopy(self.docs), changed]
        with self.assertRaises(ValidationError):
            self.run_reconcile(apply=True)
        self.execute.assert_not_called()
        self.publish.assert_not_called()
        self.assert_no_external_send()

    def test_busy_stock_lock_exits_without_waiting_or_sending(self):
        with patch.object(reconciliation, "stock_lock", return_value=nullcontext(False)) as stock:
            with self.assertRaises(reconciliation.ProductionReservationBusy):
                self.run_reconcile(apply=True)
        stock.assert_called_once_with(blocking=False)
        self.lookup.assert_not_called()
        self.execute.assert_not_called()
        self.assert_no_external_send()

    def test_lost_database_lock_stops_without_writes_or_send(self):
        self.guard.side_effect = RuntimeError("Se perdió el bloqueo")
        with self.assertRaises(RuntimeError):
            self.run_reconcile(apply=True)
        self.execute.assert_not_called()
        self.assert_no_external_send()
