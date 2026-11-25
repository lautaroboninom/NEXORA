"""Identidad de equipos sin conexiones ni escrituras de base de datos."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock

from service.device_identity import (
    DeviceIdentityConflict,
    equipment_type_key,
    resolve_ingreso_device,
)


def device(**changes):
    return {
        "id": 17095,
        "customer_id": 12,
        "marca_id": 5,
        "model_id": 88,
        "modelo_marca_id": 5,
        "marca": "EDAN",
        "modelo": "IM15",
        "tipo_equipo": "Monitor multiparamétrico",
        "tipo_equipo_efectivo": "Monitor multiparamétrico",
        "numero_serie": "M15B11090004",
        "numero_interno": "MG 3358",
        **changes,
    }


class DeviceIdentityTests(TestCase):
    def setUp(self):
        self.equipment = {
            "numero_serie": "M15B11090004",
            "marca_id": 5,
            "modelo_id": 88,
            "tipo_equipo": "Monitor multiparametrico",
        }

    def resolve(self, rows, **changes):
        self.query = Mock(return_value=deepcopy(rows))
        return resolve_ingreso_device({**self.equipment, **changes}, query=self.query)

    def conflict(self, rows, expected, **changes):
        with self.assertRaises(DeviceIdentityConflict) as caught:
            self.resolve(rows, **changes)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.payload["conflict_type"], expected)
        return caught.exception.payload

    def test_tildes_mayusculas_y_espacios_identifican_la_misma_ficha(self):
        row = self.resolve([device()], tipo_equipo="MONITOR  MULTIPARAMETRICO")
        self.assertEqual(row["id"], 17095)
        self.assertEqual(row["tipo_equipo"], "Monitor multiparamétrico")

    def test_no_elige_una_ficha_arbitraria_entre_duplicados_equivalentes(self):
        payload = self.conflict(
            [device(), device(id=29368, numero_interno="", tipo_equipo="Monitor multiparametrico")],
            "DEVICE_IDENTITY_AMBIGUOUS",
        )
        self.assertEqual([row["id"] for row in payload["device_candidates"]], [17095, 29368])
        self.assertNotIn("LIMIT 1", self.query.call_args.args[0])

    def test_el_id_elegido_se_respeta_entre_duplicados(self):
        row = self.resolve(
            [device(), device(id=29368, numero_interno="")], device_id=17095,
        )
        self.assertEqual(row["id"], 17095)

    def test_mg_numerico_unico_desambigua_fichas_con_misma_serie(self):
        row = self.resolve(
            [device(), device(id=29368, numero_interno="")], numero_interno="3358",
        )
        self.assertEqual(row["id"], 17095)

    def test_un_mg_duplicado_no_se_elige_con_limit_uno(self):
        self.conflict(
            [device(), device(id=29368)], "DEVICE_IDENTITY_AMBIGUOUS", numero_interno="3358",
        )

    def test_serie_ajena_al_id_explicito_se_rechaza(self):
        payload = self.conflict(
            [device(numero_serie="OTRA")], "DEVICE_DATA_MISMATCH", device_id=17095,
        )
        self.assertIn("numero_serie", payload["fields"])
        self.assertEqual(payload["device_id"], 17095)

    def test_no_reescribe_un_modelo_ya_conocido(self):
        payload = self.conflict([device()], "DEVICE_DATA_MISMATCH", modelo_id=99)
        self.assertEqual(payload["fields"]["modelo_id"], {"current": 88, "received": 99})

    def test_no_reescribe_una_marca_conocida(self):
        self.conflict([device()], "DEVICE_DATA_MISMATCH", marca_id=6)

    def test_sin_marca_propia_manda_la_marca_del_modelo(self):
        payload = self.conflict(
            [device(marca_id=None)], "DEVICE_DATA_MISMATCH", marca_id=6,
        )
        self.assertEqual(payload["fields"]["marca_id"], {"current": 5, "received": 6})

    def test_ficha_con_marca_propia_y_modelo_de_otra_marca_se_puede_ingresar(self):
        # MG 2782: ficha «Philips» con el modelo «Serie M» de Philips Respironics.
        row = self.resolve([device(modelo_marca_id=9)], device_id=17095)
        self.assertEqual(row["id"], 17095)

    def test_tipo_heredado_del_modelo_impide_adoptar_el_principal_como_accesorio(self):
        main = device(tipo_equipo=None, tipo_equipo_efectivo="CPAP")
        self.assertIsNone(self.resolve([main], tipo_equipo="Calentador humidificador"))
        self.assertIsNone(self.resolve(
            [main], tipo_equipo="Calentador humidificador", otro_equipo_mismo_ns=True,
        ))

    def test_otro_equipo_reutiliza_la_ficha_existente_del_mismo_tipo(self):
        row = self.resolve([device()], otro_equipo_mismo_ns=True)
        self.assertEqual(row["id"], 17095)

    def test_cpap_y_bpap_comparten_serie_con_humidificador_sin_confirmacion(self):
        for tipo in ("CPAP", "BPAP"):
            with self.subTest(tipo=tipo):
                main = device(tipo_equipo=tipo, tipo_equipo_efectivo=tipo)
                self.assertIsNone(self.resolve([main], tipo_equipo="Calentador humidificador"))

    def test_cualquier_tipo_distinto_puede_compartir_serie_y_conservar_su_ficha(self):
        tipos = ("Monitor multiparamétrico", "Bomba de infusión", "Concentrador de oxígeno")
        for tipo_existente in tipos:
            for tipo_ingresado in tipos:
                if tipo_existente == tipo_ingresado:
                    continue
                for indicar_otro in (False, True):
                    with self.subTest(existente=tipo_existente, ingresado=tipo_ingresado, indicar_otro=indicar_otro):
                        existing = device(tipo_equipo=tipo_existente, tipo_equipo_efectivo=tipo_existente)
                        equipment = {"tipo_equipo": tipo_ingresado, "otro_equipo_mismo_ns": indicar_otro}
                        self.assertIsNone(self.resolve([existing], **equipment))
                        own = device(id=29368, tipo_equipo=tipo_ingresado, tipo_equipo_efectivo=tipo_ingresado, numero_interno="")
                        self.assertEqual(self.resolve([existing, own], **equipment)["id"], 29368)

    def test_otro_equipo_reutiliza_humidificador_entre_tipos_con_la_misma_serie(self):
        main = device(tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP")
        accessory = device(id=29368, tipo_equipo="Calentador humidificador", tipo_equipo_efectivo="Calentador humidificador")
        row = self.resolve([main, accessory], tipo_equipo="Calentador humidificador", otro_equipo_mismo_ns=True)
        self.assertEqual(row["id"], 29368)

    def test_un_legacy_sin_tipo_efectivo_se_puede_completar(self):
        row = self.resolve([device(
            model_id=None, tipo_equipo=None, tipo_equipo_efectivo="", modelo_marca_id=None,
        )])
        self.assertEqual(row["id"], 17095)

    def test_un_legacy_desconocido_no_se_descarta_al_declarar_otro_equipo(self):
        self.conflict(
            [device(tipo_equipo=None, tipo_equipo_efectivo="")],
            "DEVICE_IDENTITY_AMBIGUOUS", otro_equipo_mismo_ns=True,
        )

    def test_completar_serie_no_ocupa_otra_ficha_de_ese_tipo(self):
        self.conflict(
            [device(numero_serie=""), device(id=29368, numero_interno="")],
            "NS_MG_MISMATCH", numero_interno="3358",
        )

    def test_completar_tipo_legacy_no_ocupa_otra_ficha(self):
        self.conflict(
            [device(tipo_equipo=None, tipo_equipo_efectivo=""), device(id=29368, numero_interno="")],
            "NS_MG_MISMATCH", device_id=17095,
        )

    def test_completar_mg_no_toma_el_de_otra_ficha(self):
        self.conflict(
            [device(numero_interno=""), device(id=29368, numero_serie="OTRA")],
            "NS_MG_MISMATCH", device_id=17095, numero_interno="3358",
        )

    def test_mg_ajeno_no_se_presta_al_accesorio_con_misma_serie(self):
        self.conflict(
            [device()], "DEVICE_DATA_MISMATCH", tipo_equipo="Calentador humidificador",
            numero_interno="3358", otro_equipo_mismo_ns=True,
        )

    def test_ficha_cpap_con_modelo_tipado_como_humidificador_se_puede_ingresar(self):
        # BMC «CPAP G1»: el catálogo dice calentador humidificador y la ficha, CPAP.
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP",
            modelo_tipo_equipo="Calentador humidificador",
        )
        for changes in ({"device_id": 17095}, {"numero_interno": "MG 3358"}):
            with self.subTest(**changes):
                row = self.resolve([cpap], tipo_equipo="Calentador humidificador", **changes)
                self.assertEqual(row["id"], 17095)
                self.assertIn("modelo_tipo_equipo", self.query.call_args.args[0])

    def test_cambiar_el_modelo_de_la_ficha_sigue_avisando_modelo_y_tipo(self):
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP",
            modelo_tipo_equipo="Calentador humidificador",
        )
        payload = self.conflict(
            [cpap], "DEVICE_DATA_MISMATCH",
            device_id=17095, modelo_id=99, tipo_equipo="Calentador humidificador",
        )
        self.assertEqual(set(payload["fields"]), {"modelo_id", "tipo_equipo"})

    def test_un_tipo_distinto_al_del_modelo_se_sigue_comparando(self):
        cpap = device(tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP", modelo_tipo_equipo="CPAP")
        payload = self.conflict(
            [cpap], "DEVICE_DATA_MISMATCH", device_id=17095, tipo_equipo="Calentador humidificador",
        )
        self.assertIn("tipo_equipo", payload["fields"])

    def test_sin_mg_la_serie_y_el_modelo_encuentran_la_misma_ficha(self):
        # El 25/11/2026 sacarle el MG al CPAP creó una ficha nueva cargada como humidificador.
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP",
            modelo_tipo_equipo="Calentador humidificador",
        )
        row = self.resolve([cpap], tipo_equipo="Calentador humidificador")
        self.assertEqual(row["id"], 17095)

    def test_otro_equipo_con_la_serie_del_cpap_sigue_siendo_una_ficha_nueva(self):
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP",
            modelo_tipo_equipo="Calentador humidificador",
        )
        self.assertIsNone(self.resolve(
            [cpap], tipo_equipo="Calentador humidificador", otro_equipo_mismo_ns=True,
        ))

    def test_el_humidificador_del_mismo_modelo_se_sigue_eligiendo_por_su_tipo(self):
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP",
            modelo_tipo_equipo="Calentador humidificador",
        )
        humidifier = device(
            id=29368, numero_interno="", tipo_equipo="Calentador humidificador",
            tipo_equipo_efectivo="Calentador humidificador",
            modelo_tipo_equipo="Calentador humidificador",
        )
        row = self.resolve([cpap, humidifier], tipo_equipo="Calentador humidificador")
        self.assertEqual(row["id"], 29368)

    def test_serie_compartida_con_otro_modelo_no_adopta_la_ficha(self):
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP", modelo_tipo_equipo="CPAP",
        )
        self.assertIsNone(self.resolve(
            [cpap], modelo_id=1087, tipo_equipo="Calentador humidificador",
        ))

    def test_otro_equipo_no_toma_el_mg_ajeno_aunque_coincida_el_modelo(self):
        cpap = device(
            tipo_equipo="CPAP", tipo_equipo_efectivo="CPAP",
            modelo_tipo_equipo="Calentador humidificador",
        )
        self.conflict(
            [cpap], "DEVICE_DATA_MISMATCH", tipo_equipo="Calentador humidificador",
            numero_interno="3358", otro_equipo_mismo_ns=True,
        )

    def test_una_serie_nueva_devuelve_alta_nueva(self):
        self.assertIsNone(self.resolve([]))

    def test_aliases_serial_internal_number_y_control_se_conservan(self):
        query = Mock(return_value=[device()])
        row = resolve_ingreso_device(
            {"serial": "m15b-1109 0004", "internalNumber": "3358"},
            query=query, tipo_equipo="Monitor multiparametrico",
        )
        self.assertEqual(row["id"], 17095)
        query = Mock(return_value=[device(n_de_control="CTRL 1")])
        row = resolve_ingreso_device(
            {"numero_control": "CTRL1"}, query=query, allow_control=True,
        )
        self.assertEqual(row["id"], 17095)

    def test_tipo_no_aproxima_dos_tipos_realmente_distintos(self):
        self.assertNotEqual(equipment_type_key("CPAP"), equipment_type_key("Calentador humidificador"))
