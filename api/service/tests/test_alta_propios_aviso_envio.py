"""El aviso a patrimonio del alta de equipos propios, con la cola de correos simulada."""
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from service.patrimonial_notifications import XLSX_CONTENT_TYPE, notify_alta_propios_email


def _alta(cantidad):
    return {
        "empresa": "MG BIO",
        "empresa_key": "MGBIO",
        "articulo": "1104011",
        "articulo_descripcion": "BPAP BMC G3 B30VT",
        "tipo_equipo": "BPAP",
        "marca": "BMC",
        "modelo": "G3 B30VT",
        "variante": "",
        "origen": "VAL",
        "destino": "STL",
        "ubicacion": "Estantería de Alquiler",
        "lote_id": 12,
        "lote": "NEXORA-LOTE-12",
        "equipos": [
            {"device_id": 100 + i, "numero_serie": f"B3CBE40705{i}", "numero_interno": f"MG 798{i}", "accion": "transferir"}
            for i in range(cantidad)
        ],
    }


PEDIDO = SimpleNamespace(user=SimpleNamespace(nombre="Lautaro", email="lautaro@example.com"))


@override_settings(
    BAJA_NOTIFY_RECIPIENTS=["patrimonio@example.com"],
    PATRIMONIAL_NOTIFY_RECIPIENTS=[],
    PUBLIC_WEB_URL="https://nexora.example",
    EMAIL_LEGAL_FOOTER="",
)
@patch("service.patrimonial_notifications.summarize_email_deliveries", return_value={"status": "queued", "detail": "en cola"})
@patch("service.patrimonial_notifications.queue_notification_email", return_value={"delivery_ids": [7]})
@patch("service.patrimonial_notifications.filter_email_recipients_by_preference", side_effect=lambda key, emails: emails)
class NotifyAltaPropiosTests(SimpleTestCase):
    def test_un_lote_va_a_patrimonio_con_la_tabla_y_la_planilla(self, filtro, encolar, resumen):
        resultado = notify_alta_propios_email(PEDIDO, alta=_alta(3))

        filtro.assert_called_once_with("alta_patrimonial", ["patrimonio@example.com"])
        kwargs = encolar.call_args.kwargs
        self.assertEqual(kwargs["notification_key"], "alta_patrimonial")
        self.assertEqual(kwargs["dedupe_key"], "alta_propios:lote:12")
        self.assertEqual(kwargs["recipients"], ["patrimonio@example.com"])
        self.assertEqual(kwargs["subject"], "Notificación de alta de 3 equipos propios - MG BIO - BMC G3 B30VT")
        self.assertIn("B3CBE407050\tMG 7980", kwargs["body"])
        self.assertIn("Registrado por: Lautaro (lautaro@example.com)", kwargs["body"])
        self.assertIn("https://nexora.example/equipos", kwargs["body"])
        self.assertIn("<table", kwargs["html_body"])
        planilla = kwargs["inline_attachment"]
        self.assertEqual(planilla["content_type"], XLSX_CONTENT_TYPE)
        self.assertTrue(planilla["filename"].startswith("alta-equipos-propios-mgbio-"))

        from openpyxl import load_workbook

        hoja = load_workbook(BytesIO(planilla["content"])).active
        self.assertEqual(hoja.max_row, 4)
        self.assertEqual(resultado["status"], "queued")
        self.assertEqual(resultado["event"], "alta_propios")
        self.assertEqual(resultado["deliveryIds"], [7])
        self.assertEqual(resultado["recipients"], ["patrimonio@example.com"])

    def test_un_solo_equipo_va_sin_planilla(self, filtro, encolar, resumen):
        notify_alta_propios_email(PEDIDO, alta=_alta(1))
        kwargs = encolar.call_args.kwargs
        self.assertIsNone(kwargs["inline_attachment"])
        self.assertEqual(kwargs["subject"], "Notificación de alta de equipo propio - MG 7980 - MG BIO")

    def test_sin_destinatarios_no_encola_y_lo_dice(self, filtro, encolar, resumen):
        filtro.side_effect = lambda key, emails: []
        resultado = notify_alta_propios_email(PEDIDO, alta=_alta(2))
        encolar.assert_not_called()
        self.assertEqual(resultado["status"], "sin_destinatarios")
