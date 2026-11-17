"""La entrega manual de un equipo de cliente exige un RSS que Bejerman tenga.

Caso que lo motivó (15/10/2026): la OS 29353 se cerró desde la hoja de servicio con
«remito» 29353 -el número de la OS-, nada sacó la partida N5161791 de STC y, cuando el
equipo volvió como OS 29874, Bejerman lo mostraba en STC y en STR a la vez. Había 59 OS
entregadas así.
"""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from service.entrega_rss_gate import (
    CODE_RSS_INVALIDO,
    CODE_RSS_NO_VERIFICABLE,
    verificar_rss_de_entrega,
)
from service.views.ingresos_views import EntregarIngresoView

CONTEXTO_EN_STC = {
    "estado": "liberado",
    "numero_serie": "N5161791",
    "empresa_bejerman": "SEPID",
    "en_stock_bejerman": True,
    "orden_entrega": "OES-20261015-101010-0001",
}


def _rss(numero, punto="00004"):
    return {
        "remitoNumber": f"RSS R {punto}-{numero}",
        "pointOfSale": punto,
        "number": numero,
    }


@patch("service.entrega_rss_gate.search_remitos_by_serial")
@patch("service.entrega_rss_gate._contexto_ingreso")
class VerificarRssDeEntregaTest(SimpleTestCase):
    def test_sin_serie_no_hay_partida_que_quede_colgada(self, contexto, buscar):
        contexto.return_value = {**CONTEXTO_EN_STC, "numero_serie": ""}

        resultado = verificar_rss_de_entrega(29353, "29353")

        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["remitoNumber"], "29353")
        buscar.assert_not_called()

    def test_os_que_nunca_entro_a_bejerman_cierra_sin_rss(self, contexto, buscar):
        contexto.return_value = {**CONTEXTO_EN_STC, "en_stock_bejerman": False}

        resultado = verificar_rss_de_entrega(22854, "22854")

        self.assertTrue(resultado["ok"])
        buscar.assert_not_called()

    def test_repetir_la_entrega_de_una_os_ya_entregada_no_se_traba(self, contexto, buscar):
        # El primer cierre deja la transferencia a STC pendiente; el reenvío es idempotente.
        contexto.return_value = {**CONTEXTO_EN_STC, "estado": "entregado"}

        resultado = verificar_rss_de_entrega(29353, "RSS-0001")

        self.assertTrue(resultado["ok"])
        buscar.assert_not_called()

    def test_el_numero_de_la_os_no_es_un_remito(self, contexto, buscar):
        contexto.return_value = CONTEXTO_EN_STC

        resultado = verificar_rss_de_entrega(29353, "29353")

        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["status"], 409)
        self.assertEqual(resultado["code"], CODE_RSS_INVALIDO)
        self.assertIn("OES-20261015-101010-0001", resultado["detail"])
        buscar.assert_not_called()

    def test_rss_que_bejerman_tiene_para_la_partida(self, contexto, buscar):
        contexto.return_value = CONTEXTO_EN_STC
        buscar.return_value = {"status": "ok", "candidates": [_rss("00005242")], "alreadyLinked": []}

        resultado = verificar_rss_de_entrega(29874, "0004-5242")

        self.assertTrue(resultado["ok"])
        # Se guarda escrito como lo tiene Bejerman, no como lo tipeó el mostrador.
        self.assertEqual(resultado["remitoNumber"], "RSS R 00004-00005242")
        buscar.assert_called_once_with(
            "N5161791", flow="service_release", company_key="SEPID", ingreso_id=29874
        )

    def test_rss_ya_asociado_a_la_serie_tambien_vale(self, contexto, buscar):
        contexto.return_value = CONTEXTO_EN_STC
        buscar.return_value = {"status": "ok", "candidates": [], "alreadyLinked": [_rss("00005242")]}

        resultado = verificar_rss_de_entrega(29874, "RSS R 00004-00005242")

        self.assertTrue(resultado["ok"])

    def test_remito_de_papel_sin_registrar_se_rechaza(self, contexto, buscar):
        # OS 29589: se cerró con 0001-00026386, que Bejerman no tiene con esa partida.
        contexto.return_value = {**CONTEXTO_EN_STC, "numero_serie": "22151772959", "orden_entrega": None}
        buscar.return_value = {"status": "ok", "candidates": [_rss("00005242")], "alreadyLinked": []}

        resultado = verificar_rss_de_entrega(29589, "0001-00026386")

        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["code"], CODE_RSS_INVALIDO)
        self.assertIn("22151772959", resultado["detail"])
        self.assertIn("Órdenes de entrega", resultado["detail"])

    def test_si_bejerman_no_contesta_no_se_entrega_a_ciegas(self, contexto, buscar):
        contexto.return_value = CONTEXTO_EN_STC
        buscar.return_value = {"status": "error", "candidates": []}

        resultado = verificar_rss_de_entrega(29874, "RSS R 00004-00005242")

        self.assertFalse(resultado["ok"])
        # No 503: el front lo reemplazaría por «el servidor no está disponible».
        self.assertEqual(resultado["status"], 409)
        self.assertEqual(resultado["code"], CODE_RSS_NO_VERIFICABLE)
        self.assertIn("OES-20261015-101010-0001", resultado["detail"])

    def test_una_excepcion_de_la_busqueda_es_lo_mismo_que_no_contestar(self, contexto, buscar):
        contexto.return_value = CONTEXTO_EN_STC
        buscar.side_effect = RuntimeError("SSH caído")

        resultado = verificar_rss_de_entrega(29874, "RSS R 00004-00005242")

        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["code"], CODE_RSS_NO_VERIFICABLE)

    def test_busca_en_la_empresa_del_ingreso(self, contexto, buscar):
        contexto.return_value = {**CONTEXTO_EN_STC, "empresa_bejerman": "MGBIO"}
        buscar.return_value = {"status": "ok", "candidates": [_rss("00000310")], "alreadyLinked": []}

        resultado = verificar_rss_de_entrega(29900, "RSS R 00004-00000310")

        self.assertTrue(resultado["ok"])
        self.assertEqual(buscar.call_args.kwargs["company_key"], "MGBIO")


def _without_atomic(method):
    while hasattr(method, "__wrapped__"):
        method = method.__wrapped__
    return method


def _request(data):
    return SimpleNamespace(
        data=data,
        user=SimpleNamespace(id=7, nombre="Mostrador"),
        user_id=7,
        query_params={},
        GET={},
    )


# La entrega primero mira si la OS está retenida por una toma de equipos (parte de pago).
@patch("service.views.ingresos_views.bloqueo_por_toma", return_value="")
@patch("service.views.ingresos_views.ingreso_is_demo_return", return_value=False)
@patch("service.views.ingresos_views.ingreso_targets_rental_stock", return_value=False)
@patch(
    "service.views.ingresos_views.resolve_ingreso_entrega_estado",
    return_value={"estado_to": "entregado", "set_alquilado": False, "clear_alquilado": False},
)
@patch("service.views.ingresos_views._has_table_column", return_value=False)
@patch("service.views.ingresos_views.get_active_derivation", return_value=None)
@patch("service.views.ingresos_views.q", return_value={"id": 29353})
@patch("service.views.ingresos_views.require_roles")
class EntregarIngresoViewRssTest(SimpleTestCase):
    @patch("service.views.ingresos_views._set_audit_user")
    @patch("service.views.ingresos_views.verificar_rss_de_entrega")
    def test_sin_rss_no_cierra_la_os(self, verificar, audit, *_):
        verificar.return_value = {
            "ok": False,
            "status": 409,
            "code": CODE_RSS_INVALIDO,
            "detail": "«29353» no es un RSS de Bejerman con este equipo.",
        }

        response = _without_atomic(EntregarIngresoView.post)(
            EntregarIngresoView(), _request({"remito_salida": "29353"}), 29353
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], CODE_RSS_INVALIDO)
        verificar.assert_called_once_with(29353, "29353")
        # Se corta antes de escribir: ni la auditoría ni el UPDATE llegan a correr.
        audit.assert_not_called()

    @patch("service.views.ingresos_views.enqueue_client_ready_transfer_for_ingreso")
    @patch("service.views.ingresos_views.exec_void")
    @patch("service.views.ingresos_views._dash_location_id", return_value=None)
    @patch("service.views.ingresos_views._set_audit_user")
    @patch("service.views.ingresos_views.transaction")
    @patch("service.views.ingresos_views.connection")
    @patch("service.views.ingresos_views.verificar_rss_de_entrega")
    def test_con_rss_guarda_el_numero_de_bejerman(self, verificar, connection, transaction, *_):
        verificar.return_value = {"ok": True, "remitoNumber": "RSS R 00004-00005242", "verificado": True}
        transaction.atomic.side_effect = lambda *a, **k: nullcontext()
        cursor = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor

        response = _without_atomic(EntregarIngresoView.post)(
            EntregarIngresoView(), _request({"remito_salida": "0004-5242"}), 29874
        )

        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        sql, params = cursor.execute.call_args.args
        self.assertIn("remito_salida=%s", sql)
        self.assertEqual(params[0], "entregado")
        self.assertEqual(params[1], "RSS R 00004-00005242")

    @patch("service.views.ingresos_views.verificar_rss_de_entrega")
    def test_equipo_propio_no_pasa_por_el_corte(self, verificar, _roles, _q, _deriv, _col, resolve, rental, _demo, _toma):
        # Un MG sale con RTN/RTA al alquiler: el RSS no es su comprobante.
        resolve.return_value = {"estado_to": "alquilado", "set_alquilado": True, "clear_alquilado": False}
        rental.return_value = True
        with patch("service.views.ingresos_views.transaction") as transaction, patch(
            "service.views.ingresos_views.connection"
        ), patch("service.views.ingresos_views.exec_void"), patch(
            "service.views.ingresos_views._dash_location_id", return_value=None
        ), patch("service.views.ingresos_views._set_audit_user"), patch(
            "service.views.ingresos_views.enqueue_stock_transfer_for_ingreso"
        ):
            transaction.atomic.side_effect = lambda *a, **k: nullcontext()
            response = _without_atomic(EntregarIngresoView.post)(
                EntregarIngresoView(), _request({"remito_salida": "RTN R 00004-00001234"}), 29400
            )

        self.assertEqual(response.status_code, 200)
        verificar.assert_not_called()
