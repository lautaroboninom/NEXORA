import os
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from service.repuestos_bejerman_reader import read_bejerman_rows


@override_settings(BEJERMAN_WSDL_URL='https://sdk/Bejerman-SDK-WS-TEST/EFlexSDK_Service.svc',
                   BEJERMAN_REPUESTOS_SQL_ENV='TEST', BEJERMAN_REPUESTOS_SQL_DATABASE='SBDPSEP')
class RepuestosEnvironmentTests(SimpleTestCase):
    def test_test_nunca_utiliza_base_legal_por_error_de_configuracion(self):
        with override_settings(BEJERMAN_REPUESTOS_SQL_DATABASE='SBDASEP'), self.assertRaises(ValueError):
            read_bejerman_rows('SELECT 1')

    def test_desarrollo_no_admite_wsdl_productivo(self):
        with patch.dict(os.environ, {'DJANGO_SETTINGS_MODULE': 'app.settings'}), \
                override_settings(BEJERMAN_WSDL_URL='https://sdk/Bejerman-SDK-WS/EFlexSDK_Service.svc'), \
                self.assertRaises(ValueError):
            read_bejerman_rows('SELECT 1')

    def test_lector_rechaza_mutaciones_incluso_select_into(self):
        for sql in ('UPDATE tabla SET campo=1', 'SELECT * INTO nueva FROM tabla', 'SELECT 1; DELETE FROM tabla'):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                read_bejerman_rows(sql)

    def test_destino_explicito_test_y_resultado_completo(self):
        def reader(sql, **kwargs):
            self.assertIn('[SBDPSEP].dbo.Articulos', sql)
            kwargs['outcome']['status'] = 'success'
            return [{'codigo': '00120'}]
        with patch('service.bejerman_delivery._remote_bejerman_sql_csv', side_effect=reader):
            self.assertEqual(read_bejerman_rows('SELECT codigo FROM {database}.dbo.Articulos'), [{'codigo': '00120'}])
