from contextlib import nullcontext
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from service import repuestos_bejerman_sync as sync
from service import repuestos_movimientos as movements


def article(code):
    return {"codigo": code, "nombre": "Repuesto", "rubro": "15", "subrubro": "1501",
            "elemento1": "", "elemento2": "", "elemento3": "", "controla_stock": "1",
            "controla_partida": "0", "factor_conversion": "1"}


class ProductionDurableWorkerTests(SimpleTestCase):
    def test_catalog_defers_held_article_and_updates_other_article(self):
        catalog = [
            {"id": 1, "codigo": "A", "nombre": "A", "bejerman_codigo": "A",
             "tipo_articulo": "nuevo", "produccion_en_revision": True},
            {"id": 2, "codigo": "B", "nombre": "B", "bejerman_codigo": "B",
             "tipo_articulo": "nuevo", "produccion_en_revision": False},
        ]
        with patch.object(sync, "query", return_value=catalog), \
             patch.object(sync.transaction, "atomic", return_value=nullcontext()), \
             patch.object(sync, "execute") as execute:
            result = sync._publish_catalog([article("A"), article("B")],
                                           [{"codigo": "1501", "nombre": "Parte"}])
        updates = [call for call in execute.call_args_list if "UPDATE catalogo_repuestos SET" in call.args[0]]
        self.assertEqual([call.args[1][-1] for call in updates], [2])
        self.assertEqual([row["codigo"] for row in result["conflictos"]], ["A"])
        self.assertEqual([row["id"] for row in result["vinculados"]], [2])

    def test_protected_uncertain_operation_is_not_overwritten_or_resent(self):
        operation = {"id": 31, "tipo": "consumo", "estado": "failed_review",
                     "request_payload": {"items": [{"repuesto_id": 1, "codigo": "A"}]},
                     "response_payload": {"documents": {"VAL": {"status": "uncertain", "origin": "X"}}}}
        client = Mock()
        with patch.object(movements, "stock_lock", return_value=nullcontext()), \
             patch.object(movements.transaction, "atomic", return_value=nullcontext()), \
             patch.object(movements, "query", side_effect=[operation, {"existe": True}]), \
             patch.object(movements, "save_operation") as save:
            movements.process_operation(31, client=client)
        save.assert_not_called()
        client.ingresar_lista_comprobantes_stock_json.assert_not_called()
        self.assertEqual(operation["response_payload"]["documents"]["VAL"]["status"], "uncertain")
