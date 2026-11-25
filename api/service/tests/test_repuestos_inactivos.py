"""Regresiones de consulta y reactivación de fichas de repuestos."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied, ValidationError

from service.views import repuestos_unificados_views as inventory
from service.views import repuestos_views as views


class ReactivacionRepuestoTests(SimpleTestCase):
    def request(self):
        return SimpleNamespace(data={"activo": True}, user=SimpleNamespace(id=9))

    def test_ficha_local_se_reactiva_y_registra_en_historial(self):
        row = {"id": 7, "codigo": "1501-3", "nombre": "Placa", "activo": False, "bejerman_codigo": None}
        with patch.object(views, "require_roles"), patch.object(views, "_can_manage_repuestos", return_value=True), \
             patch.object(views.transaction, "atomic", return_value=nullcontext()), \
             patch.object(views, "q", return_value=row), patch.object(views, "exec_void") as update, \
             patch.object(views, "_log_repuesto_cambio") as log, \
             patch.object(views, "_load_repuesto_detail", return_value={"id": 7, "activo": True}):
            response = views.RepuestoDetailView().patch(self.request(), 7)
        self.assertTrue(response.data["activo"])
        self.assertIn("activo=TRUE", update.call_args.args[0])
        self.assertEqual(update.call_args.args[1], [7])
        log.assert_called_once_with(7, "1501-3", "reactivacion", "Placa", "Placa", 9)

    def test_ficha_vinculada_a_bejerman_no_se_habilita_localmente(self):
        row = {"id": 7, "codigo": "1501-3", "nombre": "Placa", "activo": False, "bejerman_codigo": "1501003"}
        with patch.object(views, "require_roles"), patch.object(views, "_can_manage_repuestos", return_value=True), \
             patch.object(views.transaction, "atomic", return_value=nullcontext()), \
             patch.object(views, "q", return_value=row), patch.object(views, "exec_void") as update, \
             patch.object(views, "_log_repuesto_cambio") as log:
            with self.assertRaises(ValidationError):
                views.RepuestoDetailView().patch(self.request(), 7)
        update.assert_not_called()
        log.assert_not_called()

    def test_usuario_sin_permiso_no_puede_habilitar(self):
        with patch.object(views, "require_roles"), patch.object(views, "_can_manage_repuestos", return_value=False), \
             patch.object(views, "exec_void") as update:
            with self.assertRaises(PermissionDenied):
                views.RepuestoDetailView().patch(self.request(), 7)
        update.assert_not_called()


class FiltroEstadoFichaTests(SimpleTestCase):
    def query_for(self, params):
        request = SimpleNamespace(GET=params, user=SimpleNamespace(id=9))
        with patch.object(inventory, "query", return_value=[]) as query, \
             patch.object(inventory, "get_stock_summary", return_value={}), \
             patch("service.repuestos.get_repuestos_config", return_value={}), \
             patch("service.views.repuestos_views._can_view_costs", return_value=False):
            self.assertEqual(inventory.inventory_rows(request), [])
        return query.call_args.args[0]

    def test_solo_habilitados_por_defecto(self):
        sql = self.query_for({})
        self.assertIn("WHERE cr.activo", sql)
        self.assertNotIn("NOT cr.activo", sql)

    def test_filtra_fichas_inhabilitadas(self):
        self.assertIn("WHERE NOT cr.activo", self.query_for({"estado_ficha": "inactivo"}))

    def params_for(self, params):
        request = SimpleNamespace(GET=params, user=SimpleNamespace(id=9))
        with patch.object(inventory, "query", return_value=[]) as query, \
             patch.object(inventory, "get_stock_summary", return_value={}), \
             patch("service.repuestos.get_repuestos_config", return_value={}), \
             patch("service.views.repuestos_views._can_view_costs", return_value=False):
            inventory.inventory_rows(request)
        return query.call_args.args[0], query.call_args.args[1]

    def test_la_busqueda_separa_palabras_y_no_depende_del_guion(self):
        sql, params = self.params_for({"q": "Compresor JAY-10"})
        # Una condición por palabra (unidas con AND) y la versión sin guiones ni espacios de cada una.
        self.assertEqual(sql.count("regexp_replace("), 8)
        self.assertIn("%jay10%", params)
        self.assertIn("%compresor%", params)
        self.assertIn("%JAY-10%", params)

    def test_sin_texto_no_hay_condicion_de_busqueda(self):
        sql, params = self.params_for({})
        self.assertNotIn("regexp_replace(", sql)
        self.assertEqual(params, [])

    def test_estado_no_reconocido_se_rechaza(self):
        with patch.object(inventory, "query") as query:
            with self.assertRaises(ValidationError):
                inventory.inventory_rows(SimpleNamespace(GET={"estado_ficha": "cualquiera"}, user=SimpleNamespace(id=9)))
        query.assert_not_called()


class PermisoSinVencimientoTests(SimpleTestCase):
    """El técnico responsable gestiona Repuestos con el permiso sin vencimiento, sin las 24 h."""

    def test_alcanza_para_registrar_compras_de_repuestos(self):
        from service.views.bejerman_purchase_views import BejermanPurchaseEntriesView, BejermanPurchaseScopedPermission
        permisos = {"action.spare_parts.manage_permanent"}
        request = SimpleNamespace(method="POST", data={"origin": "repuestos", "companyKey": "SEPID"},
                                  query_params={}, user=SimpleNamespace(id=9, rol="tecnico"))

        def tiene(_quien, code):
            return code in permisos

        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=False), \
             patch("service.views.bejerman_purchase_views.user_has_permission", side_effect=tiene), \
             patch("service.views.repuestos_views.user_has_permission", side_effect=tiene), \
             patch("service.views.repuestos_views._get_active_stock_perm", return_value=None):
            self.assertTrue(BejermanPurchaseScopedPermission().has_permission(request, BejermanPurchaseEntriesView()))

    def test_la_matriz_acepta_el_permiso_sin_vencimiento(self):
        from service.permission_policy import VIEW_PERMISSION_MATRIX
        for view, method in (("RepuestoDetailView", "PATCH"), ("RepuestoVinculoBejermanView", "POST"),
                             ("RepuestoAltaBejermanView", "POST"), ("RepuestosCompraMovimientoView", "POST")):
            self.assertIn("action.spare_parts.manage_permanent", VIEW_PERMISSION_MATRIX[view][method])
