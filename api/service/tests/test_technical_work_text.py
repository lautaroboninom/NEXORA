from django.test import SimpleTestCase

from service.technical_interventions import work_text


class TechnicalWorkTextTests(SimpleTestCase):
    def test_unit_items_omit_quantity_and_keep_technical_notes(self):
        snapshot = {'items': [
            dict(tipo='trabajo', descripcion='Revisión técnica', cantidad_prevista=1,
                 cantidad_realizada=1, observaciones='Verificar antes de entregar.'),
            dict(tipo='repuesto', descripcion='Filtro', cantidad_prevista=1,
                 cantidad_realizada=1, observaciones=''),
        ], 'observaciones': 'Prueba de funcionamiento.'}
        expected = ('• Revisión técnica. Verificar antes de entregar.\n'
                    '• Reemplazo de Filtro\nPrueba de funcionamiento.')
        self.assertEqual(work_text(snapshot), expected)
        self.assertEqual(work_text(snapshot, actual=True), expected)

    def test_only_quantities_above_one_are_shown(self):
        for kind in ['trabajo', 'repuesto']:
            for quantity, suffix in [('0.5', ''), ('1.00', ''), ('1.5', ' (cantidad: 1.5)'), ('2.00', ' (cantidad: 2)')]:
                with self.subTest(kind=kind, quantity=quantity):
                    snapshot = {'items': [dict(tipo=kind, descripcion='Concepto',
                        cantidad_prevista=quantity, cantidad_realizada=quantity)]}
                    label = 'Reemplazo de Concepto' if kind == 'repuesto' else 'Concepto'
                    self.assertEqual(work_text(snapshot), f'• {label}{suffix}')
                    self.assertEqual(work_text(snapshot, actual=True), f'• {label}{suffix}')

    def test_parts_measured_by_length_always_show_centimeters(self):
        for quantity, suffix in [('0.07', ' (7 cm)'), ('1.00', ' (100 cm)'), ('0.5', ' (50 cm)')]:
            with self.subTest(quantity=quantity):
                snapshot = {'items': [dict(tipo='repuesto', descripcion='Manguera silicona', unidad_medida='metro',
                    cantidad_prevista=quantity, cantidad_realizada=quantity)]}
                self.assertEqual(work_text(snapshot), f'• Reemplazo de Manguera silicona{suffix}')
        snapshot = {'items': [dict(tipo='repuesto', descripcion='Tamiz', unidad_medida='kilo',
            cantidad_prevista='0.5', cantidad_realizada='0.5')]}
        self.assertEqual(work_text(snapshot), '• Reemplazo de Tamiz (0,5 kg)')

    def test_actual_work_uses_installed_quantity_and_omits_unfinished_work(self):
        snapshot = {'items': [
            dict(tipo='trabajo', descripcion='Revisión técnica', cantidad_prevista=1, cantidad_realizada=0),
            dict(tipo='repuesto', descripcion='Filtro', cantidad_prevista=2, cantidad_realizada=1),
        ]}
        self.assertIn('Reemplazo de Filtro (cantidad: 2)', work_text(snapshot))
        self.assertEqual(work_text(snapshot, actual=True), '• Reemplazo de Filtro')

    def test_part_traceability_is_included_in_the_work_text(self):
        snapshot = {'items': [
            dict(tipo='repuesto', descripcion='Placa principal', cantidad_prevista=1,
                 cantidad_realizada=1, lote_numero_serie='SN-5400-18249', observaciones=''),
        ]}
        self.assertEqual(work_text(snapshot, actual=True),
                         '• Reemplazo de Placa principal. Lote o N.º de serie: SN-5400-18249')
