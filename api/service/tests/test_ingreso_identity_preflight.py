"""Recepción y preflight identifican la misma ficha; no conectan a bases ni SDK."""

from unittest.mock import patch

from django.test import SimpleTestCase

from service.bejerman_ris import (
    _context_from_payload,
    _device_from_payload_equipment,
    _open_ingreso_for_equipment,
)
from service.device_identity import DeviceIdentityConflict


DEVICE = {
    "id": 17095,
    "customer_id": 71,
    "marca_id": 8,
    "model_id": 93,
    "tipo_equipo": "Monitor multiparamétrico",
    "tipo_equipo_efectivo": "Monitor multiparamétrico",
    "modelo": "M3",
    "marca": "EDAN",
    "numero_serie": "M15B11090004",
    "numero_interno": "MG 3358",
    "alquilado": True,
    "alquiler_a": "ALCLA",
    "variante": "",
}


class IngresoIdentityPreflightTest(SimpleTestCase):
    def _equipment(self, **extra):
        return {
            "device_id": 17095,
            "numero_serie": "M15B11090004",
            "marca_id": 8,
            "modelo_id": 93,
            "tipo_equipo": "Monitor multiparametrico",
            **extra,
        }

    def _lookup(self, equipment, rows):
        with (
            patch("service.bejerman_ris._table_exists", return_value=True),
            patch("service.bejerman_ris.q", return_value=rows),
        ):
            return _device_from_payload_equipment(equipment)

    def test_preflight_conserva_ficha_elegida_aunque_haya_duplicado_mas_reciente(self):
        duplicate = {**DEVICE, "id": 29368, "numero_interno": "", "alquilado": False}
        row = self._lookup(self._equipment(), [DEVICE, duplicate])
        self.assertEqual(row["device_id"], 17095)
        self.assertEqual(row["numero_interno"], "MG 3358")
        self.assertTrue(row["alquilado"])
        self.assertEqual(row["device_customer_id"], 71)

    def test_preflight_no_elige_la_ultima_ficha_si_la_serie_es_ambigua(self):
        duplicate = {**DEVICE, "id": 29368, "tipo_equipo_efectivo": "Monitor multiparametrico"}
        equipment = self._equipment()
        equipment.pop("device_id")
        with self.assertRaises(DeviceIdentityConflict) as caught:
            self._lookup(equipment, [DEVICE, duplicate])
        self.assertEqual(caught.exception.payload["conflict_type"], "DEVICE_IDENTITY_AMBIGUOUS")

    def test_preflight_separa_accesorio_con_serie_compartida(self):
        cpap = {**DEVICE, "id": 11, "tipo_equipo_efectivo": "CPAP", "numero_interno": ""}
        humidifier = {**DEVICE, "id": 12, "tipo_equipo_efectivo": "Calentador humidificador", "numero_interno": ""}
        equipment = self._equipment(device_id=12, tipo_equipo="Calentador humidificador")
        row = self._lookup(equipment, [cpap, humidifier])
        self.assertEqual(row["device_id"], 12)

    def test_preflight_admite_humidificador_nuevo_con_la_serie_del_cpap(self):
        cpap = {**DEVICE, "id": 11, "tipo_equipo_efectivo": "CPAP", "numero_interno": ""}
        equipment = self._equipment(tipo_equipo="Calentador humidificador")
        equipment.pop("device_id")
        self.assertIsNone(self._lookup(equipment, [cpap]))

    def test_preflight_reutiliza_humidificador_con_indicador_de_otro_equipo(self):
        cpap = {**DEVICE, "id": 11, "tipo_equipo_efectivo": "CPAP", "numero_interno": ""}
        humidifier = {**DEVICE, "id": 12, "tipo_equipo_efectivo": "Calentador humidificador", "numero_interno": ""}
        equipment = self._equipment(tipo_equipo="Calentador humidificador", otro_equipo_mismo_ns=True)
        equipment.pop("device_id")
        self.assertEqual(self._lookup(equipment, [cpap, humidifier])["device_id"], 12)
        # Recepción agrega el ID resuelto antes de volver a validar el RIS.
        self.assertEqual(self._lookup({**equipment, "device_id": 12}, [cpap, humidifier])["device_id"], 12)

    def _context(self, equipment, rows):
        customer = {"customer_id": 71, "customer_name": "ALCLA", "customer_code": "ALCLA"}
        model = {
            "model_id": 93, "marca_id": 8, "marca": "EDAN", "modelo": "M3",
            "tipo_equipo": "Monitor multiparametrico",
        }
        payload = {
            "cliente": {"id": 71}, "equipo": equipment, "motivo": "reparacion",
            "fecha_ingreso": "2026-10-20",
        }
        with (
            patch("service.bejerman_ris._customer_from_payload", return_value=customer),
            patch("service.bejerman_ris._model_from_payload", return_value=model),
            patch("service.bejerman_ris._table_exists", return_value=True),
            patch("service.bejerman_ris.q", return_value=rows),
        ):
            return _context_from_payload(payload)

    def test_contexto_preserva_tipo_guardado_y_mg_del_equipo_encontrado(self):
        context, issues = self._context(self._equipment(), [DEVICE])
        self.assertEqual(issues, [])
        self.assertEqual(context["device_id"], 17095)
        self.assertEqual(context["tipo_equipo"], "Monitor multiparamétrico")
        self.assertEqual(context["numero_interno"], "MG 3358")
        self.assertTrue(context["alquilado"])

    def test_discrepancia_de_modelo_devuelve_accion_revisar_ficha_sin_continuar(self):
        context, issues = self._context(self._equipment(modelo_id=94), [DEVICE])
        self.assertIsNone(context)
        self.assertEqual(issues[0]["code"], "DEVICE_DATA_MISMATCH")
        self.assertEqual(issues[0]["fix"]["type"], "device_identity_conflict")
        self.assertEqual(issues[0]["fix"]["device_id"], 17095)

    def test_os_abierta_se_encuentra_pese_a_diferencias_de_tilde(self):
        rows = [
            {"id": 30200, "tipo_equipo": "Calentador humidificador"},
            {"id": 30100, "tipo_equipo": "Monitor multiparamétrico"},
        ]
        with patch("service.bejerman_ris.q", return_value=rows):
            row = _open_ingreso_for_equipment("M15B11090004", "MONITOR MULTIPARAMETRICO")
        self.assertEqual(row["id"], 30100)

    def test_os_abierta_de_otro_tipo_no_bloquea_la_serie_compartida(self):
        for tipo_existente, tipo_ingresado in (
            ("CPAP", "Calentador humidificador"),
            ("Monitor multiparamétrico", "Bomba de infusión"),
            ("Concentrador de oxígeno", "Ventilador"),
        ):
            with self.subTest(existente=tipo_existente, ingresado=tipo_ingresado):
                existing = {**DEVICE, "tipo_equipo": tipo_existente, "tipo_equipo_efectivo": tipo_existente}
                equipment = self._equipment(tipo_equipo=tipo_ingresado)
                equipment.pop("device_id")
                self.assertIsNone(self._lookup(equipment, [existing]))
                with patch("service.bejerman_ris.q", return_value=[{"id": 30100, "tipo_equipo": tipo_existente}]):
                    row = _open_ingreso_for_equipment(DEVICE["numero_serie"], tipo_ingresado)
                self.assertIsNone(row)
