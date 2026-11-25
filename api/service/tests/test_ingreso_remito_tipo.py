"""Un equipo nuestro nunca entra con RIS (regla del usuario del 25/11/2026).

Alquiler → RDA, cliente → RIS, equipo nuestro por otro motivo (por ejemplo, devolución de demo)
→ RDN. Los casos reales que no la cumplían: MG 4552 y MG 2877 (RIS 00004-00004858 del 23/07) y
MG 4198 (RIS 00004-00005010 del 20/08), traídos por NOVAMED con motivo «reparación» u «otros».

Las clases de la regla (`ingreso_remito_tipo`) no usan Django ni la base. Las de
`RemitoDeIngresoEnBejermanRisTests` importan `bejerman_ris` y necesitan la configuración de Django,
aunque tampoco tocan la base.
"""

from unittest.mock import patch

from django.test import SimpleTestCase

from service.ingreso_remito_tipo import (
    REMITO_ALQUILER,
    REMITO_CLIENTE,
    REMITO_DEVOLUCION_DEMO,
    REMITO_EQUIPO_PROPIO,
    clave_texto,
    equipo_propio,
    equipo_vendido,
    figura_alquilado_con_otro_motivo,
    remito_de_ingreso,
)


def _mg(**overrides):
    """MG 4552 como estaba al entrar el 23/07/2026: activo, sin venta y alquilado a NOVAMED."""

    context = {
        "motivo": "reparación",
        "numero_interno": "MG 4552",
        "numero_serie": "MZJ5S121776",
        "n_de_control": "",
        "mg_estado": "activo",
        "mg_venta_fecha": None,
        "mg_venta_factura_numero": "",
        "mg_venta_remito_numero": "",
        "mg_venta_customer_id": None,
        "alquilado": True,
        "alquiler_a": "NOVAMED S.A.",
        "customer_id": 12,
    }
    context.update(overrides)
    return context


def _cliente(**overrides):
    """Equipo de un cliente, sin número interno."""

    campos = {"numero_interno": "", "numero_serie": "CTX16A7J300", "alquilado": False, "alquiler_a": "", "customer_id": 177}
    campos.update(overrides)
    return _mg(**campos)


def _explota():
    raise AssertionError("no hacía falta averiguar si el cliente es MG BIO")


class RemitoDeIngresoTests(SimpleTestCase):
    def test_el_motivo_de_alquiler_manda_rda_sea_de_quien_sea(self):
        for motivo in ("baja alquiler", "reparación alquiler", "Reparacion  Alquiler", "BAJA ALQUILER"):
            with self.subTest(motivo=motivo):
                self.assertEqual(remito_de_ingreso(_mg(motivo=motivo)), REMITO_ALQUILER)
                self.assertEqual(remito_de_ingreso(_cliente(motivo=motivo)), REMITO_ALQUILER)

    def test_la_devolucion_de_demo_es_rdn_aunque_no_tenga_mg(self):
        for context in (_cliente(motivo="devolución demo"), _mg(motivo="Devolucion demo")):
            with self.subTest(context=context["numero_interno"]):
                self.assertEqual(remito_de_ingreso(context), REMITO_DEVOLUCION_DEMO)

    def test_un_mg_nuestro_por_cualquier_otro_motivo_entra_con_rdn(self):
        for motivo in (
            "reparación",
            "otros",
            "service preventivo",
            "urgente control",
            "cotización de equipo",
            "Revisión Técnica",
        ):
            with self.subTest(motivo=motivo):
                self.assertEqual(remito_de_ingreso(_mg(motivo=motivo)), REMITO_EQUIPO_PROPIO)

    def test_los_tres_mg_que_entraron_con_ris(self):
        # Como estaban al entrar: activos, sin venta cargada y anotados como alquilados.
        casos = {
            "MG 4552": _mg(),
            "MG 2877": _mg(numero_interno="MG 2877", numero_serie="U2775", alquiler_a=""),
            "MG 4198": _mg(numero_interno="MG 4198", numero_serie="MZJ5S121866", motivo="otros",
                           alquiler_a="LANCET CORP. ARGENTINA S.R.L."),
        }
        for numero, context in casos.items():
            with self.subTest(mg=numero):
                self.assertEqual(remito_de_ingreso(context), REMITO_EQUIPO_PROPIO)

    def test_un_mg_vendido_es_del_cliente_y_entra_con_ris(self):
        # Los MG de NOVAMED: el RIS es el correcto.
        vendidos = (
            _mg(mg_estado="inactivo_venta", mg_venta_customer_id=12),
            _mg(mg_estado="Inactivo Venta"),
            # La venta cargada alcanza, aunque el estado haya quedado en «activo».
            _mg(mg_venta_fecha="2026-09-07T03:00:00+00:00"),
            _mg(mg_venta_factura_numero="FC A 00004-00012345"),
            _mg(mg_venta_remito_numero="RT R 00004-00004605"),
            _mg(mg_venta_customer_id=1646),
        )
        for context in vendidos:
            with self.subTest(context=context):
                self.assertTrue(equipo_vendido(context))
                self.assertEqual(remito_de_ingreso(context, cliente_es_mg_bio=lambda: True), REMITO_CLIENTE)

    def test_un_equipo_de_cliente_sigue_con_ris(self):
        self.assertEqual(remito_de_ingreso(_cliente()), REMITO_CLIENTE)
        self.assertEqual(remito_de_ingreso(_cliente(motivo="otros"), cliente_es_mg_bio=lambda: False), REMITO_CLIENTE)

    def test_los_cuatro_casos_que_entraron_como_equipos_de_cliente(self):
        # MG 7991/7992 (OS 29836/29837, INO), MG 8245 (OS 29932, OXIHC) y la OS 29788
        # (RESPILIFE): al entrar la ficha era del cliente y no tenía número interno. El MG y
        # el pase a MG BIO se cargaron después, así que con los datos de ese momento el RIS
        # era lo que correspondía.
        for serie, cliente in (("E23BD501142", 1831), ("H21BD502189", 1831), ("SK1BF403063", 1657), ("CTX16A7J300", 177)):
            with self.subTest(serie=serie):
                context = _cliente(numero_serie=serie, motivo="otros", customer_id=cliente)
                self.assertEqual(remito_de_ingreso(context), REMITO_CLIENTE)

    def test_todos_los_numeros_internos_de_mg_bio_cuentan(self):
        for campos in (
            {"numero_interno": "NM 0228"},
            {"numero_interno": "CE 0102"},
            {"numero_interno": "NV 0010"},
            {"numero_interno": "MG 001678"},
            {"numero_interno": "mg7991"},
            {"numero_interno": "", "numero_serie": "MG 2562"},
            {"numero_interno": "", "n_de_control": "MG 1490"},
        ):
            with self.subTest(**campos):
                self.assertTrue(equipo_propio(_mg(**campos), cliente_es_mg_bio=_explota))

    def test_un_numero_interno_que_no_es_de_mg_bio_no_alcanza(self):
        for interno in ("MG SM-004", "4552", "INT-77"):
            with self.subTest(interno=interno):
                self.assertFalse(equipo_propio(_mg(numero_interno=interno, numero_serie="X1")))

    def test_un_ingreso_a_nombre_de_mg_bio_es_nuestro(self):
        context = _cliente(customer_id=138)
        self.assertEqual(remito_de_ingreso(context, cliente_es_mg_bio=lambda: True), REMITO_EQUIPO_PROPIO)

    def test_solo_pregunta_por_el_cliente_cuando_hace_falta(self):
        # Averiguarlo es una consulta: ni con alquiler, ni con demo, ni con MG, ni vendido.
        remito_de_ingreso(_cliente(motivo="baja alquiler"), cliente_es_mg_bio=_explota)
        remito_de_ingreso(_cliente(motivo="devolución demo"), cliente_es_mg_bio=_explota)
        remito_de_ingreso(_mg(), cliente_es_mg_bio=_explota)
        remito_de_ingreso(_mg(mg_estado="inactivo_venta"), cliente_es_mg_bio=_explota)

    def test_clave_texto(self):
        self.assertEqual(clave_texto("Reparación  alquiler"), "reparacion alquiler")
        self.assertEqual(clave_texto(" Devolución demo "), "devolucion demo")
        self.assertEqual(clave_texto("inactivo_venta"), "inactivo venta")
        self.assertEqual(clave_texto(None), "")


class EquipoAlquiladoConOtroMotivoTests(SimpleTestCase):
    def test_avisa_si_figura_alquilado_y_no_viene_por_alquiler(self):
        self.assertTrue(figura_alquilado_con_otro_motivo(_mg()))
        self.assertTrue(figura_alquilado_con_otro_motivo(_mg(motivo="otros")))

    def test_no_avisa_con_motivo_de_alquiler_ni_de_demo(self):
        for motivo in ("reparación alquiler", "baja alquiler", "devolución demo"):
            with self.subTest(motivo=motivo):
                self.assertFalse(figura_alquilado_con_otro_motivo(_mg(motivo=motivo)))

    def test_no_avisa_si_no_figura_alquilado(self):
        self.assertFalse(figura_alquilado_con_otro_motivo(_mg(alquilado=False)))
        self.assertFalse(figura_alquilado_con_otro_motivo(_cliente()))


class RemitoDeIngresoEnBejermanRisTests(SimpleTestCase):
    """Cómo usa la regla `bejerman_ris`. Necesita la configuración de Django; no la base."""

    def setUp(self):
        patcher = patch("service.bejerman_ris._is_mg_owner_customer", return_value=False)
        self.cliente_mg_bio = patcher.start()
        self.addCleanup(patcher.stop)

    def _profile(self, context):
        from service.bejerman_ris import _ingress_document_profile

        return _ingress_document_profile(context, "SEPID")

    def test_un_mg_nuestro_con_motivo_reparacion_sale_con_rdn(self):
        profile = self._profile(_mg())
        self.assertEqual(profile["type"], "RDN")
        self.assertTrue(profile["ownEquipment"])
        self.assertTrue(profile["updateStock"])
        self.assertEqual(profile["deposit"], "STR")

    def test_los_demas_perfiles_no_cambian(self):
        self.assertEqual(self._profile(_mg(motivo="baja alquiler"))["type"], "RDA")
        demo = self._profile(_cliente(motivo="devolución demo"))
        self.assertEqual(demo["type"], "RDN")
        self.assertFalse(demo.get("ownEquipment"))
        ris = self._profile(_cliente())
        self.assertEqual(ris["type"], "RIS")
        self.assertFalse(ris.get("ownEquipment"))
        self.assertEqual(self._profile(_mg(mg_estado="inactivo_venta"))["type"], "RIS")

    def test_el_numero_suelto_con_ceros_se_lee_como_mg_igual_que_en_el_alta(self):
        # El alta lo guarda «MG 1678» (`normalize_mg_input`): si la validación lo dejaba como
        # «001678», mostraba un RIS y la emisión mandaba un RDN.
        from service.bejerman_ris import _context_from_payload

        customer = {"customer_id": 12, "customer_name": "NOVAMED S.A.", "customer_code": "NOV"}
        model = {"model_id": 93, "marca_id": 8, "marca": "BMC", "modelo": "G2S", "tipo_equipo": "CPAP"}
        payload = {
            "cliente": {"id": 12},
            "equipo": {"numero_serie": "SN-1678", "numero_interno": "001678", "marca_id": 8, "modelo_id": 93},
            "motivo": "reparación",
            "fecha_ingreso": "2026-11-25",
        }
        with (
            patch("service.bejerman_ris._customer_from_payload", return_value=customer),
            patch("service.bejerman_ris._model_from_payload", return_value=model),
            patch("service.bejerman_ris._table_exists", return_value=True),
            patch("service.bejerman_ris.q", return_value=[]),
        ):
            context, issues = _context_from_payload(payload)

        self.assertEqual(issues, [])
        self.assertEqual(context["numero_interno"], "MG 1678")
        self.assertEqual(self._profile(context)["type"], "RDN")

    def test_el_cliente_que_cuenta_es_el_del_ingreso(self):
        self._profile(_cliente(customer_id=138, device_customer_id=12))
        self.cliente_mg_bio.assert_called_once_with(138)

    def test_el_rdn_propio_y_el_de_demo_son_el_mismo_comprobante(self):
        # Pueden ir en un mismo remito: el lote sólo separa comprobantes distintos.
        from service.bejerman_ris import _document_profile_key

        propio = self._profile(_mg())
        demo = self._profile(_cliente(motivo="devolución demo"))
        self.assertEqual(_document_profile_key(propio), _document_profile_key(demo))

    def test_registrar_un_ris_para_un_equipo_propio_se_rechaza_con_la_razon(self):
        from service.bejerman_ris import BejermanRisError, normalize_manual_ris_remito_number

        profile = self._profile(_mg())
        with self.assertRaises(BejermanRisError) as caught:
            normalize_manual_ris_remito_number("RIS R 00004-00005414", profile, require_complete=True)
        self.assertIn("propio de MG BIO", str(caught.exception))
        self.assertIn("nunca con RIS", str(caught.exception))
        document = normalize_manual_ris_remito_number("RDN R 00004-00000747", profile, require_complete=True)
        self.assertEqual(document["type"], "RDN")

    def test_el_choque_en_un_lote_dice_que_el_rdn_es_por_ser_propio(self):
        from service.bejerman_ris import _document_profile_mismatch_message

        payloads = [
            {"documentProfile": self._profile(_cliente()), "equipment": {"serial": "CTX16A7J300", "repairReason": "reparación"}},
            {"documentProfile": self._profile(_mg()), "equipment": {"serial": "MZJ5S121776", "repairReason": "reparación"}},
        ]
        message = _document_profile_mismatch_message(payloads)
        self.assertIn("-> RIS/REP;", message)
        self.assertIn("-> RDN/DEMO (equipo propio)", message)

    def test_el_alta_avisa_que_un_equipo_alquilado_no_entra_con_rda(self):
        from service.bejerman_ris import _warn_rented_equipment_without_rental_motivo

        issues = []
        _warn_rented_equipment_without_rental_motivo(
            [_mg(empresa_bejerman="SEPID"), _mg(motivo="reparación alquiler", numero_interno="MG 2877")],
            issues,
        )
        self.assertEqual(len(issues), 1)
        issue = issues[0]
        self.assertEqual(issue["code"], "RENTED_EQUIPMENT_NON_RENTAL_MOTIVO")
        self.assertEqual(issue["severity"], "warning")
        self.assertEqual(issue["item_index"], 0)
        self.assertIn("MG 4552 (N/S MZJ5S121776) figura alquilado a NOVAMED S.A.", issue["message"])
        self.assertIn("«reparación alquiler» o «baja alquiler»", issue["message"])
        self.assertIn("Con el motivo «reparación» entra con RDN.", issue["message"])

    def test_el_aviso_no_frena_el_alta(self):
        from service.bejerman_ris import preflight_ris_for_request_payload

        # Sin `alquiler_a`, el control de cliente del alquiler no tiene con qué comparar y el
        # aviso queda solo.
        context = _mg(alquiler_a="")
        with (
            patch("service.bejerman_ris._context_from_payload", return_value=(context, [])),
            patch(
                "service.bejerman_ris._preflight_from_contexts",
                return_value={"can_emit": True, "issues": [], "detail": "ok"},
            ),
            patch("service.bejerman_ris._validate_no_open_ingreso"),
        ):
            result = preflight_ris_for_request_payload({"cliente": {"id": 12}, "items": [{"motivo": "reparación"}]})

        self.assertTrue(result["can_emit"])
        self.assertEqual([issue["code"] for issue in result["issues"]], ["RENTED_EQUIPMENT_NON_RENTAL_MOTIVO"])
        self.assertIn("MG 4552 (N/S MZJ5S121776) figura alquilado.", result["issues"][0]["message"])
