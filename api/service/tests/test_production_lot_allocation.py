from decimal import Decimal
from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError
from service import production_orders as p


@override_settings(BEJERMAN_PRODUCTION_CAUSA="FAB")
class ProductionLotAllocationTest(SimpleTestCase):
    def setUp(self):
        self.req = [{"codigo": "A", "nombre": "Artículo", "repuesto_id": 7,
                     "requerido": Decimal("4"), "controla_stock": True, "controla_partida": True}]
        self.rows = [{"articleCode": "A", "partida": "L1", "realQuantity": 5,"realQuantityUM2":5, "availableQuantity": 5},
                     {"articleCode": "A", "partida": "L2", "realQuantity": 5,"realQuantityUM2":5, "availableQuantity": 5}]
        self.snapshot = {"componentes": [{"codigo": "A", "repuesto_id": 7,
                          "reservado_presupuestos": "0", "reservado_produccion": "0",
                          "consumo_pendiente": "0", "ajuste_salida_pendiente": "0"}]}
        self.catalog = {"A": {"nombre": "Artículo"}}

    def held(self, category, part, amount):
        fields = {"presupuesto": "reservado_presupuestos", "produccion": "reservado_produccion",
                  "consumo": "consumo_pendiente", "ajuste": "ajuste_salida_pendiente"}
        component = self.snapshot["componentes"][0]
        field = fields[category]
        component[field] = str(Decimal(component[field]) + Decimal(str(amount)))
        return {"repuesto_id": 7, "clase": category, "partida": part, "cantidad": Decimal(str(amount))}

    def allocate(self, holds):
        return p._allocate_payload({"id": 42}, self.req, self.catalog, self.rows,
                                   snapshot=self.snapshot, holds=holds)[1]

    def test_quote_and_pending_reserve_their_exact_lots(self):
        holds = [self.held("presupuesto", "L1", 3), self.held("consumo", "L1", 1),
                 self.held("ajuste", "L2", 1)]
        lines = self.allocate(holds)
        self.assertEqual([(r["Comprobante_ArtPartida"], r["Comprobante_CantidadUM1"]) for r in lines],
                         [("L1", -1), ("L2", -3)])
        self.assertTrue(all(r[p.CAUSA_KEY] == "FAB" for r in lines))

    def test_unassigned_reservation_remains_available_after_allocation(self):
        holds = [self.held("produccion", "", 3), self.held("presupuesto", "L1", 2)]
        lines = self.allocate(holds)
        self.assertEqual(sum(-r["Comprobante_CantidadUM1"] for r in lines), 4)
        self.assertEqual(lines[0]["Comprobante_ArtPartida"], "L1")
        self.assertEqual(lines[0]["Comprobante_CantidadUM1"], -3)

    def test_insufficient_total_after_unassigned_holds_fails_closed(self):
        holds = [self.held("produccion", "", 4), self.held("presupuesto", "L1", 3)]
        with self.assertRaises(ValidationError):
            self.allocate(holds)

    def test_unknown_or_overcommitted_lot_fails_closed(self):
        for part, amount in [("AUSENTE", 1), ("L1", 6)]:
            with self.subTest(part=part):
                self.setUp()
                with self.assertRaises(ValidationError):
                    self.allocate([self.held("presupuesto", part, amount)])

    def test_disagreeing_snapshot_fails_closed(self):
        self.snapshot["componentes"][0]["reservado_presupuestos"] = "2"
        with self.assertRaises(ValidationError):
            self.allocate([])

    def test_duplicate_normalized_article_fails_closed(self):
        self.req.append({**self.req[0], "codigo": " a "})
        with self.assertRaises(ValidationError):
            self.allocate([])

    def test_negative_lot_fails_closed(self):
        self.rows[0]["availableQuantity"] = -1
        with self.assertRaises(ValidationError):
            self.allocate([])

    def test_stock_without_lots_still_protects_holds(self):
        self.req[0]["controla_partida"] = False
        self.rows = [{"articleCode": "A", "partida": "", "realQuantity": 10,"realQuantityUM2":10, "availableQuantity": 10}]
        lines = self.allocate([self.held("produccion", "", 6)])
        self.assertEqual(lines[0]["Comprobante_CantidadUM1"], -4)


class ProductionDocumentEvidenceTest(SimpleTestCase):
    def payload(self):
        return [{"Comprobante_Tipo": "SAL", "Comprobante_IdOrigen": "NEXORA-PROD-1-SAL-VAL",
                 "Comprobante_Art_CodGen": "001-02", "Comprobante_ArtDeposito": "VAL",
                 "Comprobante_ArtPartida": "LOTE-A", "Comprobante_CantidadUM1": -2,
                 "Comprobante_CantidadUM2": -2, p.CAUSA_KEY: "FAB"}]

    def evidence(self):
        return {"remote_company": "SEP", "remote_branch": "1", "remote_document_id": 77,
                "remote_line_id": 1, "document_type": "SAL", "circuit": "STOCK",
                "origin": "NEXORA-PROD-1-SAL-VAL", "article_code": "001-02",
                "deposit_code": "VAL", "partida": "LOTE-A", "quantity": -2,
                "quantity_um2": -2, "cause": "FAB"}

    def test_exact_evidence_is_required(self):
        self.assertTrue(p.verify_evidence([self.evidence()], self.payload()))
        self.assertFalse(p.verify_evidence([], self.payload()))
        for field, value in [("origin", "otro"), ("document_type", "ENT"),
                             ("circuit", "VENTAS"), ("article_code", "1-02"),
                             ("deposit_code", "SAR"), ("partida", "LOTE-B"),
                             ("quantity", -1), ("quantity_um2", -1), ("cause", "REP"),
                             ("remote_line_id", None)]:
            with self.subTest(field=field):
                row = {**self.evidence(), field: value}
                with self.assertRaises(ValueError):
                    p.verify_evidence([row], self.payload())

    def test_duplicate_or_mixed_document_evidence_fails(self):
        first = self.evidence()
        with self.assertRaises(ValueError):
            p.verify_evidence([first, dict(first)], self.payload())
        with self.assertRaises(ValueError):
            p.verify_evidence([first, {**first, "remote_document_id": 78, "remote_line_id": 2}], self.payload())

    def test_production_requires_recorded_fab_cause(self):
        self.assertTrue(p._verify_production_evidence([self.evidence()], self.payload()))
        self.assertFalse(p._verify_production_evidence([], self.payload()))
        for cause in ("", None, "REP"):
            with self.subTest(cause=cause), self.assertRaises(ValueError):
                p._verify_production_evidence([{**self.evidence(), "cause": cause}], self.payload())


class ProductionLotPreflightTest(SimpleTestCase):
    def test_preflight_rejects_lot_overcommit_even_when_total_is_sufficient(self):
        from unittest.mock import patch
        req = [{"codigo":"A","nombre":"A","por_unidad":Decimal(1),"requerido":Decimal(1)}]
        catalog = {"A":{"id":7,"bejerman_controla_stock":True,"bejerman_controla_partida":True}}
        rows = [{"articleCode":"A","partida":"L1","realQuantity":5,"realQuantityUM2":5,"availableQuantity":5},
                {"articleCode":"A","partida":"L2","realQuantity":20,"realQuantityUM2":20,"availableQuantity":20}]
        snapshot = {"puede_reservar":True,"avisos":[],"componentes":[{"codigo":"A","repuesto_id":7,
                    "reservado_presupuestos":"6","reservado_produccion":"0",
                    "consumo_pendiente":"0","ajuste_salida_pendiente":"0"}]}
        holds = [{"repuesto_id":7,"clase":"presupuesto","partida":"L1","cantidad":6}]
        with patch.object(p,"_lot_holds",return_value=holds):
            result = p._check_lot_availability(req,catalog,rows,snapshot)
        self.assertFalse(result["puede_reservar"])
        self.assertEqual(len(result["avisos"]),1)
        self.assertIn("L1",result["avisos"][0])

    def test_preflight_without_snapshot_capacity_does_not_read_lots(self):
        from unittest.mock import patch
        with patch.object(p,"_lot_holds") as reader:
            snapshot={"puede_reservar":False,"avisos":["Stock insuficiente"]}
            self.assertIs(p._check_lot_availability([],{},[],snapshot),snapshot)
            reader.assert_not_called()


class ProductionTransactionGuardTest(SimpleTestCase):
    def test_http_confirmation_is_not_wrapped_in_request_transaction(self):
        from service.views.production_views import ProductionOrderConfirmView
        view = ProductionOrderConfirmView.as_view()
        self.assertIn("default", view._non_atomic_requests)

    def test_outer_transaction_is_rejected_before_client_use(self):
        from unittest.mock import MagicMock, patch
        client = MagicMock()
        with patch.object(p, "connection") as connection:
            connection.in_atomic_block = True
            with self.assertRaises(ValidationError):
                p.confirm_order(1, 1, client=client)
        client.ingresar_lista_comprobantes_stock_json.assert_not_called()

    def test_disabled_autocommit_is_rejected_before_client_use(self):
        from unittest.mock import MagicMock, patch
        client = MagicMock()
        with patch.object(p, "connection") as connection:
            connection.in_atomic_block = False
            connection.get_autocommit.return_value = False
            with self.assertRaises(ValidationError):
                p.confirm_order(1, 1, client=client)
        client.ingresar_lista_comprobantes_stock_json.assert_not_called()


class ProductionRealStockProofTest(SimpleTestCase):
    def setUp(self):
        self.payload = [{"Comprobante_Art_CodGen":"001-02","Comprobante_ArtPartida":"L1",
                         "Comprobante_CantidadUM1":-2}]

    def snapshot(self, real, available=9, part="L1"):
        rows=[{"articleCode":"001-02","partida":part,
               "realQuantity":real,"realQuantityUM2":real,"availableQuantity":available}]
        return p._real_stock_for_payload(self.payload,rows)

    def test_confirms_only_when_real_quantity_drops_by_required_amount(self):
        before=self.snapshot(10,8)
        self.assertTrue(p._real_stock_decreased(before,self.snapshot(8,5)))
        self.assertFalse(p._real_stock_decreased(before,self.snapshot(10,6)))
        self.assertFalse(p._real_stock_decreased(before,self.snapshot(9,6)))

    def test_absent_or_invalid_real_and_other_lot_are_not_proof(self):
        for rows in ([], [{"articleCode":"001-02","partida":"L1","realQuantity":None,"realQuantityUM2":None}],
                     [{"articleCode":"001-02","partida":"L1","realQuantity":-1,"realQuantityUM2":-1}],
                     [{"articleCode":"001-02","partida":"L2","realQuantity":8,"realQuantityUM2":8}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                p._real_stock_for_payload(self.payload,rows)

    def test_duplicate_stock_rows_for_same_lot_require_review(self):
        rows=[{"articleCode":"001-02","partida":"L1","realQuantity":5,"realQuantityUM2":5},
              {"articleCode":"001-02","partida":"L1","realQuantity":5,"realQuantityUM2":5}]
        with self.assertRaises(ValueError):
            p._real_stock_for_payload(self.payload,rows)



class ProductionConfirmStockProofTest(SimpleTestCase):
    def test_exact_document_without_real_stock_decrease_stays_in_review(self):
        from service.tests.test_production_pipeline import exercise_pipeline
        exercise_pipeline(self, "sal_no_delta")
