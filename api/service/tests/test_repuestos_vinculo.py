"""Búsqueda tolerante y vínculo con Bejerman al dar de alta un repuesto, con ERP y base simulados."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from service import repuestos_busqueda as busqueda
from service import repuestos_vinculo as vinculo
from service.views import repuestos_unificados_views as unificados
from service.views import repuestos_views


def articulo(codigo, nombre, subrubro="1403", **campos):
    return {"codigo": codigo, "nombre": nombre, "rubro": "12", "subrubro": subrubro, "elemento1": "",
            "elemento2": "", "elemento3": "", "controla_stock": "1", "controla_partida": "0",
            "factor_conversion": None, **campos}


SUBRUBROS = [{"codigo": "1403", "nombre": "Componente Electrico"}, {"codigo": "1509", "nombre": "Baterias"}]
MAESTRO = [
    articulo("ME073", "Pack Bateria 3,6V 80mA Ni-Mh 2 Pines"),
    articulo("ME083", "Pila boton 3V CR2032"),
    articulo("1409035", "BATERÍA 12V 7AH", subrubro="1509"),
    articulo("VAR01", "Pila con variantes", elemento1="AZUL"),
]


class BusquedaTolerante(SimpleTestCase):
    def test_palabras_sin_acentos_ni_separador_decimal(self):
        texto = busqueda.plano("BATERÍA 3,6V")
        self.assertTrue(busqueda.coincide("bateria", texto))
        self.assertTrue(busqueda.coincide("3.6v", texto))
        self.assertEqual(busqueda.variantes("3.6v"), ["3,6v", "3.6v"])

    def test_los_numeros_se_comparan_como_numeros(self):
        claves = busqueda.claves_parecido(busqueda.palabras("pila Ni-MH 3.6V 80mAh"))
        self.assertEqual(busqueda.puntaje(claves, busqueda.plano("Pack Bateria Kangaroo 3,6V 80mA Ni-Mh 2 Pines")), 3)
        # «3,6v» como texto está dentro de «13,6v», pero el número no es el mismo.
        self.assertEqual(busqueda.puntaje(claves, busqueda.plano("Filtro 180 mAh 13,6V 3,65")), 0)

    def test_palabras_vacias_y_cortas_no_cuentan(self):
        self.assertEqual(busqueda.claves_parecido(busqueda.palabras("para (de) la")), [])


class BuscarEnBejerman(SimpleTestCase):
    def buscar(self, texto, fichas=()):
        with patch.object(vinculo, "maestro_reciente", return_value=(MAESTRO, SUBRUBROS)), \
                patch.object(vinculo, "query", return_value=list(fichas)):
            return vinculo.buscar(texto)

    def test_codigo_exacto(self):
        resultado = self.buscar("me073")
        self.assertEqual([row["codigo"] for row in resultado["resultados"]], ["ME073"])
        self.assertFalse(resultado["resultados"][0]["parecido"])
        self.assertEqual(resultado["resultados"][0]["subrubro_nombre"], "Componente Electrico")

    def test_todas_las_palabras_sin_acentos(self):
        resultado = self.buscar("bateria 12v")
        self.assertEqual([row["codigo"] for row in resultado["resultados"]], ["1409035"])

    def test_parecidos_y_ficha_existente(self):
        ficha = {"id": 7, "codigo": "ME073", "nombre": "Pack Bateria Kangaroo", "activo": True,
                 "tipo_articulo": "nuevo", "bejerman_codigo": "ME073"}
        resultado = self.buscar("pila Ni-MH 3.6V 80mAh", fichas=[ficha])
        primero = resultado["resultados"][0]
        self.assertEqual(primero["codigo"], "ME073")
        self.assertTrue(primero["parecido"])
        self.assertEqual(primero["ficha"]["id"], 7)

    def test_los_articulos_con_variantes_no_se_ofrecen(self):
        self.assertNotIn("VAR01", [row["codigo"] for row in self.buscar("pila")["resultados"]])

    def test_texto_muy_corto(self):
        with self.assertRaises(ValidationError):
            self.buscar("a")


class AltaVinculada(SimpleTestCase):
    def post(self, data, existente=None):
        request = SimpleNamespace(data={"nombre": "Pila Ni-MH 3.6V 80mAh", **data}, user=SimpleNamespace(id=9))
        with patch.object(repuestos_views, "require_roles"), \
                patch.object(repuestos_views, "user_has_permission", return_value=True), \
                patch.object(repuestos_views, "_can_manage_repuestos", return_value=True), \
                patch.object(repuestos_views, "_parse_repuesto_cost_input", return_value=None), \
                patch.object(repuestos_views, "stock_lock", return_value=nullcontext()), \
                patch.object(repuestos_views.transaction, "atomic", return_value=nullcontext()), \
                patch.object(repuestos_views, "_lock_subrubro") as lock_subrubro, \
                patch.object(repuestos_views, "exec_returning", return_value=42) as insert, \
                patch.object(repuestos_views, "exec_void"), \
                patch.object(repuestos_views, "_log_repuesto_cambio") as log, \
                patch.object(repuestos_views, "_load_repuesto_detail", return_value={"id": 42}), \
                patch.object(vinculo, "fetch_catalog", return_value=(MAESTRO, SUBRUBROS)), \
                patch.object(vinculo, "ficha_con_codigo", return_value=existente), \
                patch.object(vinculo, "aplicar_vinculo") as aplicar:
            result = repuestos_views.RepuestosView().post(request)
        return result, insert, log, aplicar, lock_subrubro

    def test_la_ficha_nace_vinculada_con_el_codigo_de_bejerman(self):
        result, insert, log, aplicar, lock_subrubro = self.post({"bejerman_codigo": "me073"})
        self.assertEqual(result.status_code, 201)
        self.assertEqual(insert.call_args.args[1][0], "ME073")
        self.assertEqual(aplicar.call_args.args[0], 42)
        self.assertEqual(aplicar.call_args.args[1]["codigo"], "ME073")
        self.assertEqual(log.call_args.args[:3], (42, "ME073", "alta"))
        lock_subrubro.assert_not_called()

    def test_no_duplica_un_articulo_que_ya_tiene_ficha(self):
        with self.assertRaisesMessage(ValidationError, "ya tiene la ficha"):
            self.post({"bejerman_codigo": "ME073"}, existente={"id": 7, "nombre": "Pack Bateria", "activo": True})

    def test_un_usado_no_se_vincula(self):
        with self.assertRaisesMessage(ValidationError, "usados"):
            self.post({"bejerman_codigo": "ME073", "tipo_articulo": "usado"})

    def test_articulo_inexistente_o_con_variantes(self):
        for codigo in ("NOEXISTE", "VAR01"):
            with self.assertRaisesMessage(ValidationError, "único artículo sin variantes"):
                self.post({"bejerman_codigo": codigo})


class VinculoDeFichaExistente(SimpleTestCase):
    def test_usa_las_mismas_reglas_y_resuelve_el_alta_dudosa(self):
        request = SimpleNamespace(data={"codigo": "ME073"}, user=SimpleNamespace(id=9))
        ficha = {"id": 5, "tipo_articulo": "nuevo", "bejerman_codigo": None}
        with patch.object(unificados, "_require_manage"), \
                patch.object(unificados, "stock_lock", return_value=nullcontext()), \
                patch.object(unificados.transaction, "atomic", return_value=nullcontext()), \
                patch.object(unificados, "query", return_value=ficha), \
                patch.object(unificados, "execute") as execute, \
                patch.object(vinculo, "fetch_catalog", return_value=(MAESTRO, SUBRUBROS)), \
                patch.object(vinculo, "ficha_con_codigo", return_value=None) as conflicto, \
                patch.object(vinculo, "aplicar_vinculo") as aplicar, \
                patch.object(repuestos_views, "_load_repuesto_detail", return_value={"id": 5}):
            result = unificados.RepuestoVinculoBejermanView().post(request, 5)
        self.assertEqual(result.data, {"id": 5})
        conflicto.assert_called_once_with("ME073", excluir_id=5)
        self.assertEqual(aplicar.call_args.args[:2], (5, MAESTRO[0]))
        self.assertIn("repuestos_altas_bejerman", execute.call_args.args[0])
