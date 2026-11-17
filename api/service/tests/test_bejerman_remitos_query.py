from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from service.bejerman_delivery import BillingError, list_remitos_from_bejerman
from service.bejerman_remitos_query import (
    QUERY_CACHE_ENTRIES,
    RemitosQueryCache,
    parse_remito_search,
    remito_search_terms,
)
from service.bejerman_sdk import BejermanSdkResponseError, build_remitos_result


def record(number="00026518", *, tipo="RDA", point="00001", customer="CLÍNICA HOME AIR"):
    return {
        "Comprobante_Tipo": tipo,
        "Comprobante_Letra": "R",
        "Comprobante_PtoVenta": point,
        "Comprobante_Numero": number,
        "Comprobante_FechaEmision": "2024-06-20",
        "Cliente_Codigo": "HAIR",
        "Cliente_RazonSocial": customer,
        "Comprobante_TipoOperacion": "ALQ",
    }


class RemitosQueryTests(SimpleTestCase):
    def setUp(self):
        self.client = Mock(endpoint_url="https://example.invalid/sdk-test")
        self.client.list_comprobantes_ventas.return_value = {"DatosJSON": [record()]}
        self.cache = RemitosQueryCache()
        self.patches = [
            patch("service.bejerman_delivery.BejermanSDKClient", return_value=self.client),
            patch("service.bejerman_delivery.resolve_remito_group_for_document_id", return_value=None),
            patch("service.bejerman_delivery._local_generated_remito_items", return_value=[]),
            patch("service.bejerman_delivery._local_customer_for_code", return_value=None),
            patch("service.bejerman_delivery.remitos_query_cache", self.cache),
        ]
        for mocked in self.patches:
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_numero_completo_consulta_solo_su_tipo_sin_limitar_al_ano_actual(self):
        result = list_remitos_from_bejerman("", {"search": "rda r 1-26518"})

        self.client.list_comprobantes_ventas.assert_called_once()
        filters = self.client.list_comprobantes_ventas.call_args.args[0]
        self.assertEqual(
            {item["Campo"]: item["Valor"] for item in filters},
            {"Comprobante_Tipo": "RDA", "Comprobante_PtoVenta": "00001", "Comprobante_Numero": "00026518"},
        )
        self.assertEqual(result["pagination"]["total"], 1)
        self.assertEqual(result["items"][0]["issueDate"], "2024-06-20")

    def test_numero_completo_respeta_filtros_explicitos(self):
        result = list_remitos_from_bejerman(
            "", {"search": "RDA R 1-26518", "remitoType": "RSS", "dateFrom": "2026-01-01", "operationType": "REP"}
        )

        filters = {item["Campo"]: item["Valor"] for item in self.client.list_comprobantes_ventas.call_args.args[0]}
        self.assertEqual(filters["Comprobante_Tipo"], "RSS")
        self.assertEqual(filters["Comprobante_TipoOperacion"], "REP")
        self.assertEqual(filters["Comprobante_FechaEmision"], "2026-01-01")
        self.assertEqual(result["pagination"]["total"], 0)

    def test_historial_completo_no_agrega_fechas_y_bejerman_filtra_el_cliente(self):
        list_remitos_from_bejerman("", {"dateScope": "all", "remitoType": "RDA", "search": "HOME  Aír"})

        filters = self.client.list_comprobantes_ventas.call_args.args[0]
        self.assertEqual(
            [(item["Campo"], item["Accion"], item["Valor"]) for item in filters],
            [
                ("Comprobante_Tipo", "IGUAL", "RDA"),
                ("Cliente_RazonSocial", "CONTIENE", "HOME"),
                ("Cliente_RazonSocial", "CONTIENE", "Air"),
            ],
        )

    def test_numero_solo_hace_una_consulta_sin_tipo_en_todo_el_historial(self):
        factura = {**record("00004404", point="00002"), "Comprobante_Tipo": "FC", "Comprobante_Letra": "A"}
        self.client.list_comprobantes_ventas.return_value = {
            "DatosJSON": [factura, record("00004404", tipo="RIS", point="00004")]
        }

        result = list_remitos_from_bejerman("", {"dateScope": "all", "search": " 4404 "})

        self.client.list_comprobantes_ventas.assert_called_once()
        filters = self.client.list_comprobantes_ventas.call_args.args[0]
        self.assertEqual(
            [(item["Campo"], item["Accion"], item["Valor"]) for item in filters],
            [("Comprobante_Numero", "IGUAL", "00004404")],
        )
        self.assertEqual(result["pagination"]["total"], 1)
        self.assertEqual(result["items"][0]["documentNumber"], "RIS R 00004-00004404")

    def test_numero_con_tipo_consulta_solo_ese_tipo(self):
        self.client.list_comprobantes_ventas.return_value = {"DatosJSON": []}

        list_remitos_from_bejerman("", {"search": "rss 4404"})

        filters = {item["Campo"]: item["Valor"] for item in self.client.list_comprobantes_ventas.call_args.args[0]}
        self.assertEqual(filters, {"Comprobante_Tipo": "RSS", "Comprobante_Numero": "00004404"})

    def test_codigo_de_cliente_conocido_busca_por_codigo(self):
        with patch("service.bejerman_delivery._local_customer_for_code", return_value={"code": "PANAS"}) as local:
            list_remitos_from_bejerman("", {"dateScope": "all", "remitoType": "RIS", "search": "panas"})

        local.assert_called_once_with("panas")
        filters = self.client.list_comprobantes_ventas.call_args.args[0]
        self.assertEqual(filters[-1]["Campo"], "Cliente_Codigo")
        self.assertEqual(filters[-1]["Accion"], "CONTIENE")

    def test_todo_el_historial_sin_busqueda_ni_cliente_se_rechaza_sin_consultar(self):
        for search in ("", "  ", "'%"):
            with self.subTest(search=search), self.assertRaises(BillingError) as ctx:
                list_remitos_from_bejerman("", {"dateScope": "all", "search": search})
            self.assertEqual(ctx.exception.code, "REMITO_QUERY_TOO_BROAD")
            self.assertEqual(ctx.exception.status_code, 400)
        self.client.list_comprobantes_ventas.assert_not_called()

    def test_falla_de_la_consulta_por_numero_avisa_que_bejerman_no_respondio(self):
        self.client.list_comprobantes_ventas.side_effect = BejermanSdkResponseError("No disponible")

        result = list_remitos_from_bejerman("", {"search": "4404"})

        self.client.list_comprobantes_ventas.assert_called_once()
        self.assertEqual(len(result["partialErrors"]), 8)
        self.assertEqual(result["warning"], "No se pudo consultar Bejerman. Se muestran sólo los remitos generados por NEXORA.")

    def test_terminos_sin_tildes_ni_caracteres_de_sql(self):
        self.assertEqual(remito_search_terms("Clínica  GÜEMES"), ["Clinica", "GUEMES"])
        self.assertEqual(remito_search_terms("Peña O'Brien 50%"), ["Peña", "O", "Brien", "50"])
        self.assertEqual(remito_search_terms(" - . "), [])

    def test_cache_reutiliza_lectura_al_ordenar_y_paginar(self):
        self.client.list_comprobantes_ventas.return_value = {"DatosJSON": [record("00026518"), record("00026519")]}
        base = {"dateScope": "all", "remitoType": "RDA", "cache": "1", "pageSize": 1, "search": "air clinica"}
        first = list_remitos_from_bejerman("", base, actor_user_id=12)
        second = list_remitos_from_bejerman("", {**base, "sort": "numero", "page": 2}, actor_user_id=12)

        self.client.list_comprobantes_ventas.assert_called_once()
        self.assertFalse(first["queryCache"]["hit"])
        self.assertTrue(second["queryCache"]["hit"])
        self.assertEqual(second["queriedAt"], first["queriedAt"])
        self.assertEqual(second["pagination"]["total"], 2)
        self.assertEqual(second["items"][0]["number"], "00026519")

    def test_actualizar_fuerza_una_nueva_lectura(self):
        base = {"remitoType": "RDA", "cache": "1"}
        list_remitos_from_bejerman("", base, actor_user_id=12)
        result = list_remitos_from_bejerman("", {**base, "refresh": "1"}, actor_user_id=12)

        self.assertEqual(self.client.list_comprobantes_ventas.call_count, 2)
        self.assertFalse(result["queryCache"]["hit"])

    def test_cache_separa_usuario_empresa_y_filtros(self):
        base = {"remitoType": "RDA", "cache": "1"}
        list_remitos_from_bejerman("", base, actor_user_id=12, company_key="SEPID")
        list_remitos_from_bejerman("", base, actor_user_id=13, company_key="SEPID")
        list_remitos_from_bejerman("", base, actor_user_id=12, company_key="MGBIO")
        list_remitos_from_bejerman("", {**base, "operationType": "ALQ"}, actor_user_id=12, company_key="SEPID")

        self.assertEqual(self.client.list_comprobantes_ventas.call_count, 4)

    def test_fallas_parciales_no_quedan_guardadas(self):
        self.client.list_comprobantes_ventas.side_effect = [BejermanSdkResponseError("No disponible"), {"DatosJSON": [record()]}]
        base = {"remitoType": "RDA", "cache": "1"}
        failed = list_remitos_from_bejerman("", base)
        recovered = list_remitos_from_bejerman("", base)

        self.assertEqual(self.client.list_comprobantes_ventas.call_count, 2)
        self.assertIn("partialErrors", failed)
        self.assertNotIn("partialErrors", recovered)
        self.assertEqual(recovered["pagination"]["total"], 1)

    def test_numero_sin_tipo_compara_punto_numero_y_letra(self):
        result = build_remitos_result(
            {"DatosJSON": [record(), record(point="00004"), record("00026519")]}, "", {"search": "R 1-26518"}
        )

        self.assertEqual(result["pagination"]["total"], 1)
        self.assertEqual(result["items"][0]["documentNumber"], "RDA R 00001-00026518")

    def test_todas_las_empresas_mantiene_los_offsets_y_actualiza_una_vez_por_empresa(self):
        self.client.list_comprobantes_ventas.return_value = {
            "DatosJSON": [record(str(number).zfill(8)) for number in range(1, 181)]
        }
        result = list_remitos_from_bejerman(
            "",
            {"companyKey": "ALL", "remitoType": "RDA", "cache": "1", "refresh": "1", "pageSize": "25", "page": "9"},
            actor_user_id=12,
        )

        self.assertEqual(self.client.list_comprobantes_ventas.call_count, 2)
        self.assertEqual(result["pagination"]["total"], 360)
        self.assertEqual(len(result["items"]), 25)
        self.assertEqual([int(item["number"]) for item in result["items"]][0], 80)
        self.assertTrue(result["queriedAt"])
        self.assertFalse(result["queryCache"]["hit"])

    def test_busqueda_por_palabras_ignora_orden_y_acentos(self):
        result = build_remitos_result({"DatosJSON": [record()]}, "", {"search": "air clínica home"})

        self.assertEqual(result["pagination"]["total"], 1)
        self.assertIsNone(parse_remito_search("CLÍNICA HOME AIR"))
        self.assertIsNone(parse_remito_search("1-26"))
        self.assertEqual(parse_remito_search("4404"), {"type": "", "letter": "", "point": "", "number": "00004404"})
        self.assertEqual(parse_remito_search("RDA R 26518")["type"], "RDA")


class RemitosQueryCacheTests(SimpleTestCase):
    def test_lecturas_simultaneas_comparten_la_consulta_en_curso(self):
        cache = RemitosQueryCache()
        entered = Event()
        release = Event()
        value = ([{"DatosJSON": []}], [], "2026-10-27T12:00:00Z")

        def produce():
            entered.set()
            self.assertTrue(release.wait(5))
            return value

        producer = Mock(side_effect=produce)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(cache.get_or_load, (12, "SEPID"), producer)
            self.assertTrue(entered.wait(5))
            second = pool.submit(cache.get_or_load, (12, "SEPID"), producer)
            release.set()
            self.assertEqual(first.result(timeout=5), (value, False))
            self.assertEqual(second.result(timeout=5), (value, True))
        producer.assert_called_once()

    def test_cache_expira_y_acota_la_cantidad_de_consultas(self):
        cache = RemitosQueryCache()
        producer = Mock(return_value=([], [], "fecha"))
        with patch("service.bejerman_remitos_query.time.monotonic", return_value=100):
            cache.get_or_load(("inicial",), producer)
        with patch("service.bejerman_remitos_query.time.monotonic", return_value=146):
            self.assertFalse(cache.get_or_load(("inicial",), producer)[1])
            for index in range(QUERY_CACHE_ENTRIES):
                cache.get_or_load((index,), producer)
            self.assertFalse(cache.get_or_load(("inicial",), producer)[1])
        self.assertEqual(producer.call_count, QUERY_CACHE_ENTRIES + 3)
