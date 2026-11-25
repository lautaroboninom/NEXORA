"""Un equipo que vuelve de alquiler no puede entrar a nombre de otro cliente.

El caso que lo motivó: OS 29957 del 16/11/2026. El MG 1490 figuraba alquilado a SIMPLE SALUD y
salió en un RDA a nombre de SIED, porque el segundo equipo del remito tenía la ficha a nombre de
SIED y la pantalla cambió el cliente del remito sin avisar.
"""

from unittest.mock import patch

from django.test import SimpleTestCase

from service.bejerman_ris import _validate_rental_customer, preflight_ris_for_request_payload
from service.ingreso_alquiler_cliente import (
    alquiler_de_otro_cliente,
    es_mismo_cliente,
    nombre_cliente_tokens,
)

SIMPLE = ["SIMPLE SALUD SA", "SIMPLE"]
SIED = ["SIED SERVICIO INTEGRAL DOMICILIARIO SRL", "SIED"]


def _context(**overrides):
    context = {
        "id": "preflight-1",
        "motivo": "baja alquiler",
        "customer_id": 194,
        "customer_code": "SIED",
        "customer_name": "SIED SERVICIO INTEGRAL DOMICILIARIO SRL",
        "propietario_nombre": "",
        "device_id": 15622,
        "numero_serie": "5136295",
        "numero_interno": "MG 1490",
        "tipo_equipo": "Concentrador de oxígeno",
        "alquilado": True,
        "alquiler_a": "SIMPLE SALUD SA",
    }
    context.update(overrides)
    return context


class NombreClienteTests(SimpleTestCase):
    def test_ignora_mayusculas_tildes_puntuacion_y_forma_societaria(self):
        self.assertEqual(nombre_cliente_tokens("Simple Salud S.A."), ("SIMPLE", "SALUD"))
        self.assertEqual(nombre_cliente_tokens("ALCLA S.A.C.I.F.I.Y.A."), ("ALCLA",))
        self.assertEqual(nombre_cliente_tokens("ALCLA S.A.C.I.F.I.A."), ("ALCLA",))
        self.assertEqual(nombre_cliente_tokens("Óxigeno  Norte S. R. L."), ("OXIGENO", "NORTE"))
        self.assertEqual(nombre_cliente_tokens(""), ())

    def test_simple_salud_no_es_sied(self):
        self.assertTrue(es_mismo_cliente("SIMPLE SALUD SA", SIMPLE))
        self.assertFalse(es_mismo_cliente("SIMPLE SALUD SA", SIED))

    def test_nombres_reales_de_produccion_que_no_coinciden_letra_por_letra(self):
        # Al 17/11/2026, los únicos `alquiler_a` que no estaban tal cual en el catálogo.
        self.assertTrue(es_mismo_cliente("GRIFFO DAMIAN", ["GRIFFO DAMIAN EZEQUIEL", "DAMI"]))
        self.assertTrue(es_mismo_cliente("ALCLA S.A.C.I.F.I.Y.A.", ["ALCLA S.A.C.I.F.I.A.", "ALCLA"]))
        # El código de Bejerman también identifica al cliente.
        self.assertTrue(es_mismo_cliente("SIMPLE", ["SIMPLE SALUD SA"]))

    def test_una_palabra_en_comun_no_alcanza(self):
        self.assertFalse(es_mismo_cliente("SIMPLE SALUD SA", ["GESAVI PHARMA SOCIEDAD EN COM. SIMPLE", "GESAVI"]))
        self.assertFalse(es_mismo_cliente("OXI", ["OXIHC"]))
        self.assertFalse(es_mismo_cliente("NATIVA S.R.L.", ["NAT"]))

    def test_solo_frena_si_el_equipo_figura_alquilado(self):
        self.assertEqual(alquiler_de_otro_cliente(_context(), SIED), "SIMPLE SALUD SA")
        self.assertEqual(alquiler_de_otro_cliente(_context(), SIMPLE), "")
        self.assertEqual(alquiler_de_otro_cliente(_context(alquilado=False), SIED), "")
        self.assertEqual(alquiler_de_otro_cliente(_context(alquiler_a="  "), SIED), "")


class ValidacionPreviaTests(SimpleTestCase):
    def test_el_rda_del_mg_1490_a_nombre_de_sied_no_se_emite(self):
        issues = []
        _validate_rental_customer(
            [_context(), _context(id="preflight-2", device_id=16718, numero_serie="S 1403",
                                  numero_interno="", alquilado=False, alquiler_a="")],
            issues,
            names_for=lambda context: SIED,
        )

        self.assertEqual(len(issues), 1)
        issue = issues[0]
        self.assertEqual(issue["code"], "RENTAL_CUSTOMER_MISMATCH")
        self.assertEqual(issue["severity"], "error")
        self.assertEqual(issue["item_index"], 0)
        self.assertIn("MG 1490 (N/S 5136295) figura alquilado a SIMPLE SALUD SA", issue["message"])
        self.assertIn("el remito es para SIED SERVICIO INTEGRAL DOMICILIARIO SRL", issue["message"])
        self.assertEqual(issue["fix"]["type"], "rental_customer_mismatch")
        self.assertTrue(issue["fix"]["blocking"])

    def test_a_nombre_del_cliente_que_lo_tiene_alquilado_pasa(self):
        issues = []
        _validate_rental_customer([_context(customer_name="SIMPLE SALUD SA")], issues, names_for=lambda c: SIMPLE)
        self.assertEqual(issues, [])

    def test_no_consulta_clientes_si_ningun_equipo_figura_alquilado(self):
        def no_deberia_consultar(context):
            raise AssertionError("no hacía falta buscar los nombres del cliente")

        issues = []
        _validate_rental_customer([_context(alquilado=False)], issues, names_for=no_deberia_consultar)
        self.assertEqual(issues, [])

    def test_el_alta_queda_frenada(self):
        context = _context()
        with (
            patch("service.bejerman_ris._context_from_payload", return_value=(context, [])),
            patch(
                "service.bejerman_ris._preflight_from_contexts",
                return_value={"can_emit": True, "issues": [], "detail": "ok"},
            ),
            patch("service.bejerman_ris._validate_no_open_ingreso"),
            patch("service.bejerman_ris._customer_reference_names", return_value=SIED),
        ):
            result = preflight_ris_for_request_payload({"cliente": {"id": 194}, "items": [{"motivo": "baja alquiler"}]})

        self.assertFalse(result["can_emit"])
        self.assertEqual([issue["code"] for issue in result["issues"]], ["RENTAL_CUSTOMER_MISMATCH"])
