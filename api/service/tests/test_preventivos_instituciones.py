import datetime as dt
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from service.views.preventivos_views import PreventivoClientesListView


class PreventivoInstitucionesListTests(SimpleTestCase):
    def request(self, **params):
        return SimpleNamespace(GET=params)

    def row(self, **values):
        return {
            "customer_id": 7, "razon_social": "Clínica ALCLA", "alias_interno": "Rehabilitación",
            "cod_empresa": "", "cuit": "30-12345678-9", "telefono": "1234", "email": "",
            "preventivo_plan_id": None, **values,
        }

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q")
    def test_incluye_clientes_sin_codigo_y_sin_plan_para_el_buscador(self, query, require_roles):
        query.return_value = [self.row()]
        response = PreventivoClientesListView().get(self.request())
        row = response.data["items"][0]
        self.assertEqual(row["customer_id"], 7)
        self.assertEqual(row["alias_interno"], "Rehabilitación")
        self.assertEqual(row["cuit"], "30-12345678-9")
        self.assertEqual(row["cod_empresa"], "")
        self.assertIsNone(row["plan"])
        self.assertEqual(row["preventivo_estado"], "sin_plan")
        require_roles.assert_called_once()

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q", return_value=[])
    def test_busqueda_parametrizada_incluye_alias_y_cuit(self, query, _roles):
        PreventivoClientesListView().get(self.request(q="Rehabilitación"))
        sql, params = query.call_args.args
        self.assertIn("c.alias_interno", sql)
        self.assertIn("c.cuit", sql)
        self.assertNotIn("Rehabilitación", sql)
        self.assertEqual(params, ["%Rehabilitación%"] * 5)

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q", return_value=[])
    def test_busca_cuit_sin_formato_sin_confundir_nombres_con_numeros(self, query, _roles):
        PreventivoClientesListView().get(self.request(q="30-12345678-9"))
        self.assertEqual(query.call_args.args[1][-1], "%30123456789%")
        PreventivoClientesListView().get(self.request(q="Clínica 2"))
        self.assertEqual(query.call_args.args[1][-1], "%Clínica 2%")

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q")
    def test_conserva_plan_borrador_y_filtrado_por_estado(self, query, _roles):
        query.return_value = [self.row(preventivo_plan_id=9, periodicidad_valor=6, periodicidad_unidad="meses",
                                       aviso_anticipacion_dias=30, activa=True, proxima_revision_fecha=dt.date(2000, 1, 1),
                                       borrador_revision_id=12), self.row(customer_id=8)]
        result = PreventivoClientesListView().get(self.request(preventivo_estado="vencido")).data
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["plan"]["customer_id"], 7)
        self.assertEqual(result["items"][0]["borrador_revision_id"], 12)

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q")
    def test_rechaza_estado_invalido_sin_consultar_datos(self, query, _roles):
        with self.assertRaises(ValidationError):
            PreventivoClientesListView().get(self.request(preventivo_estado="inventado"))
        query.assert_not_called()
