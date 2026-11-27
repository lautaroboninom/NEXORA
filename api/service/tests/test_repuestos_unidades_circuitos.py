"""La unidad de medida en la resolución de solicitudes y en la lectura del maestro de Bejerman."""
from decimal import Decimal

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from service.repuestos_bejerman_sync import clase_unidades
from service.views.technical_interventions_views import _resolved_quantity


def solicitud(cantidad, unidad):
    return {"cantidad": Decimal(str(cantidad)), "unidad": unidad}


class ResolverSolicitudTests(SimpleTestCase):
    def test_un_largo_pedido_en_cm_entra_en_metros(self):
        self.assertEqual(_resolved_quantity(solicitud(70, "cm"), {}, "metro"), Decimal("0.7"))

    def test_las_unidades_pasan_tal_cual(self):
        self.assertEqual(_resolved_quantity(solicitud(2, "unidad"), {}, "unidad"), Decimal("2"))

    def test_unidades_contra_un_repuesto_por_largo_piden_los_cm(self):
        with self.assertRaises(ValidationError) as ctx:
            _resolved_quantity(solicitud(1, "unidad"), {}, "metro")
        self.assertIn("La solicitud pide 1 unidad. Este repuesto se mide por largo", str(ctx.exception.detail))
        # El jefe indica los cm al resolver.
        self.assertEqual(_resolved_quantity(solicitud(1, "unidad"), {"cantidad": "7", "unidad": "cm"}, "metro"),
                         Decimal("0.07"))

    def test_cm_contra_un_repuesto_por_unidades_piden_la_cantidad(self):
        with self.assertRaises(ValidationError) as ctx:
            _resolved_quantity(solicitud(70, "cm"), {}, "unidad")
        self.assertIn("La solicitud pide 70 cm. Este repuesto se cuenta por unidades", str(ctx.exception.detail))

    def test_el_largo_indicado_va_en_centimetros_enteros(self):
        with self.assertRaises(ValidationError):
            _resolved_quantity(solicitud(1, "unidad"), {"cantidad": "6.5", "unidad": "cm"}, "metro")


class ClaseDelArticuloTests(SimpleTestCase):
    def test_metros_sin_segunda_unidad(self):
        self.assertEqual(clase_unidades({"clase": "MTS", "um1": "MT", "um2": ""}), ("MTS", "metro", False))

    def test_unidades_con_cajas_como_segunda_unidad(self):
        self.assertEqual(clase_unidades({"clase": "UNI", "um1": "UN", "um2": "CJ"}), ("UNI", "unidad", True))

    def test_sin_clase_no_pisa_la_unidad_de_la_ficha(self):
        self.assertEqual(clase_unidades({"codigo": "A"}), (None, None, None))
        self.assertEqual(clase_unidades({"clase": "ZZZ", "um1": "", "um2": ""}), ("ZZZ", None, None))
