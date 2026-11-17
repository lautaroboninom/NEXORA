"""Parte de pago vigente y compatibilidad con registros históricos.

Las nuevas entregas de reemplazo usan órdenes de cambio. Los registros anteriores se
preparan como fixtures explícitos; nunca mediante un POST que hoy se rechaza.
"""
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from service.auth import issue_token
from service.models import User
from service.permission_catalog import get_role_defaults
from service.tests.schema_helpers import apply_application_schema


class DeviceSwapPermissionDefaultsTest(SimpleTestCase):
    def test_recepcion_registra_sin_poder_cerrar_la_reparacion(self):
        defaults = get_role_defaults('recepcion')
        self.assertTrue(defaults['action.ingreso.device_swap'])
        self.assertFalse(defaults['action.ingreso.repair_transitions'])
        self.assertFalse(defaults['action.ingreso.edit_diagnosis'])

    def test_solo_los_roles_del_mostrador_tienen_el_permiso(self):
        for role in ('admin', 'jefe', 'jefe_veedor', 'supervisor', 'tecnico', 'cobranzas', 'logistica'):
            with self.subTest(role=role):
                self.assertEqual(get_role_defaults(role)['action.ingreso.device_swap'],
                                 role in ('admin', 'jefe', 'jefe_veedor', 'supervisor'))


@skipUnless(connection.vendor == 'postgresql', 'Requiere PostgreSQL')
@override_settings(PERMISSIONS_V2_ENABLED=True)
class DeviceSwapApiTest(TestCase):
    @classmethod
    def setUpClass(cls):
        # Los modelos operativos son unmanaged. El helper exige una base test_.
        apply_application_schema()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        suffix = uuid4().hex
        cls.tokens = {}
        for role in ('recepcion', 'tecnico', 'jefe'):
            user = User.objects.create(nombre=role, email=f'{role}-{suffix}@example.com',
                                       hash_pw='', rol=role, activo=True)
            cls.tokens[role] = issue_token(user)
        with connection.cursor() as cur:
            cur.execute('INSERT INTO customers (razon_social) VALUES (%s) RETURNING id',
                        [f'Cliente de pruebas {suffix}'])
            cls.customer_id = cur.fetchone()[0]
            cur.execute('SELECT id FROM customers WHERE LOWER(razon_social) LIKE %s ORDER BY id LIMIT 1',
                        ['%mg%bio%'])
            mg = cur.fetchone()
            if mg:
                cls.mg_owner_id = mg[0]
            else:
                cur.execute("INSERT INTO customers (razon_social) VALUES ('MG BIO SRL') RETURNING id")
                cls.mg_owner_id = cur.fetchone()[0]
            cur.execute("""INSERT INTO devices (customer_id, numero_serie, tipo_equipo)
                           VALUES (%s, %s, 'CPAP') RETURNING id""", [cls.customer_id, f'VIEJO-{suffix}'])
            cls.device_viejo = cur.fetchone()[0]
            cur.execute("""INSERT INTO devices (customer_id, numero_serie, numero_interno, tipo_equipo)
                           VALUES (%s, %s, 'MG 0500', 'CPAP') RETURNING id""",
                        [cls.mg_owner_id, f'NUEVO-{suffix}'])
            cls.device_nuevo = cur.fetchone()[0]
            cls.serial_nuevo = f'NUEVO-{suffix}'
            cur.execute("""INSERT INTO ingresos (device_id, estado, motivo, presupuesto_estado)
                           VALUES (%s, 'reparado', 'reparación', 'no_aplica') RETURNING id""", [cls.device_viejo])
            cls.ingreso_id = cur.fetchone()[0]

    def setUp(self):
        self.client = APIClient()
        self.url = f'/api/ingresos/{self.ingreso_id}/cambio-equipo/'
        self._auth('jefe')
        for target in ('service.views.ingresos_views._notify_estado_patrimonial',
                       'service.bejerman_sync.enqueue_stock_venta_for_ingreso',
                       'service.bejerman_sync.enqueue_stock_baja_for_ingreso'):
            patcher = patch(target, return_value={'status': 'pending'})
            self.addCleanup(patcher.stop)
            mocked = patcher.start()
            if 'venta' in target:
                self.mock_venta = mocked
            elif 'baja' in target:
                self.mock_baja = mocked

    def _auth(self, role):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.tokens[role]}')

    def _row(self):
        with connection.cursor() as cur:
            cur.execute('''SELECT i.estado::text, i.resolucion, i.serial_cambio, i.device_cambio_id,
                                  i.cambio_destino_viejo, i.cambio_sin_entrega, i.cliente_original_id,
                                  d.customer_id, d.numero_interno
                             FROM ingresos i JOIN devices d ON d.id=i.device_id WHERE i.id=%s''',
                        [self.ingreso_id])
            return dict(zip([col[0] for col in cur.description], cur.fetchone()))

    def _post(self, *, status=200, **body):
        response = self.client.post(self.url, {'sin_entrega': True, **body}, format='json')
        self.assertEqual(response.status_code, status, response.data)
        return response

    def _legacy(self, *, destino='pendiente', sin_entrega=False, resolucion='cambio'):
        with connection.cursor() as cur:
            cur.execute('''UPDATE ingresos SET resolucion=%s, device_cambio_id=%s, serial_cambio=%s,
                            cambio_destino_viejo=%s, cambio_sin_entrega=%s, cambio_fecha=now() WHERE id=%s''',
                        [resolucion, None if sin_entrega else self.device_nuevo,
                         None if sin_entrega else f'{self.serial_nuevo} | MG 0500',
                         destino, sin_entrega, self.ingreso_id])

    def _order(self, *, aplicada=False):
        order_id = uuid4().hex
        with connection.cursor() as cur:
            cur.execute('''INSERT INTO delivery_orders
                           (id, order_number, customer_id, delivery_type, company_key)
                           VALUES (%s,%s,%s,'swap','SEPID')''',
                        [order_id, f'CE-{order_id}', self.customer_id])
            cur.execute('''INSERT INTO delivery_order_received_devices
                           (id,order_id,ingreso_id,device_id,destino,applied_at,applied_remito_number)
                           VALUES (%s,%s,%s,%s,'venta',CASE WHEN %s THEN now() ELSE NULL END,%s)''',
                        [uuid4().hex, order_id, self.ingreso_id, self.device_viejo,
                         aplicada, 'RT-123' if aplicada else None])
        return order_id

    def _marcar_reparado(self):
        self._auth('jefe')
        with patch('service.views.ingresos_views.enqueue_stock_transfer_for_ingreso'):
            response = self.client.post(f'/api/ingresos/{self.ingreso_id}/reparado/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def test_recepcion_registra_pendiente_sin_cambiar_el_dueno(self):
        self._auth('recepcion')
        response = self._post(destino_viejo='pendiente')
        self.assertTrue(response.data['cambio']['sin_entrega'])
        self.assertEqual(response.data['cambio']['origen'], 'parte_de_pago')
        self.assertEqual(self._row()['customer_id'], self.customer_id)
        self.assertIsNone(self._row()['device_cambio_id'])
        self.mock_venta.assert_not_called()
        self.mock_baja.assert_not_called()

    def test_sin_autenticacion_o_sin_permiso_no_se_registra(self):
        self.client.credentials()
        self._post(status=401)
        self._auth('tecnico')
        self._post(status=403)
        self.assertFalse(self._row()['cambio_sin_entrega'])

    def test_recepcion_no_define_un_destino_patrimonial(self):
        self._auth('recepcion')
        for destino in ('mg', 'venta', 'desguace'):
            with self.subTest(destino=destino):
                self._post(destino_viejo=destino, status=403)
        self.assertEqual(self._row()['customer_id'], self.customer_id)

    def test_destino_mg_lo_hace_propio_sin_cerrar_su_reparacion(self):
        self._post(destino_viejo='mg')
        row = self._row()
        self.assertEqual(row['customer_id'], self.mg_owner_id)
        self.assertEqual(row['cliente_original_id'], self.customer_id)
        self.assertEqual(row['estado'], 'reparado')
        self.assertIsNone(row['resolucion'])
        self.assertTrue(row['cambio_sin_entrega'])
        self.assertIsNone(row['serial_cambio'])
        self.mock_venta.assert_not_called()
        self.mock_baja.assert_not_called()

    def _ubicacion(self):
        with connection.cursor() as cur:
            cur.execute('''SELECT l.nombre FROM ingresos i LEFT JOIN locations l ON l.id = i.ubicacion_id
                            WHERE i.id=%s''', [self.ingreso_id])
            return cur.fetchone()[0]

    def test_destino_mg_con_la_os_reparada_pasa_a_la_estanteria(self):
        # La OS ya está reparada: nada más la iba a llevar a la estantería (OS 29312).
        with (
            patch('service.rental_shelf.enqueue_stock_transfer_for_ingreso',
                  return_value={'status': 'pending'}) as stl,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self._post(destino_viejo='mg')
        self.assertTrue(response.data['pase_estanteria'])
        stl.assert_called_once()
        self.assertEqual(self._ubicacion(), 'Estantería de Alquiler')

    def test_destino_mg_con_la_os_sin_terminar_sigue_en_el_taller(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE ingresos SET estado='diagnosticado' WHERE id=%s", [self.ingreso_id])
        with (
            patch('service.rental_shelf.enqueue_stock_transfer_for_ingreso') as stl,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self._post(destino_viejo='mg')
        self.assertFalse(response.data['pase_estanteria'])
        stl.assert_not_called()

    def test_se_define_el_destino_de_una_toma_pendiente(self):
        self._auth('recepcion')
        self._post(destino_viejo='pendiente')
        self._auth('jefe')
        self._post(destino_viejo='mg')
        self.assertEqual(self._row()['customer_id'], self.mg_owner_id)
        self.assertIsNone(self._row()['resolucion'])

    def test_numero_mg_opcional_se_normaliza_cuando_se_informa(self):
        self._post(destino_viejo='mg', numero_interno_mg='mg 77')
        self.assertEqual(self._row()['numero_interno'], 'MG 0077')

    def test_numero_mg_invalido_no_aplica_la_toma(self):
        response = self._post(destino_viejo='mg', numero_interno_mg='cualquiera', status=400)
        self.assertEqual(response.data['conflict_type'], 'MG_NUMERO_INTERNO_INVALIDO')
        self.assertEqual(self._row()['customer_id'], self.customer_id)

    def test_numero_mg_duplicado_no_aplica_la_toma(self):
        response = self._post(destino_viejo='mg', numero_interno_mg='MG 0500', status=409)
        self.assertEqual(response.data['conflict_type'], 'MG_DUPLICATE')
        self.assertFalse(self._row()['cambio_sin_entrega'])

    def test_venta_cierra_la_os_y_encola_solo_venta(self):
        self._post(destino_viejo='venta')
        self.assertEqual(self._row()['estado'], 'entregado')
        self.assertEqual(self._row()['customer_id'], self.mg_owner_id)
        self.mock_venta.assert_called_once()
        self.mock_baja.assert_not_called()

    def test_desguace_da_de_baja_y_encola_solo_desguace(self):
        self._post(destino_viejo='desguace')
        self.assertEqual(self._row()['estado'], 'baja')
        self.assertEqual(self._row()['customer_id'], self.mg_owner_id)
        self.mock_baja.assert_called_once()
        self.mock_venta.assert_not_called()

    def test_un_fallo_de_encolado_revierte_la_toma_completa(self):
        self.mock_venta.side_effect = RuntimeError('Falla simulada')
        with self.assertLogs('service.views.ingresos_views', level='ERROR'):
            response = self._post(destino_viejo='venta', status=409)
        self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_STOCK_NOT_QUEUED')
        self.assertEqual(self._row()['customer_id'], self.customer_id)
        self.assertIsNone(self._row()['cambio_destino_viejo'])

    def test_la_traza_nombra_una_parte_de_pago_sin_entrega(self):
        self._post(destino_viejo='pendiente')
        with connection.cursor() as cur:
            cur.execute('SELECT comentario FROM ingreso_events WHERE ticket_id=%s', [self.ingreso_id])
            comentarios = [row[0] for row in cur.fetchall()]
        self.assertTrue(any('Parte de pago sin entrega' in value for value in comentarios), comentarios)

    def test_el_get_devuelve_una_toma_sin_equipo_de_salida(self):
        self._post(destino_viejo='mg')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['sin_entrega'])
        self.assertEqual(response.data['equipo_entregado'], '')

    def test_las_entregas_de_reemplazo_dirigen_a_ordenes_sin_modificar_equipos(self):
        for payload in ({'destino_viejo': 'mg'}, {'device_id': self.device_nuevo},
                        {'device_id': self.device_viejo}, {'partida': 'NUEVA', 'article_code': '110001'},
                        {'sin_entrega': True, 'device_id': self.device_nuevo}):
            with self.subTest(payload=payload):
                response = self.client.post(self.url, payload, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_USE_ORDER')
        self.assertIsNone(self._row()['device_cambio_id'])

    def test_el_endpoint_viejo_de_candidatos_ya_no_existe(self):
        self.assertEqual(self.client.get(self.url + 'candidatos/').status_code, 404)

    def test_destino_invalido_no_graba(self):
        self._post(destino_viejo='al_tacho', status=400)
        self.assertFalse(self._row()['cambio_sin_entrega'])

    def test_no_se_toma_una_os_ya_entregada(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE ingresos SET estado='entregado' WHERE id=%s", [self.ingreso_id])
        response = self._post(destino_viejo='pendiente', status=409)
        self.assertEqual(response.data['conflict_type'], 'SWAP_INGRESO_NOT_ELIGIBLE')

    def test_presupuesto_aprobado_no_se_pisa_por_la_toma(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE ingresos SET presupuesto_estado='aprobado' WHERE id=%s", [self.ingreso_id])
        self._post(destino_viejo='mg', status=409)
        self.assertEqual(self._row()['customer_id'], self.customer_id)

    def test_deshacer_pendiente_limpia_la_marca_y_la_resolucion_de_cambio(self):
        self._post(destino_viejo='pendiente')
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(self._row()['cambio_sin_entrega'])
        self.assertIsNone(self._row()['resolucion'])

    def test_deshacer_pendiente_conserva_la_resolucion_de_taller(self):
        self._legacy(sin_entrega=True, resolucion='reparado')
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self._row()['resolucion'], 'reparado')
        self.assertFalse(self._row()['cambio_sin_entrega'])

    def test_deshacer_no_toca_una_os_sin_toma(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE ingresos SET resolucion='reparado' WHERE id=%s", [self.ingreso_id])
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self._row()['resolucion'], 'reparado')

    def test_una_toma_aplicada_no_se_puede_deshacer_ni_redefinir(self):
        self._post(destino_viejo='mg')
        before = self._row()
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_PATRIMONIO_APLICADO')
        response = self._post(destino_viejo='venta', status=409)
        self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_PATRIMONIO_APLICADO')
        self.assertEqual(self._row(), before)

    def test_la_toma_aplicada_sobrevive_a_marcar_reparado(self):
        self._post(destino_viejo='mg')
        self._marcar_reparado()
        self.assertEqual(self._row()['resolucion'], 'reparado')
        self.assertEqual(self._row()['cambio_destino_viejo'], 'mg')
        self.assertTrue(self._row()['cambio_sin_entrega'])
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 409, response.data)

    def test_el_historico_se_consulta_con_su_vinculo_y_snapshot(self):
        self._legacy()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['origen'], 'cambio')
        self.assertTrue(response.data['vinculado'])
        self.assertIn(self.serial_nuevo, response.data['equipo_entregado'])

    def test_el_historico_pendiente_se_limpia_al_reparar(self):
        self._legacy()
        self._marcar_reparado()
        self.assertIsNone(self._row()['device_cambio_id'])
        self.assertIsNone(self._row()['serial_cambio'])

    def test_el_historico_patrimonial_se_conserva_al_reparar(self):
        self._legacy(destino='mg')
        self._marcar_reparado()
        self.assertEqual(self._row()['device_cambio_id'], self.device_nuevo)
        self.assertEqual(self._row()['cambio_destino_viejo'], 'mg')

    def test_el_historico_pendiente_se_puede_deshacer(self):
        self._legacy()
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(self._row()['device_cambio_id'])

    def test_la_orden_pendiente_bloquea_toma_y_deshacer_desde_la_os(self):
        self._order()
        response = self._post(destino_viejo='mg', status=409)
        self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_IN_ORDER')
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_IN_ORDER')

    def test_el_get_identifica_la_orden_pendiente_sin_anticipar_su_aplicacion(self):
        order_id = self._order()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['origen'], 'orden')
        self.assertEqual(response.data['orden']['id'], order_id)
        self.assertFalse(response.data['orden']['aplicada'])

    def test_el_get_conserva_la_orden_aplicada_y_su_remito(self):
        self._order(aplicada=True)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['orden']['aplicada'])
        self.assertEqual(response.data['orden']['remito'], 'RT-123')
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 409, response.data)

    def test_la_entrega_se_bloquea_mientras_falta_definir_la_toma(self):
        self._post(destino_viejo='pendiente')
        response = self.client.post(f'/api/ingresos/{self.ingreso_id}/entregar/',
                                    {'remito_salida': '0004-00001234'}, format='json')
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data['conflict_type'], 'DEVICE_SWAP_PENDING')

    def test_la_entrega_del_historico_verifica_la_serie_y_no_encola_stock_cliente(self):
        self._legacy()
        for serial, expected in ((None, 400), ('OTRA-SERIE', 409), ('MG 0500', 200)):
            with self.subTest(serial=serial):
                payload = {'remito_salida': '0004-00001234'}
                if serial:
                    payload['serial_confirm'] = serial
                with patch('service.views.ingresos_views.enqueue_client_ready_transfer_for_ingreso') as transfer:
                    response = self.client.post(f'/api/ingresos/{self.ingreso_id}/entregar/',
                                                payload, format='json')
                self.assertEqual(response.status_code, expected, response.data)
                transfer.assert_not_called()

    def test_el_parque_propio_sigue_su_circuito_de_stock(self):
        from service.views.ingresos_views import ingreso_tiene_cambio_de_equipo
        self._post(destino_viejo='mg')
        self.assertFalse(ingreso_tiene_cambio_de_equipo(self.ingreso_id))

    def test_venta_y_desguace_conservan_el_corte_de_stock_de_cliente(self):
        from service.views.ingresos_views import ingreso_tiene_cambio_de_equipo
        for destino in ('venta', 'desguace'):
            with self.subTest(destino=destino):
                self._legacy(destino=destino, sin_entrega=True, resolucion='reparado')
                self.assertTrue(ingreso_tiene_cambio_de_equipo(self.ingreso_id))

    def _aplicar_orden(self, order_id):
        from service.delivery_order_swaps import apply_swap_after_remito

        order = {'id': order_id, 'orderNumber': f'CE-{order_id}', 'deliveryType': 'swap',
                 'customerId': self.customer_id, 'companyKey': 'SEPID'}
        # Los equipos vendidos pertenecen al otro lado del cambio. Esta fixture prueba
        # la recepción real en DB, sin consultar catálogo ni registrar ventas externas.
        with patch('service.delivery_order_swaps.get_delivery_order', return_value=order), \
                patch('service.delivery_order_swaps.register_delivered_devices', return_value=[]):
            return apply_swap_after_remito([order_id], None, None, 'RT-123')[0]

    def test_la_toma_de_la_orden_se_aplica_con_el_rt_y_es_idempotente(self):
        order_id = self._order()
        self.assertEqual(self._row()['customer_id'], self.customer_id)
        first = self._aplicar_orden(order_id)
        self.assertEqual(len(first['applied']), 1)
        self.assertEqual(first['failed'], [])
        self.assertEqual(self._row()['customer_id'], self.mg_owner_id)
        self.assertEqual(self._row()['estado'], 'entregado')
        second = self._aplicar_orden(order_id)
        self.assertEqual(second['applied'], [])
        self.mock_venta.assert_called_once()
        with connection.cursor() as cur:
            cur.execute('''SELECT applied_remito_number, apply_attempts, applied_at IS NOT NULL
                             FROM delivery_order_received_devices WHERE order_id=%s''', [order_id])
            self.assertEqual(cur.fetchone(), ('RT-123', 1, True))

    def test_la_toma_fallida_de_la_orden_se_revierte_y_se_puede_reintentar(self):
        order_id = self._order()
        self.mock_venta.side_effect = RuntimeError('Falla simulada de stock')
        with self.assertLogs('service.delivery_order_swaps', level='ERROR'):
            failed = self._aplicar_orden(order_id)
        self.assertEqual(failed['applied'], [])
        self.assertEqual(len(failed['failed']), 1)
        self.assertEqual(self._row()['customer_id'], self.customer_id)
        self.assertIsNone(self._row()['cambio_destino_viejo'])
        with connection.cursor() as cur:
            cur.execute('''SELECT applied_at, apply_attempts, apply_error
                             FROM delivery_order_received_devices WHERE order_id=%s''', [order_id])
            applied_at, attempts, error = cur.fetchone()
        self.assertIsNone(applied_at)
        self.assertEqual(attempts, 1)
        self.assertIn('Falla simulada de stock', error)
        self.mock_venta.side_effect = None
        retried = self._aplicar_orden(order_id)
        self.assertEqual(len(retried['applied']), 1)
        self.assertEqual(retried['failed'], [])
        with connection.cursor() as cur:
            cur.execute('''SELECT apply_attempts, apply_error
                             FROM delivery_order_received_devices WHERE order_id=%s''', [order_id])
            self.assertEqual(cur.fetchone(), (2, None))

    def test_reintentar_una_orden_sin_rt_no_aplica_la_toma(self):
        from service.delivery_order_swaps import retry_swap_application
        from service.delivery_orders import DeliveryOrderError

        order_id = self._order()
        order = {'id': order_id, 'deliveryType': 'swap', 'remitoSetStatus': 'missing'}
        with patch('service.delivery_order_swaps.get_delivery_order', return_value=order):
            with self.assertRaises(DeliveryOrderError) as raised:
                retry_swap_application(order_id, None)
        self.assertEqual(raised.exception.code, 'SWAP_REMITO_REQUIRED')
        self.assertEqual(self._row()['customer_id'], self.customer_id)
        self.mock_venta.assert_not_called()
