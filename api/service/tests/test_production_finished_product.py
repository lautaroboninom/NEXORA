from copy import deepcopy

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from service.production_finished_product import (
    prepare_finished_entry, validate_finished_units, verify_finished_document,
)
from service.repuestos_movimientos import CAUSA_KEY


class FinishedProductPreparationTests(SimpleTestCase):
    def draft(self, **overrides):
        values = dict(order_id=21, product_code="1101003", quantity=2,
                      serials=[" C9-1406 ", "C9-1407"], controls_lot=True,
                      factor_conversion="1", max_lot_length=80,
                      document_number="81000021")
        values.update(overrides)
        return prepare_finished_entry(**values)

    def test_entries_keep_physical_serials_and_fab_cause(self):
        result = self.draft()
        rows = result["renglones"]
        self.assertEqual([row["Comprobante_ArtPartida"] for row in rows], ["C9-1406", "C9-1407"])
        self.assertEqual({row["Comprobante_Art_CodGen"] for row in rows}, {"1101003"})
        self.assertEqual({row["Comprobante_Tipo"] for row in rows}, {"ENT"})
        self.assertEqual({row["Comprobante_ArtDeposito"] for row in rows}, {"VAL"})
        self.assertEqual(CAUSA_KEY, "Comprobante_CausaEmisión")
        self.assertEqual({row[CAUSA_KEY] for row in rows}, {"FAB"})
        self.assertEqual({row["Comprobante_CantidadUM1"] for row in rows}, {1})
        self.assertEqual({row["Comprobante_CantidadUM2"] for row in rows}, {1})
        self.assertEqual({row["Comprobante_IdOrigen"] for row in rows}, {"NEXORA-PROD-21-ENT-VAL"})

    def test_zero_cost_is_explicitly_provisional_and_no_device_record_is_requested(self):
        result = self.draft()
        self.assertTrue(all(row["Comprobante_PrecioTotalMonLocal"] == 0 for row in result["renglones"]))
        self.assertEqual(result["valuacion"], {
            "tipo": "costo_cero_provisional", "costo_unitario_moneda_local": "0.00",
            "motivo": "pendiente_calculo_costo_real_componentes",
        })
        self.assertFalse(result["registrar_ficha_nexora"])

    def test_nonzero_cost_cannot_be_silently_used(self):
        with self.assertRaises(TypeError):
            self.draft(unit_cost="100")

    def test_serials_are_manual_unique_and_keep_leading_zeroes(self):
        self.assertEqual(validate_finished_units("1101005", 1, [" 001-X "], controls_lot=True,
                                                 max_lot_length=80), ["001-X"])
        for invalid in (["001-X", "001 X"], ["X", ""], [123, "X"], ["X"]):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                validate_finished_units("1101005", 2, invalid, controls_lot=True, max_lot_length=80)

    def test_unknown_lot_control_and_length_rejected(self):
        for controls, length in ((None, 80), (True, None), (False, 80), (True, True)):
            with self.subTest(controls=controls, length=length), self.assertRaises(ValidationError):
                self.draft(controls_lot=controls, max_lot_length=length)

    def test_lot_length_comes_from_remote_master(self):
        with self.assertRaises(ValidationError):
            self.draft(max_lot_length=5)

    def test_unknown_or_nonunit_conversion_factor_is_rejected(self):
        for factor in (None, 0, "2", "NaN"):
            with self.subTest(factor=factor), self.assertRaises(ValidationError):
                self.draft(factor_conversion=factor)

    def test_plate_is_not_admitted_as_finished_equipment(self):
        with self.assertRaises(ValidationError):
            self.draft(product_code="1416018")

    def test_missing_or_invalid_document_number_rejected(self):
        for number in ("", "12", "1234567X", "123456789"):
            with self.subTest(number=number), self.assertRaises(ValidationError):
                self.draft(document_number=number)

    def test_evidence_requires_matching_document_and_fab_cause(self):
        payload = self.draft(quantity=1, serials=["C9-1406"])["renglones"]
        evidence = [{"remote_company": "SEP", "remote_branch": "1", "remote_document_id": 4,
                     "remote_line_id": 7, "document_type": "ENT", "circuit": "STOCK",
                     "origin": "NEXORA-PROD-21-ENT-VAL", "document_number": "81000021", "article_code": "1101003",
                     "deposit_code": "VAL", "partida": "C9-1406", "quantity": "1",
                     "quantity_um2": "1", "cause": "FAB"}]
        self.assertTrue(verify_finished_document(evidence, payload))
        for field, value in (("cause", ""), ("partida", "OTHER"), ("quantity_um2", "2"),
                             ("origin", "OTHER"), ("deposit_code", "SAR"), ("document_number", "81000022")):
            altered = deepcopy(evidence)
            altered[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_finished_document(altered, payload)


class FinishedMasterAndStockTests(SimpleTestCase):
    def reader(self, previous=(), historical=(), *, factor="1", length="26"):
        from unittest.mock import MagicMock
        return MagicMock(side_effect=[
            [{"codigo":"1101003", "elemento1":"", "elemento2":"", "elemento3":"",
              "controla_stock":"True", "controla_partida":"True", "factor_conversion":factor}],
            [{"longitud":length, "tipo":"varchar"}],
            list(previous),
            list(historical),
        ])

    def test_master_checks_exact_article_and_preserves_physical_serial(self):
        from service.production_finished_product import inspect_finished_product
        reader = self.reader()
        value = inspect_finished_product("1101003", 1, [" 00-A1 "], reader=reader)
        self.assertEqual(value["serials"], ["00-A1"])
        self.assertEqual(value["max_lot_length"], 26)
        self.assertEqual(reader.call_count, 4)

    def test_any_historical_serial_for_same_article_blocks(self):
        from service.production_finished_product import inspect_finished_product
        for previous, historical in (([{"partida":"00-A1"}], []), ([], [{"partida":"00 A1"}])):
            with self.subTest(previous=previous, historical=historical), self.assertRaises(ValidationError):
                inspect_finished_product("1101003", 1, ["00-A1"], reader=self.reader(previous, historical))

    def test_incomplete_history_blocks_before_any_send(self):
        from service.production_finished_product import inspect_finished_product
        from unittest.mock import MagicMock
        reader = MagicMock(side_effect=[
            [{"codigo":"1101003", "elemento1":"", "elemento2":"", "elemento3":"",
              "controla_stock":"True", "controla_partida":"True", "factor_conversion":"1"}],
            [{"longitud":"26", "tipo":"varchar"}], [], None])
        with self.assertRaises(ValidationError):
            inspect_finished_product("1101003", 1, ["00-A1"], reader=reader)

    def test_finished_stock_requires_real_um2_and_exact_increment(self):
        from service.production_finished_product import (finished_stock_snapshot,
                                                           finished_stock_increased_exactly)
        payload = self.draft_payload()
        before = finished_stock_snapshot(payload, [], allow_absent=True)
        after = finished_stock_snapshot(payload, [{"articleCode":"1101003", "partida":"C9-42",
                                                   "realQuantity":"1", "realQuantityUM2":"1"}])
        self.assertTrue(finished_stock_increased_exactly(before, after))
        after[0]["stock_real_um2"] = "2"
        self.assertFalse(finished_stock_increased_exactly(before, after))
        with self.assertRaises(ValueError):
            finished_stock_snapshot(payload, [{"articleCode":"1101003", "partida":"C9-42",
                                               "realQuantity":"1"}])

    def draft_payload(self):
        return prepare_finished_entry(44,"1101003",1,["C9-42"],controls_lot=True,
                                      factor_conversion="1",max_lot_length=26,
                                      document_number="81000044")["renglones"]
