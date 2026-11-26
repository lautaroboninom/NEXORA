import json
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from django.test import SimpleTestCase, override_settings
from requests import Response

from service import bejerman_catalog_cache
from service.bejerman_alquiler_altas import RentalAltaLookupError
from service.bejerman_ris import (
    BejermanRisError, _apply_bejerman_article_descriptions,
    _build_service_ingress_request, _emit_payload_to_bejerman,
    _register_payload_to_bejerman,
)
from service.bejerman_sdk import (
    BejermanSDKClient, BejermanSdkResponseError, BejermanSdkUnavailable,
    _json_param, build_exact_article_description_map, build_service_ingress_comprobante,
)
from service.tests.test_bejerman_remito_contracts import (
    CUSTOMER_FIELDS, BejermanStockSemanticsClient, FakeRemitoContractClient, _payload,
)


def catalog(description="Concentrador de oxígeno Longfian JAY-5", code="1115001"):
    return {"Resultado": "OK", "DatosJSON": json.dumps([
        {"Articulo_Codigo": code, "Articulo_Descripcion": description},
    ], ensure_ascii=False)}


def rda_payload():
    payload = _payload()
    payload["documentProfile"].update(type="RDA", key="rda", operation="ALQ")
    payload["equipment"]["articleCode"] = "1115001"
    payload["equipment"]["mappedArticleName"] = "Texto local anterior"
    return payload


@override_settings(BEJERMAN_RIS_NEGATIVE_SDK_QUANTITY_TYPES="RD,RDN,RDA")
class RdaMasterDescriptionTests(SimpleTestCase):
    def test_fresh_master_ignores_cached_description(self):
        client = Mock()
        client.list_articulos.return_value = catalog()
        with patch.object(bejerman_catalog_cache, "article_descriptions", return_value={"1115001": "Viejo"}) as cached:
            resolved = _apply_bejerman_article_descriptions(rda_payload(), client)
        cached.assert_not_called()
        client.list_articulos.assert_called_once_with([], 5000)
        self.assertEqual(resolved["equipment"]["bejermanMasterDescription"], "Concentrador de oxígeno Longfian JAY-5")

    def test_rental_return_keeps_nexora_model_when_article_master_was_renamed(self):
        client = Mock()
        client.list_articulos.return_value = catalog(
            "Concentrador de oxígeno Longfian JAY-5AW",
            code="1115005",
        )
        payload = rda_payload()
        payload["equipment"].update(
            articleCode="1115005",
            rentalReturnDescription="Concentrador de oxígeno Longfian JAY-5Q",
        )

        resolved = _apply_bejerman_article_descriptions(payload, client)

        self.assertEqual(
            resolved["equipment"]["mappedArticleName"],
            "Concentrador de oxígeno Longfian JAY-5Q",
        )
        self.assertEqual(
            resolved["equipment"]["bejermanMasterDescription"],
            "Concentrador de oxígeno Longfian JAY-5Q",
        )

    def test_preserves_characters_through_builder_json_and_soap_utf8(self):
        for description in ("  Oxígeno  pediátrico ñ & <equipo>  ", "Equipo\u00a0niño – portátil"):
            with self.subTest(description=description):
                fake = Mock()
                fake.list_articulos.return_value = catalog(description)
                payload = _apply_bejerman_article_descriptions(rda_payload(), fake)
                built = build_service_ingress_comprobante(payload, CUSTOMER_FIELDS)
                article = next(i for i in built["comprobante"]["Comprobante_Items"] if i["Item_Tipo"] == "A")
                self.assertEqual(article["Item_DescripArticulo"], description)
                client = BejermanSDKClient(bejerman_company="SEP")
                client.token = "TOKEN_TEST"
                client.endpoint_url = "https://bejerman.invalid/sdk"
                response = Response()
                response.status_code = 200
                response.encoding = "utf-8"
                response._content = b"<Envelope><Resultado>OK</Resultado></Envelope>"
                with patch.object(client._http, "post", return_value=response) as post:
                    client._execute_once("VENTAS", "IngresarComprobanteJSON", params_json=[_json_param(built["comprobante"])])
                body = post.call_args.kwargs["data"]
                self.assertIsInstance(body, bytes)
                self.assertIn("utf-8", post.call_args.kwargs["headers"]["Content-Type"])
                root = ET.fromstring(body)
                data = next(node.text for node in root.iter() if node.tag.endswith("ParametrosJson"))
                transmitted = json.loads(json.loads(data)[0])
                actual = next(i for i in transmitted["Comprobante_Items"] if i["Item_Tipo"] == "A")
                self.assertEqual(actual["Item_DescripArticulo"].encode("utf-8"), description.encode("utf-8"))
                client.close()

    def test_missing_empty_ambiguous_or_unrepresentable_master_is_rejected(self):
        cases = [catalog(code="999"), catalog(" "), catalog("A" * 51), catalog("Oxígeno \ufffd"), catalog("oxi\u0301geno")]
        conflicting = catalog()
        records = json.loads(conflicting["DatosJSON"])
        records.append({"Articulo_Codigo": "1115001", "Articulo_Descripcion": "Otro texto"})
        conflicting["DatosJSON"] = json.dumps(records)
        cases.append(conflicting)
        for response in cases:
            with self.subTest(response=response):
                with self.assertRaises(BejermanSdkResponseError):
                    build_exact_article_description_map(response, ["1115001"])

    def test_catalog_failure_stops_before_emission_or_stock_writes(self):
        fake = FakeRemitoContractClient()
        with patch.object(fake, "list_articulos", side_effect=BejermanSdkUnavailable("Sin respuesta")), \
             patch("service.bejerman_ris.BejermanSDKClient", return_value=fake):
            with self.assertRaisesRegex(BejermanRisError, "descripción exacta"):
                _emit_payload_to_bejerman(rda_payload())
        self.assertEqual(fake.comprobantes, [])
        self.assertEqual(fake.stock_comprobantes, [])

    def test_batch_preserves_each_master_description(self):
        payload = rda_payload()
        payload["equipments"] = [payload["equipment"], {**payload["equipment"], "articleCode": "1115003", "serial": "OTRO"}]
        fake = FakeRemitoContractClient()
        resolved = _apply_bejerman_article_descriptions(payload, fake)
        self.assertEqual([i["bejermanMasterDescription"] for i in resolved["equipments"]],
                         ["Concentrador de oxígeno", "Concentrador de oxígeno Longfian JAY-5"])

    def test_last_guard_rejects_modified_item_description(self):
        fake = Mock()
        fake.list_articulos.return_value = catalog()
        payload = _apply_bejerman_article_descriptions(rda_payload(), fake)
        built = build_service_ingress_comprobante(payload, CUSTOMER_FIELDS)
        next(i for i in built["comprobante"]["Comprobante_Items"] if i["Item_Tipo"] == "A")["Item_DescripArticulo"] += " "
        with patch("service.bejerman_ris.build_service_ingress_comprobante", return_value=built):
            with self.assertRaisesRegex(BejermanRisError, "no coincide exactamente"):
                _build_service_ingress_request(payload, CUSTOMER_FIELDS, operation="IngresarComprobanteJSON", numera_flex="S", emite_reg="E")

    def test_non_rda_keeps_previous_optional_catalog_behavior(self):
        fake = Mock()
        with patch.object(bejerman_catalog_cache, "article_descriptions", return_value={}):
            payload = _payload()
            self.assertEqual(_apply_bejerman_article_descriptions(payload, fake), payload)
        fake.list_articulos.assert_not_called()


ALTA_TEXT = "Concentrador de oxígeno portátil (texto del alta)"
ALTA_KEY = ("1115001", "SN-RIS-001")


@override_settings(
    BEJERMAN_RIS_NEGATIVE_SDK_QUANTITY_TYPES="RD,RDN,RDA",
    BEJERMAN_RIS_STOCK_VERIFY_ATTEMPTS=1,
    BEJERMAN_RIS_STOCK_VERIFY_DELAY_MS=0,
)
class RdaCopiesAltaDescriptionTests(SimpleTestCase):
    """La baja copia el texto del alta: la consulta de cobranzas agrupa por descripción.

    Caso real: RDA 00001-00026571 salió como «BPAP BMC BPAP G3 B30VT» y el alta decía
    «BPAP BMC G3 B30VT»; el equipo siguió figurando en poder de OXIHC.
    """

    def _emit(self, fake, payload, **lookup):
        with patch("service.bejerman_ris.BejermanSDKClient", return_value=fake), \
             patch("service.bejerman_ris.resolve_customer_document_fields", return_value=CUSTOMER_FIELDS), \
             patch("service.bejerman_ris._ensure_equipment_remito_not_duplicated"), \
             patch("service.bejerman_ris.open_alta_descriptions", **lookup) as mocked:
            result = _emit_payload_to_bejerman(payload)
        return result, mocked

    @staticmethod
    def _article_descriptions(comprobante):
        return [i["Item_DescripArticulo"] for i in comprobante["Comprobante_Items"] if i["Item_Tipo"] == "A"]

    def test_emision_copia_la_descripcion_del_alta(self):
        fake = FakeRemitoContractClient()
        (request_payload, _), mocked = self._emit(fake, rda_payload(), return_value={ALTA_KEY: ALTA_TEXT})
        mocked.assert_called_once_with("SEPID", "NXTESTCLI", ["SN-RIS-001"], operation="ALQ")
        self.assertEqual(self._article_descriptions(request_payload["comprobante"]), [ALTA_TEXT])
        self.assertEqual(self._article_descriptions(fake.comprobantes[-1]), [ALTA_TEXT])

    def test_sin_alta_en_bejerman_usa_el_maestro_como_antes(self):
        fake = FakeRemitoContractClient()
        (request_payload, _), _ = self._emit(fake, rda_payload(), return_value={})
        self.assertEqual(self._article_descriptions(request_payload["comprobante"]), ["Concentrador de oxígeno"])

    def test_entorno_sin_canal_sql_sigue_como_antes(self):
        fake = FakeRemitoContractClient()
        (request_payload, _), _ = self._emit(fake, rda_payload(), return_value=None)
        self.assertEqual(self._article_descriptions(request_payload["comprobante"]), ["Concentrador de oxígeno"])

    def test_canal_caido_no_emite_ni_toca_stock(self):
        fake = FakeRemitoContractClient()
        with self.assertRaisesRegex(BejermanRisError, "alta del alquiler"):
            self._emit(fake, rda_payload(), side_effect=RentalAltaLookupError("sin respuesta"))
        self.assertEqual(fake.comprobantes, [])
        self.assertEqual(fake.stock_comprobantes, [])

    def test_ris_no_consulta_el_alta(self):
        fake = FakeRemitoContractClient()
        _, mocked = self._emit(fake, _payload(), return_value={})
        mocked.assert_not_called()

    def _register(self, fake, **lookup):
        payload = rda_payload()
        payload["ingresoIds"] = [payload["ingresoId"]]
        with patch("service.bejerman_ris.BejermanSDKClient", return_value=fake), \
             patch("service.bejerman_ris.resolve_customer_document_fields", return_value=CUSTOMER_FIELDS), \
             patch("service.bejerman_ris.open_alta_descriptions", **lookup):
            return _register_payload_to_bejerman(payload, "RDA R 00001-00090010", payload["ingresoIds"])

    def test_registro_manual_copia_la_descripcion_del_alta(self):
        # Los remitos del talonario (punto 00001) que se registran desde NEXORA.
        fake = BejermanStockSemanticsClient()
        request_payload, _ = self._register(fake, return_value={ALTA_KEY: ALTA_TEXT})
        self.assertEqual(self._article_descriptions(request_payload["comprobante"]), [ALTA_TEXT])

    def test_registro_manual_con_canal_caido_no_da_de_alta_stock(self):
        fake = BejermanStockSemanticsClient()
        with self.assertRaisesRegex(BejermanRisError, "alta del alquiler"):
            self._register(fake, side_effect=RentalAltaLookupError("sin respuesta"))
        self.assertEqual(fake.stock_comprobantes, [])
        self.assertEqual(fake.comprobantes, [])


class RejectsStockedRdaClient(BejermanStockSemanticsClient):
    """Bejerman que rechaza el RDA con ActualizaStock=S y acepta el de siempre."""

    def ingresar_comprobante_ventas_json(self, comprobante, **kwargs):
        if comprobante.get("Comprobante_ActualizaStock") == "S":
            self._rechazar(comprobante, kwargs, "El comprobante no se importó. Error de prueba.")
        return super().ingresar_comprobante_ventas_json(comprobante, **kwargs)


@override_settings(
    BEJERMAN_RIS_NEGATIVE_SDK_QUANTITY_TYPES="RD,RDN,RDA",
    BEJERMAN_RIS_STOCK_VERIFY_ATTEMPTS=1,
    BEJERMAN_RIS_STOCK_VERIFY_DELAY_MS=0,
    BEJERMAN_STOCK_NUMERA_FLEX="N",
)
class RdaRegisterMovesStockTests(SimpleTestCase):
    """El RDA registrado mueve stock: cobranzas sólo cuenta los que tienen scv_ActStock=1.

    Casos reales: RDA 00001-00026571 (OXIHC) y 00001-00026573 (BRAHIM) se registraron
    con ActualizaStock=N y los equipos siguieron figurando en poder del cliente.
    """

    SERIAL = "SN-RIS-001"
    STOCK_KEY = ("SN-RIS-001", "1115001", "STR")

    def _register(self, fake, number="RDA R 00001-00090020"):
        payload = rda_payload()
        payload["ingresoIds"] = [payload["ingresoId"]]
        with patch("service.bejerman_ris.BejermanSDKClient", return_value=fake), \
             patch("service.bejerman_ris.resolve_customer_document_fields", return_value=CUSTOMER_FIELDS), \
             patch("service.bejerman_ris.open_alta_descriptions", return_value={}):
            return _register_payload_to_bejerman(payload, number, payload["ingresoIds"])

    @staticmethod
    def _stock_types(fake):
        return [[item["Comprobante_Tipo"] for item in call["comprobantes"]] for call in fake.stock_comprobantes]

    @staticmethod
    def _article_line(comprobante):
        return next(item for item in comprobante["Comprobante_Items"] if item["Item_Tipo"] == "A")

    def test_partida_nueva_ent_sal_y_rda_con_su_propio_movimiento(self):
        fake = BejermanStockSemanticsClient()
        request_payload, response = self._register(fake)

        self.assertEqual(response["remitoNumber"], "RDA R 00001-00090020")
        self.assertEqual(self._stock_types(fake), [["ENT"], ["SAL"]])
        comprobante = request_payload["comprobante"]
        line = self._article_line(comprobante)
        self.assertEqual(comprobante["Comprobante_ActualizaStock"], "S")
        self.assertEqual(line["Item_Deposito"], "STR")
        self.assertEqual(line["Item_Partida"], self.SERIAL)
        self.assertEqual(line["Item_CantidadUM1"], -1)
        self.assertEqual(line["Item_CantidadUM2"], -1)
        self.assertTrue(request_payload["registerStockNeutralized"])
        # ENT +1, SAL -1 y el RDA suma la unidad: queda una sola, como antes.
        self.assertEqual(fake.stock[self.STOCK_KEY], 1)
        self.assertEqual(fake.ingresar_kwargs[-1]["emite_reg"], "R")
        self.assertEqual(fake.ingresar_kwargs[-1]["numera_flex"], "N")

    def test_partida_con_stock_en_el_deposito_no_se_duplica(self):
        fake = BejermanStockSemanticsClient(stock={self.STOCK_KEY: 1})
        request_payload, _ = self._register(fake)
        self.assertEqual(fake.stock_comprobantes, [])
        self.assertEqual(request_payload["comprobante"]["Comprobante_ActualizaStock"], "N")
        self.assertEqual(fake.stock[self.STOCK_KEY], 1)

    @override_settings(BEJERMAN_RIS_REGISTER_RDA_MOVES_STOCK=False)
    def test_apagado_vuelve_al_registro_sin_stock(self):
        fake = BejermanStockSemanticsClient()
        request_payload, _ = self._register(fake)
        self.assertEqual(self._stock_types(fake), [["ENT"]])
        self.assertEqual(request_payload["comprobante"]["Comprobante_ActualizaStock"], "N")
        self.assertEqual(fake.stock[self.STOCK_KEY], 1)

    def test_rechazo_con_stock_repone_el_ent_y_registra_como_antes(self):
        fake = RejectsStockedRdaClient()
        request_payload, response = self._register(fake)
        self.assertEqual(response["remitoNumber"], "RDA R 00001-00090020")
        self.assertEqual(self._stock_types(fake), [["ENT"], ["SAL"], ["ENT"]])
        self.assertEqual(request_payload["comprobante"]["Comprobante_ActualizaStock"], "N")
        self.assertTrue(request_payload["registerStockFallback"])
        self.assertEqual(fake.stock[self.STOCK_KEY], 1)

    def test_ris_registrado_sigue_sin_stock(self):
        fake = BejermanStockSemanticsClient()
        payload = _payload(serial=self.SERIAL)
        payload["ingresoIds"] = [payload["ingresoId"]]
        with patch("service.bejerman_ris.BejermanSDKClient", return_value=fake), \
             patch("service.bejerman_ris.resolve_customer_document_fields", return_value=CUSTOMER_FIELDS):
            request_payload, _ = _register_payload_to_bejerman(payload, "RIS R 00001-00090021", payload["ingresoIds"])
        self.assertEqual(request_payload["comprobante"]["Comprobante_ActualizaStock"], "N")
        self.assertEqual(self._stock_types(fake), [["ENT"]])
