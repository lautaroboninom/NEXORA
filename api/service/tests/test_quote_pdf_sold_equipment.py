from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import fitz
from django.test import SimpleTestCase

from service.pdf import _draw_equipment_panel, _is_device_sold, render_quote_pdf


BASE_HEAD = {
    "ingreso_id": 29937,
    "quote_version_num": 1,
    "quote_id": None,
    "cliente": "NOVAMED S.A.",
    "cliente_razon_social": "NOVAMED S.A.",
    "cliente_alias_interno": "",
    "cliente_cuit": "30710659768",
    "cliente_contacto": "",
    "cliente_telefono": "+54 9 11 5876-1956",
    "cliente_telefono_2": "+54 9 11 5876-1956",
    "cliente_email": "",
    "propietario_nombre": "",
    "propietario_doc": "",
    "propietario_contacto": "",
    "fecha_emitido": datetime(2026, 11, 5, 16, 0, 0),
    "marca": "LONGFIAN",
    "modelo": "JAY-5",
    "equipo": "Concentrador de oxígeno",
    "equipo_variante": "",
    "numero_serie": "MZJ5S121695",
    "numero_interno": "MG 4746",
    "remito_ingreso": "RIS R 00004-00005617",
    "etiq_ok": True,
    "garantia": False,
    "garantia_reparacion": True,
    "garantia_vence": None,
    "motivo": "reparación",
    "informe_preliminar": "no se detecto ninguna falla durante el control de funcionamiento",
    "accesorios": "",
    "descripcion_problema": "",
    "trabajos_realizados": "Revisión técnica",
    "subtotal": Decimal("0"),
    "iva_21": Decimal("0"),
    "total": Decimal("0"),
    "forma_pago": "30 F.F.",
    "plazo_entrega_txt": "< 5 DÍAS HÁBILES",
    "garantia_txt": "90 DÍAS",
    "mant_oferta_txt": "7 DÍAS",
    "mg_estado": "activo",
    "mg_inactivo_venta": False,
    "mg_venta_fecha": None,
    "fecha_venta": None,
    "ingreso_estado": "ingresado",
}


def _head(**overrides):
    head = dict(BASE_HEAD)
    head.update(overrides)
    return head


class QuotePdfSoldEquipmentTest(SimpleTestCase):
    def _render(self, head):
        with patch("service.pdf.LOGO_PATH", ""), \
             patch("service.pdf._logo_path_for_company", return_value=""), \
             patch("service.pdf._get_empresa_facturar", return_value=""), \
             patch("service.pdf._q", return_value=[]), \
             patch("service.pdf._get_data", return_value=(head, [])):
            filename, pdf = render_quote_pdf(head["ingreso_id"])
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            text = "\n".join(page.get_text() for page in doc)
        return filename, text

    def test_sold_equipment_by_mg_estado_omits_mg_code_and_label(self):
        head = _head(mg_estado="inactivo_venta")
        filename, text = self._render(head)

        self.assertEqual(filename, "OS 29937-1 NOVAMED S.A.pdf")
        self.assertIn("MZJ5S121695", text)
        self.assertNotIn("MG 4746", text)
        self.assertIn("Número Serie", text)
        self.assertNotIn("Número Serie | Número interno", text)

    def test_sold_equipment_by_mg_inactivo_venta_flag(self):
        head = _head(mg_inactivo_venta=True)
        filename, text = self._render(head)

        self.assertIn("MZJ5S121695", text)
        self.assertNotIn("MG 4746", text)
        self.assertNotIn("Número Serie | Número interno", text)

    def test_sold_equipment_by_mg_venta_fecha(self):
        head = _head(mg_venta_fecha=datetime(2026, 10, 15, 12, 0, 0))
        filename, text = self._render(head)

        self.assertIn("MZJ5S121695", text)
        self.assertNotIn("MG 4746", text)
        self.assertNotIn("Número Serie | Número interno", text)

    def test_sold_equipment_by_sale_ticket_state(self):
        head = _head(ingreso_estado="vendido_entregado")
        filename, text = self._render(head)

        self.assertIn("MZJ5S121695", text)
        self.assertNotIn("MG 4746", text)

    def test_active_own_equipment_preserves_mg_code(self):
        head = _head(mg_estado="activo")
        filename, text = self._render(head)

        self.assertEqual(filename, "OS 29937-1 NOVAMED S.A. - MG 4746.pdf")
        self.assertIn("MZJ5S121695", text)
        self.assertIn("MG 4746", text)
        self.assertIn("Número Serie | Número interno", text)

    def test_regular_customer_equipment_without_mg(self):
        head = _head(numero_interno="", mg_estado="activo")
        filename, text = self._render(head)

        self.assertEqual(filename, "OS 29937-1 NOVAMED S.A.pdf")
        self.assertIn("MZJ5S121695", text)
        self.assertIn("Número Serie", text)
        self.assertNotIn("Número Serie | Número interno", text)

    def test_is_device_sold_helper(self):
        self.assertFalse(_is_device_sold({}))
        self.assertFalse(_is_device_sold({"mg_estado": "activo"}))
        self.assertTrue(_is_device_sold({"mg_estado": "inactivo_venta"}))
        self.assertTrue(_is_device_sold({"mg_inactivo_venta": True}))
        self.assertTrue(_is_device_sold({"vendido": True}))
        self.assertTrue(_is_device_sold({"mg_venta_fecha": datetime.now()}))
        self.assertTrue(_is_device_sold({"fecha_venta": datetime.now()}))
        self.assertTrue(_is_device_sold({"ingreso_estado": "vendido_entregado"}))
        self.assertTrue(_is_device_sold({"ingreso_estado": "vendido_pendiente_entrega"}))
