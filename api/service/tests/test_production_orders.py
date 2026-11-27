"""Pruebas puras de recetas y comprobantes MoviVac, sin base ni SDK reales."""

from contextlib import nullcontext
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError

from service import production_orders as production


class ProductionOrderPureTests(SimpleTestCase):
    @staticmethod
    def _recipe(product_id, version_id, valve_id, power_id, quantity=1):
        product, version, valve, power, parsed_quantity = production._selection(
            {
                "producto_id": product_id,
                "version_id": version_id,
                "valvula_id": valve_id,
                "fuente_id": power_id,
                "cantidad": quantity,
            }
        )
        return {
            item["codigo"]: item
            for item in production._requirements(
                product, version, valve, power, parsed_quantity
            )
        }

    def test_receta_a220_incluye_fila_171_corregida(self):
        items = self._recipe("1101005", "100501", "101", "201", 4)

        self.assertEqual(items["1413033"]["por_unidad"], Decimal("2.5"))
        self.assertEqual(items["1413033"]["requerido"], Decimal("10.0"))
        source = next(
            row for row in production._catalog()["bom"] if row["fila_excel"] == 171
        )
        self.assertEqual(source["producto_id"], "1101005")
        self.assertEqual(source["producto_id_origen"], "1101003")

    def test_valvula_un_cuarto_sustituye_componentes_de_un_octavo(self):
        base = self._recipe("1101003", "100302", "101", "201")
        changed = self._recipe("1101003", "100302", "102", "201")

        for code in ("1411005", "1413026", "1416031"):
            self.assertEqual(
                changed[code]["por_unidad"],
                base.get(code, {}).get("por_unidad", Decimal("0")) + 1,
            )
        for code in ("1411027", "1413027", "1416017"):
            self.assertEqual(
                changed.get(code, {}).get("por_unidad", Decimal("0")),
                base[code]["por_unidad"] - 1,
            )

    def test_fuente_kisojimat_4a_sustituye_tronik(self):
        base = self._recipe("1101005", "100501", "101", "201")
        changed = self._recipe("1101005", "100501", "101", "204")

        self.assertEqual(
            changed.get("1409051", {}).get("por_unidad", Decimal("0")),
            base["1409051"]["por_unidad"] - 1,
        )
        self.assertEqual(
            changed["1409061"]["por_unidad"],
            base.get("1409061", {}).get("por_unidad", Decimal("0")) + 1,
        )

    def test_cables_armados_no_duplican_sus_insumos(self):
        items = self._recipe("1101003", "100302", "101", "201")

        expected_cables = {"1416025": "1", "1416026": "1", "1416027": "2"}
        for code, quantity in expected_cables.items():
            self.assertEqual(items[code]["por_unidad"], Decimal(quantity))
        # 1409003 figura una vez en la BOM principal. Expandir además las
        # sub-BOM de los cables sumaría consumos que este lote no debe aplicar.
        self.assertEqual(items["1409003"]["por_unidad"], Decimal("1"))

    @staticmethod
    def _snapshot(code, repuesto_id, budget="0", production_hold="0", pending="0", adjustment="0"):
        return {"componentes":[{"codigo":code,"repuesto_id":repuesto_id,
                "reservado_presupuestos":budget,"reservado_produccion":production_hold,
                "consumo_pendiente":pending,"ajuste_salida_pendiente":adjustment}]}

    def test_reserva_ajena_reduce_disponibilidad_en_ambos_sistemas(self):
        requirements = [{"codigo":"1413033","nombre":"Tira de goma",
                         "por_unidad":Decimal("2.5"),"requerido":Decimal("10")}]
        catalog = {"1413033":{"id":7,"activo":True,"tipo_articulo":"nuevo",
                   "bejerman_controla_stock":True,"bejerman_controla_partida":False,
                   "bejerman_factor_conversion":Decimal(1)}}
        remote = [{"articleCode":"1413033","partida":"","realQuantity":12,"realQuantityUM2":12,"availableQuantity":12}]
        summary = {7:{"stock_depositos":[{"deposito":"VAL","reservado_presupuestos":3,
                   "reservado_produccion":0,"consumo_pendiente":0,"ajuste_salida_pendiente":0}]}}
        with patch.object(production,"get_stock_summary",return_value=summary), \
             patch.object(production,"uncertain_stock_keys",return_value=set()), \
             patch.object(production,"_configuration_warnings",return_value=[]):
            result=production._evaluate(requirements,catalog,remote)
        self.assertFalse(result["puede_reservar"])
        self.assertEqual(result["componentes"][0]["nexora_disponible"],"9")
        self.assertEqual(result["componentes"][0]["bejerman_disponible"],"9")

    @override_settings(BEJERMAN_PRODUCTION_CAUSA="FAB")
    def test_sal_con_partidas_congela_cantidades_y_origen(self):
        req=[{"codigo":"1413028","nombre":"Filtro","repuesto_id":7,"requerido":Decimal("3.5"),
              "controla_stock":True,"controla_partida":True}]
        rows=[{"articleCode":"1413028","partida":"L2","availableQuantity":2,"realQuantity":3,"realQuantityUM2":3},
              {"articleCode":"1413028","partida":"L1","availableQuantity":2,"realQuantity":2,"realQuantityUM2":2}]
        number,payload=production._allocate_payload({"id":42},req,{"1413028":{"nombre":"Filtro"}},
                         rows,snapshot=self._snapshot("1413028",7),holds=[])
        self.assertEqual(number,"81000042")
        self.assertEqual([(r["Comprobante_ArtPartida"],Decimal(str(r["Comprobante_CantidadUM1"]))) for r in payload],
                         [("L1",Decimal("-2")),("L2",Decimal("-1.5"))])
        self.assertEqual([r["Comprobante_CantidadUM2"] for r in payload],
                         [r["Comprobante_CantidadUM1"] for r in payload])
        self.assertEqual({r["Comprobante_IdOrigen"] for r in payload},{"NEXORA-PROD-42-SAL-VAL"})
        before=production._real_stock_for_payload(payload,rows)
        self.assertEqual(before,[{"codigo":"1413028","partida":"L1","stock_real":"2","stock_real_um2":"2","cantidad_salida":"2"},
                                 {"codigo":"1413028","partida":"L2","stock_real":"3","stock_real_um2":"3","cantidad_salida":"1.5"}])

    @override_settings(BEJERMAN_PRODUCTION_CAUSA="FAB")
    def test_sal_sin_partida_usa_el_codigo_y_deposito(self):
        req=[{"codigo":"1409061","nombre":"Fuente","repuesto_id":7,"requerido":Decimal("2.5"),
              "controla_stock":True,"controla_partida":False}]
        rows=[{"articleCode":"1409061","partida":"","availableQuantity":5,"realQuantity":7,"realQuantityUM2":7}]
        _,payload=production._allocate_payload({"id":43},req,{"1409061":{"nombre":"Fuente"}},
                                               rows,snapshot=self._snapshot("1409061",7),holds=[])
        self.assertEqual(len(payload),1)
        self.assertEqual(payload[0]["Comprobante_ArtPartida"],"")
        self.assertEqual(payload[0]["Comprobante_Art_CodGen"],"1409061")
        self.assertEqual(payload[0]["Comprobante_ArtDeposito"],"VAL")
        self.assertEqual(Decimal(str(payload[0]["Comprobante_CantidadUM1"])),Decimal("-2.5"))
        self.assertEqual(production._real_stock_for_payload(payload,rows),
                         [{"codigo":"1409061","partida":"","stock_real":"7","stock_real_um2":"7","cantidad_salida":"2.5"}])

    def test_no_emite_si_falta_stock_real_previo(self):
        payload=[{"Comprobante_Art_CodGen":"A","Comprobante_ArtPartida":"L1","Comprobante_CantidadUM1":-2}]
        with self.assertRaises(ValueError):
            production._real_stock_for_payload(payload,[{"articleCode":"A","partida":"L1","availableQuantity":3}])

    def test_verifica_baja_real_en_la_partida_aunque_cambie_el_comprometido(self):
        payload=[{"Comprobante_Art_CodGen":"A","Comprobante_ArtPartida":"L1","Comprobante_CantidadUM1":-2}]
        before=production._real_stock_for_payload(payload,[{"articleCode":"A","partida":"L1","realQuantity":10,"realQuantityUM2":10,"availableQuantity":8}])
        after=production._real_stock_for_payload(payload,[{"articleCode":"A","partida":"L1","realQuantity":8,"realQuantityUM2":8,"availableQuantity":5}])
        self.assertTrue(production._real_stock_decreased(before,after))

    def test_componente_sin_segunda_unidad_espera_que_la_um2_no_baje(self):
        payload=[{"Comprobante_Art_CodGen":"1411031","Comprobante_ArtPartida":"","Comprobante_CantidadUM1":-0.13,
                  "Comprobante_CantidadUM2":0}]
        before=production._real_stock_for_payload(payload,[{"articleCode":"1411031","partida":"","realQuantity":30,"realQuantityUM2":0}])
        self.assertEqual(before[0]["cantidad_salida_um2"],"0")
        after=production._real_stock_for_payload(payload,[{"articleCode":"1411031","partida":"","realQuantity":"29.87","realQuantityUM2":0}])
        self.assertTrue(production._real_stock_decreased(before,after))

    def test_baja_de_disponible_sin_baja_real_no_confirma(self):
        payload=[{"Comprobante_Art_CodGen":"A","Comprobante_ArtPartida":"L1","Comprobante_CantidadUM1":-2}]
        before=production._real_stock_for_payload(payload,[{"articleCode":"A","partida":"L1","realQuantity":10,"realQuantityUM2":10,"availableQuantity":8}])
        after=production._real_stock_for_payload(payload,[{"articleCode":"A","partida":"L1","realQuantity":10,"realQuantityUM2":10,"availableQuantity":6}])
        self.assertFalse(production._real_stock_decreased(before,after))

    def test_stock_real_o_partida_ausente_exige_revision(self):
        payload=[{"Comprobante_Art_CodGen":"A","Comprobante_ArtPartida":"L1","Comprobante_CantidadUM1":-2}]
        for rows in ([],[{"articleCode":"A","partida":"L1","availableQuantity":6}],
                     [{"articleCode":"A","partida":"L2","realQuantity":8,"realQuantityUM2":8}]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                production._real_stock_for_payload(payload,rows)

    def test_verificacion_incierta_conserva_respuesta_y_no_descuenta_local(self):
        from service.tests.test_production_pipeline import exercise_pipeline
        exercise_pipeline(self, "sal_evidence_missing")
