from contextlib import nullcontext
from decimal import Decimal
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase, override_settings
from service import production_orders as p


@override_settings(BEJERMAN_PRODUCTION_CAUSA="FAB", BEJERMAN_PRODUCTION_ENABLED=True)
class ProductionStagingReview(SimpleTestCase):
    def test_allocation_includes_cause_and_excludes_uncontrolled_items(self):
        rows = [{"articleCode":"A","partida":"L1","realQuantity":5,"availableQuantity":4}]
        requirements = [
            {"codigo":"A","nombre":"A","repuesto_id":7,"requerido":Decimal("3"),
             "controla_stock":True,"controla_partida":True},
            {"codigo":"B","nombre":"B","repuesto_id":8,"requerido":Decimal("2"),
             "controla_stock":False,"controla_partida":False},
        ]
        snapshot = {"componentes":[{"codigo":"A","repuesto_id":7,"reservado_presupuestos":"0",
                    "reservado_produccion":"0","consumo_pendiente":"0","ajuste_salida_pendiente":"0"}]}
        number, lines = p._allocate_payload({"id":42}, requirements, {"A":{"nombre":"A"}},
                                             rows, snapshot=snapshot, holds=[])
        self.assertEqual(number,"81000042")
        self.assertEqual(len(lines),1)
        self.assertEqual(lines[0][p.CAUSA_KEY],"FAB")
        self.assertEqual(lines[0]["Comprobante_ArtPartida"],"L1")
        self.assertEqual(lines[0]["Comprobante_CantidadUM1"],-3)
        self.assertEqual(lines[0]["Comprobante_CantidadUM2"],-3)

    def test_reservations_and_pending_reduce_val_availability(self):
        req=[{"codigo":"A","nombre":"A","por_unidad":Decimal(1),"requerido":Decimal(4)}]
        cat={"A":{"id":7,"activo":True,"tipo_articulo":"nuevo","bejerman_controla_stock":True,
                  "bejerman_controla_partida":False,"bejerman_factor_conversion":Decimal(1)}}
        remote=[{"articleCode":"A","partida":"","realQuantity":10,"availableQuantity":10}]
        summary={7:{"stock_depositos":[{"deposito":"VAL","reservado_presupuestos":3,
                 "reservado_produccion":2,"consumo_pendiente":1,"ajuste_salida_pendiente":1}]}}
        with patch.object(p,"get_stock_summary",return_value=summary), patch.object(p,"uncertain_stock_keys",return_value=set()):
            result=p._evaluate(req,cat,remote)
        self.assertFalse(result["puede_reservar"])
        self.assertEqual(result["componentes"][0]["disponible_final"],"3")

    def test_absent_evidence_never_confirms_and_preserves_response(self):
        from service.tests.test_production_pipeline import exercise_pipeline
        exercise_pipeline(self, "sal_evidence_missing")
