from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from unittest.mock import patch

from django.test import SimpleTestCase

from service.bejerman_remito_commercial_correction import sync_delivery_order_commercial_correction
from service.bejerman_remito_price_fix import (
    BejermanRemitoPriceFixError,
    build_bejerman_price_fix_sql,
    perform_bejerman_remito_price_fix,
    targets_from_delivery_order,
)
from service.bejerman_sdk import build_delivery_remito_comprobante, delivery_remito_config


def _order():
    return {
        "id": "do-test-cobranza", "orderNumber": "OE-00735", "companyKey": "MGBIO",
        "deliveryType": "sale", "bejermanCustomerCode": "CPAP", "commercialDeadline": "",
        "remitoNumber": "RT R 00001-00024109",
        "bejermanRemitoGroup": {"id": "group-test", "customerCode": "CPAP", "companyKey": "MGBIO"},
        "items": [{
            "id": "item-mask", "articleCode": "1202037", "quantity": 2,
            "partida": "D250291W", "unitPrice": "0", "discountPercent": "0", "priceCurrency": "ARS",
        }],
    }


def _result(targets, *, factor="1"):
    factor = Decimal(factor)
    return {
        "backupName": "NEXORA_BKP_TEST",
        "rows": [{
            "remito_number": target.remito_number, "item_id": target.item_id, "partida": target.partida,
            "verified_unit_price": str(target.unit_price * factor),
            "verified_discount_percent": str(target.discount_percent),
            "verified_line_amount": str(target.line_net + (target.line_net * (factor - 1)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)), "price_factor": str(factor),
        } for target in targets],
    }


class CommercialCorrectionSyncTests(SimpleTestCase):
    def test_precio_posterior_se_confirma_en_el_mismo_remito(self):
        before = _order()
        after = deepcopy(before)
        after["items"][0].update(unitPrice="5000", discountPercent="10")
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix", side_effect=_result) as perform:
            # Se usa una función intermedia para inspeccionar también la empresa y apply.
            perform.side_effect = lambda targets, **kwargs: _result(targets)
            metadata = sync_delivery_order_commercial_correction(before, after)
        self.assertTrue(perform.call_args.kwargs["apply"])
        self.assertEqual(perform.call_args.kwargs["company_key"], "MGBIO")
        target = perform.call_args.args[0][0]
        self.assertEqual(target.unit_price, Decimal("5000"))
        self.assertEqual(target.line_net, Decimal("9000"))
        self.assertTrue(metadata["bejermanSync"]["pricesVerified"])
        self.assertNotIn("sql", str(metadata).lower())

    def test_verifica_precio_con_iva_incluido_del_consumidor_final(self):
        before = _order()
        after = deepcopy(before)
        after["items"][0].update(unitPrice="100", discountPercent="10")
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix", side_effect=lambda targets, **kwargs: _result(targets, factor="1.21")):
            metadata = sync_delivery_order_commercial_correction(before, after)
        self.assertTrue(metadata["bejermanSync"]["verified"])

    def test_no_informa_exito_si_bejerman_devuelve_otro_precio(self):
        before = _order()
        after = deepcopy(before)
        after["items"][0]["unitPrice"] = "5000"
        def incorrect_result(targets, **kwargs):
            result = _result(targets)
            result["rows"][0]["verified_unit_price"] = "0"
            return result
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix", side_effect=incorrect_result):
            with self.assertRaisesMessage(BejermanRemitoPriceFixError, "No se pudieron confirmar"):
                sync_delivery_order_commercial_correction(before, after)

    def test_plazo_libre_solo_verifica_precio_sin_escribir_erp(self):
        before = _order()
        after = deepcopy(before)
        after["commercialDeadline"] = "30 días"
        after["items"][0]["unitPrice"] = Decimal("0.00")
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix", side_effect=lambda targets, **kwargs: _result(targets)) as perform:
            metadata = sync_delivery_order_commercial_correction(before, after)
        self.assertFalse(perform.call_args.kwargs["apply"])
        self.assertFalse(metadata["bejermanRemitoModified"])
        self.assertFalse(metadata["bejermanSync"]["deadlineSynced"])
        self.assertTrue(metadata["bejermanSync"]["deadlineChanged"])

    def test_remitos_multiples_respetan_cantidad_y_partida_asignadas(self):
        before = _order()
        before["items"][0]["quantity"] = 5
        before["remitoSetStatus"] = "complete"
        before["remitos"] = [{
            "batchId": "batch", "groupId": f"group-{index}", "status": "generated", "companyKey": "MGBIO",
            "remitoNumber": f"RT R 00001-{24108 + index:08d}",
            "allocations": [{"itemId": "item-mask", "quantity": quantity}],
        } for index, quantity in enumerate((2, 3), 1)]
        after = deepcopy(before)
        after["items"][0]["unitPrice"] = "5000"
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix", side_effect=lambda targets, **kwargs: _result(targets)) as perform:
            metadata = sync_delivery_order_commercial_correction(before, after)
        self.assertEqual([target.quantity for target in perform.call_args.args[0]], [Decimal("2"), Decimal("3")])
        self.assertEqual(metadata["bejermanSync"]["lineCount"], 2)

    def test_remitos_multiples_sin_distribucion_no_envian_sql(self):
        order = _order()
        order["remitoSetStatus"] = "complete"
        order["remitos"] = [{"status": "generated", "companyKey": "MGBIO", "remitoNumber": number} for number in ("RT R 00001-00024109", "RT R 00001-00024110")]
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix") as perform:
            with self.assertRaisesMessage(BejermanRemitoPriceFixError, "asignaciones completas"):
                sync_delivery_order_commercial_correction(order, order)
        perform.assert_not_called()

    def test_cantidad_asignada_incompleta_no_envia_sql(self):
        order = _order()
        order["remitoSetStatus"] = "complete"
        order["remitos"] = [{"status": "generated", "remitoNumber": order["remitoNumber"], "allocations": [{"itemId": "item-mask", "quantity": 1}]}]
        with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix") as perform:
            with self.assertRaisesMessage(BejermanRemitoPriceFixError, "cubren exactamente"):
                sync_delivery_order_commercial_correction(order, order)
        perform.assert_not_called()


class CommercialCorrectionSqlTests(SimpleTestCase):
    def _targets(self):
        order = _order()
        order["items"][0].update(unitPrice="5000", discountPercent="10")
        return targets_from_delivery_order(order, order["items"])

    def test_transaccion_verifica_precios_descuentos_y_totales_antes_de_confirmar(self):
        sql = build_bejerman_price_fix_sql(self._targets(), database="SBDPMGBI", apply=True)
        self.assertIn("SET XACT_ABORT ON", sql)
        self.assertLess(sql.index("BEGIN TRANSACTION"), sql.index("INTO #MatchedDocs"))
        self.assertIn("WITH (UPDLOCK, HOLDLOCK)", sql)
        # El descuento se graba como lo carga Bejerman: código D y en negativo.
        self.assertIn("sdvbda_Cod = CASE WHEN lm.discount_percent > 0 THEN N'D' ELSE NULL END", sql)
        self.assertIn("sdv_TasaBon = -lm.discount_percent", sql)
        self.assertIn("sdv_ImpBon = -ROUND", sql)
        self.assertIn("ABS(d.sdv_TasaBon - (-lm.discount_percent))", sql)
        self.assertIn("ABS(d.sdv_TasaBon) AS verified_discount_percent", sql)
        self.assertIn("SUM(line_net) AS stv_ImpNetoEmi", sql)
        self.assertIn("SUM(ROUND(line_net * vat_rate / 100.0, 2)) AS stv_Imp1Emi", sql)
        self.assertIn("sit_iva IN ('5', '6')", sql)
        self.assertIn("sdv_CFcUM1", sql)
        self.assertIn("SegRelDetV", sql)
        self.assertIn("THROW 51106", sql)
        self.assertLess(sql.index("THROW 51106"), sql.index("COMMIT TRANSACTION"))
        self.assertNotIn("UPDATE Stock", sql)
        self.assertNotIn("UPDATE MovStock", sql)
        self.assertNotIn("scv_Motivo", sql)

    def test_fallo_de_transporte_o_respuesta_parcial_no_es_exito(self):
        for rows in ([], [{"estado": "DRY_RUN"}], [{"estado": "APLICADO"}, {"estado": "APLICADO"}]):
            with self.subTest(rows=rows):
                with self.assertRaises(BejermanRemitoPriceFixError):
                    perform_bejerman_remito_price_fix(self._targets(), company_key="MGBIO", database="SBDPMGBI", executor=lambda *args, **kwargs: rows)

    def test_excepcion_de_transporte_se_traduce_a_error_del_circuito(self):
        def disconnected(*args, **kwargs):
            raise TimeoutError("corte después de enviar")
        with self.assertRaisesMessage(BejermanRemitoPriceFixError, "Revise el remito"):
            perform_bejerman_remito_price_fix(self._targets(), company_key="MGBIO", database="SBDPMGBI", executor=disconnected)

    def test_dry_run_no_crea_respaldo_ni_actualiza_si_apply_es_cero(self):
        sql = build_bejerman_price_fix_sql(self._targets(), database="SBDPMGBI", apply=False)
        self.assertIn("DECLARE @Apply bit = 0", sql)
        self.assertGreater(sql.index("SELECT SYSDATETIME() AS backup_at"), sql.index("IF @Apply = 1"))

    def test_precio_no_finito_se_rechaza_antes_del_sql(self):
        order = _order()
        order["items"][0]["unitPrice"] = "NaN"
        with self.assertRaises(BejermanRemitoPriceFixError):
            targets_from_delivery_order(order, order["items"])

    def test_redondeos_por_renglon_coinciden_con_el_constructor_sdk(self):
        for sitiva in ("1", "3", "5", "6"):
            for price, discount, expected_net in (("3.3333", "0", "9.99"), ("0.05", "10", "0.12")):
                with self.subTest(sitiva=sitiva, price=price, discount=discount):
                    order = _order()
                    order["items"] = [{
                        "id": f"item-{index}", "articleCode": f"ART-{index}", "quantity": 1,
                        "unitPrice": price, "discountPercent": discount, "priceCurrency": "ARS",
                        "articleRequiresPartida": False,
                    } for index in range(3)]
                    targets = targets_from_delivery_order(order, order["items"])
                    built = build_delivery_remito_comprobante(
                        {"groupId": "rounding-test", "issueDate": "2026-11-03", "customerCode": "TEST", "sellerCode": "TOM", "paymentTermCode": "30", "orders": [order]},
                        delivery_remito_config({"type": "RT", "operation": "MC", "deposit": "VAL", "pointOfSale": "00004"}),
                        {"Cliente_SitIVA": sitiva},
                        {f"ART-{index}": {"salesVatType": "1", "salesVatRate": 21} for index in range(3)},
                    )["comprobante"]
                    articles = [item for item in built["Comprobante_Items"] if item["Item_Tipo"] == "A"]
                    self.assertEqual([target.line_net for target in targets], [Decimal(str(item["Item_ImporteTotal"])) for item in articles])
                    self.assertEqual(sum(target.line_net for target in targets), Decimal(expected_net))
                    tax_total = sum((target.line_net * Decimal("0.21")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for target in targets)
                    self.assertEqual(sum(target.line_net for target in targets) + tax_total, Decimal(str(built["Comprobante_ImporteTotal"])))
                    before = deepcopy(order)
                    for item in before["items"]:
                        item["unitPrice"] = "0"
                    with patch("service.bejerman_remito_commercial_correction.perform_bejerman_remito_price_fix", side_effect=lambda targets, **kwargs: _result(targets, factor="1.21" if sitiva in ("3", "5", "6") else "1")):
                        result = sync_delivery_order_commercial_correction(before, order)
                    self.assertTrue(result["bejermanSync"]["pricesVerified"])
