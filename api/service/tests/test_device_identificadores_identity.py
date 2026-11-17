"""Edición de fichas históricas sin conexiones ni escrituras de base de datos."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.parsers import JSONParser
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from service.views.devices_views import DeviceIdentificadoresView


class DeviceIdentificadoresIdentityTest(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = DeviceIdentificadoresView()
        self.device = {
            "id": 17095,
            "customer_id": 1,
            "marca_id": 5,
            "model_id": 88,
            "tipo_equipo": "Monitor",
            "variante": "",
            "numero_serie": "M15B11090004",
            "numero_interno": "MG 3358",
            "ubicacion_id": 3,
            "alquilado": True,
            "alquiler_a": "Clínica Uno",
        }

    def _patch(self, payload, *, device=None, ns_conflict=None, mg_conflict=None):
        current = deepcopy(device or self.device)
        ns_queries = []
        mg_queries = []

        def fake_q(sql, params=None, one=False):
            statement = " ".join(str(sql).split())
            if "COALESCE(c.cod_empresa" in statement:
                return current
            if "FROM customers WHERE id=" in statement:
                return {"id": params[0]}
            if "FROM models WHERE id=" in statement:
                return {"id": params[0], "marca_id": current["marca_id"]}
            if "FROM marcas WHERE id=" in statement or "FROM locations WHERE id=" in statement:
                return {"id": params[0]}
            if "REPLACE(REPLACE(UPPER(" in statement:
                ns_queries.append((statement, params))
                return [ns_conflict] if ns_conflict else []
            if "numero_interno ~*" in statement or "AND numero_interno =" in statement:
                mg_queries.append((statement, params))
                return mg_conflict
            raise AssertionError(f"Consulta inesperada: {statement}")

        request = Request(
            self.factory.patch(
                f"/api/devices/{current['id']}/identificadores/", payload, format="json"
            ),
            parsers=[JSONParser()],
        )
        request.user = type("Usuario", (), {"id": 1})()
        with (
            patch("service.views.devices_views.require_roles"),
            patch("service.views.devices_views._set_audit_user"),
            patch("service.views.devices_views.connection", SimpleNamespace(vendor="postgresql")),
            patch("service.views.devices_views._has_table_column", return_value=False),
            patch("service.views.devices_views.q", side_effect=fake_q),
            patch("service.views.devices_views.exec_void") as write,
        ):
            # Se prueba la decisión de la vista; el decorador abriría una conexión.
            response = type(self.view).patch.__wrapped__(self.view, request, current["id"])
        return response, ns_queries, mg_queries, write

    def test_editar_ubicacion_reenviando_identidad_duplicada_no_bloquea(self):
        payload = {key: value for key, value in self.device.items() if key != "id"}
        payload["ubicacion_id"] = 4
        response, ns_queries, mg_queries, write = self._patch(
            payload, ns_conflict={"id": 29368, "tipo_equipo": "Monitor"}, mg_conflict={"id": 29368}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ns_queries, [])
        self.assertEqual(mg_queries, [])
        self.assertEqual(write.call_args_list[0].args, (
            "UPDATE devices SET ubicacion_id = %s WHERE id=%s", [4, self.device["id"]]
        ))

    def test_formato_equivalente_de_serie_tipo_y_mg_no_consulta_duplicados(self):
        response, ns_queries, mg_queries, write = self._patch({
            "numero_serie": "m15b-1109 0004",
            "tipo_equipo": "MONITOR",
            "numero_interno": "mg003358",
            "variante": "Detalle corregido",
        }, ns_conflict={"id": 29368, "tipo_equipo": "Monitor"}, mg_conflict={"id": 29368})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ns_queries, [])
        self.assertEqual(mg_queries, [])
        self.assertTrue(any("UPDATE devices" in call.args[0] for call in write.call_args_list))

    def test_tipo_heredado_del_modelo_conserva_identidad_al_reenviarlo(self):
        # _fetch_device_editable entrega el tipo efectivo del modelo si devices está vacío.
        device = {**self.device, "tipo_equipo": "Monitor multiparamétrico"}
        response, ns_queries, _, write = self._patch({
            "numero_serie": self.device["numero_serie"],
            "tipo_equipo": "MONITOR MULTIPARAMÉTRICO",
            "variante": "Detalle corregido",
        }, device=device, ns_conflict={"id": 29368, "tipo_equipo": "Monitor multiparamétrico"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ns_queries, [])
        self.assertTrue(any("UPDATE devices" in call.args[0] for call in write.call_args_list))

    def test_correccion_de_tilde_que_colisiona_devuelve_conflicto(self):
        device = {**self.device, "tipo_equipo": "Monitor multiparametrico"}
        response, ns_queries, _, write = self._patch({
            "numero_serie": self.device["numero_serie"],
            "tipo_equipo": "Monitor multiparamétrico",
            "variante": "Detalle corregido",
        }, device=device, ns_conflict={"id": 29368, "tipo_equipo": "Monitor multiparamétrico"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "NS_DUPLICATE")
        self.assertEqual(response.data["conflict_device_id"], 29368)
        self.assertEqual(len(ns_queries), 1)
        write.assert_not_called()

    def test_correccion_de_espacios_que_colisiona_devuelve_conflicto(self):
        device = {**self.device, "tipo_equipo": "Monitor  multiparamétrico"}
        response, ns_queries, _, write = self._patch({
            "tipo_equipo": "Monitor multiparamétrico",
        }, device=device, ns_conflict={"id": 29368, "tipo_equipo": "Monitor multiparamétrico"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "NS_DUPLICATE")
        self.assertEqual(len(ns_queries), 1)
        write.assert_not_called()

    def test_reenvio_de_tipo_historico_no_lo_reformatea(self):
        device = {**self.device, "tipo_equipo": "MONITOR  MULTIPARAMETRICO"}
        response, ns_queries, _, write = self._patch({
            "tipo_equipo": device["tipo_equipo"],
            "variante": "Detalle corregido",
        }, device=device, ns_conflict={"id": 29368, "tipo_equipo": "Monitor multiparamétrico"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ns_queries, [])
        self.assertNotIn("tipo_equipo =", write.call_args.args[0])

    def test_reenvio_de_mg_historico_equivalente_no_dispara_normalizacion(self):
        device = {**self.device, "numero_interno": "mg003358"}
        response, _, mg_queries, write = self._patch({
            "numero_interno": "MG 3358",
            "variante": "Detalle corregido",
        }, device=device, mg_conflict={"id": 29368})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mg_queries, [])
        self.assertNotIn("numero_interno =", write.call_args.args[0])

    def test_cambiar_solo_tipo_hacia_identidad_ocupada_sigue_bloqueado(self):
        response, ns_queries, _, write = self._patch(
            {"tipo_equipo": "Monitor multiparamétrico"},
            ns_conflict={"id": 29368, "tipo_equipo": "MONITOR  MULTIPARAMETRICO"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "NS_DUPLICATE")
        self.assertEqual(ns_queries[0][1], ["M15B11090004", 17095])
        self.assertIn("NULLIF(m.tipo_equipo,'')", ns_queries[0][0])
        write.assert_not_called()

    def test_cambiar_serie_hacia_identidad_ocupada_sigue_bloqueado(self):
        response, ns_queries, _, write = self._patch(
            {"numero_serie": "OTRA-SERIE"}, ns_conflict={"id": 29368, "tipo_equipo": "Monitor"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "NS_DUPLICATE")
        self.assertEqual(ns_queries[0][1], ["OTRASERIE", 17095])
        write.assert_not_called()

    def test_cambiar_mg_hacia_codigo_ocupado_sigue_bloqueado(self):
        response, _, mg_queries, write = self._patch(
            {"numero_interno": "3359"}, mg_conflict={"id": 29368}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "MG_DUPLICATE")
        self.assertEqual(len(mg_queries), 1)
        self.assertIn("MG 3359", mg_queries[0][1])
        write.assert_not_called()

    def test_misma_serie_con_tipo_distinto_y_libre_sigue_permitida(self):
        response, ns_queries, _, write = self._patch(
            {"tipo_equipo": "CPAP"}, ns_conflict={"id": 29368, "tipo_equipo": "Monitor"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ns_queries[0][1], ["M15B11090004", 17095])
        self.assertTrue(any("UPDATE devices" in call.args[0] for call in write.call_args_list))
