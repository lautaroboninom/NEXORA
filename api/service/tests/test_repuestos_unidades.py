"""Unidad de medida de los repuestos: stock en la unidad de Bejerman, carga en centímetros."""
from decimal import Decimal

from django.test import SimpleTestCase

from service import repuestos_unidades as unidades


class UnidadesTests(SimpleTestCase):
    def test_un_largo_se_carga_en_cm_y_se_guarda_en_metros(self):
        self.assertEqual(unidades.a_stock(7, 'cm', 'metro'), Decimal('0.07'))
        self.assertEqual(unidades.a_carga(Decimal('0.07'), 'metro'), Decimal('7.00'))
        self.assertEqual(unidades.texto_cantidad(Decimal('0.07'), 'metro'), '7 cm')
        self.assertEqual(unidades.texto_cantidad(Decimal('1.00'), 'metro'), '100 cm')

    def test_el_largo_va_en_centimetros_enteros(self):
        with self.assertRaisesMessage(ValueError, 'centímetros enteros'):
            unidades.a_stock('6.5', 'cm', 'metro')

    def test_unidades_y_largos_no_se_mezclan(self):
        self.assertIsNone(unidades.a_stock(1, 'unidad', 'metro'))
        self.assertIsNone(unidades.a_stock(70, 'cm', 'unidad'))
        self.assertEqual(unidades.a_stock(2, 'unidad', 'unidad'), Decimal('2'))
        self.assertEqual(unidades.a_stock('0.5', 'unidad', 'kilo'), Decimal('0.5'))

    def test_textos_de_unidades_y_kilos(self):
        self.assertEqual(unidades.texto_cantidad(Decimal('2.00'), 'unidad'), '2')
        self.assertEqual(unidades.texto_cantidad(Decimal('0.5'), 'kilo'), '0,5 kg')
        # Una unidad desconocida o vacía cuenta como unidades.
        self.assertEqual(unidades.texto_cantidad(3, None), '3')

    def test_unidad_segun_la_clase_de_bejerman(self):
        self.assertEqual(unidades.desde_bejerman('MT'), 'metro')
        self.assertEqual(unidades.desde_bejerman(' kg '), 'kilo')
        self.assertEqual(unidades.desde_bejerman('UN'), 'unidad')
        self.assertEqual(unidades.desde_clase('MTS'), 'metro')
        self.assertEqual(unidades.desde_clase('UNI'), 'unidad')

    def test_segunda_unidad_en_cero_sin_segunda_unidad(self):
        self.assertEqual(unidades.cantidad_um2(Decimal('-0.07'), False), Decimal(0))
        self.assertEqual(unidades.cantidad_um2(Decimal('-2'), True), Decimal('-2'))
        # Si todavía no se leyó la clase, se conserva la conducta anterior: UM2 = UM1.
        self.assertEqual(unidades.cantidad_um2(Decimal('-2'), None), Decimal('-2'))
