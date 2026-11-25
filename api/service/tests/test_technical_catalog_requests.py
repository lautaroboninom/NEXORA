from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from service.models import User
from service.views.helpers import exec_returning, exec_void, q


CREATED_KEY = 'solicitud_catalogo_tecnico'
RESOLVED_KEY = 'solicitud_catalogo_tecnico_resuelta'


class TechnicalCatalogRequestsTests(TestCase):
    """Circuito real de altas y campana, exclusivamente sobre la base de pruebas aislada."""

    def setUp(self):
        if connection.settings_dict['NAME'] != 'test_nexora_technical_dev':
            self.skipTest('Requiere la base de pruebas aislada test_nexora_technical_dev.')
        self.manager = self.user('manager', 'jefe')
        self.tech = self.user('tech', 'tecnico')
        self.other = self.user('other', 'tecnico')
        customer = exec_returning("INSERT INTO customers(razon_social) VALUES ('Prueba de solicitudes') RETURNING id")
        device = exec_returning("""INSERT INTO devices(customer_id,numero_serie,tipo_equipo)
            VALUES (%s,'CAT-REQUEST-TEST','Concentrador') RETURNING id""", [customer])
        self.ingreso = exec_returning("""INSERT INTO ingresos(device_id,motivo,asignado_a,fecha_ingreso)
            VALUES (%s,(SELECT unnest(enum_range(NULL::motivo_ingreso)) LIMIT 1),%s,now()) RETURNING id""", [device, self.tech.id])
        self.work = exec_returning("""INSERT INTO technical_work_catalog(nombre)
            VALUES ('Trabajo existente para pruebas de solicitudes') RETURNING id""")
        self.part = exec_returning("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda,stock_on_hand,stock_min)
            VALUES ('CAT-REQ-TEST','Repuesto de prueba de solicitudes',10,'ARS',20,0) RETURNING id""")
        exec_void("DELETE FROM technical_labor_rates WHERE tipo_equipo='concentrador' AND marca IS NULL")
        exec_void("INSERT INTO technical_labor_rates(tipo_equipo,primera_hora,hora_adicional) VALUES ('concentrador',100,60)")
        self.client = APIClient()
        self.client.force_authenticate(self.tech)
        self.base = f'/api/ingresos/{self.ingreso}/intervencion/'

    def user(self, name, role, active=True):
        return User.objects.create(nombre=f'Solicitudes {name}', email=f'catalog-{name}@example.invalid', rol=role, activo=active)

    def permission(self, user, effect):
        exec_void("""INSERT INTO user_permission_overrides(user_id,permission_code,effect)
            VALUES (%s,'action.presupuesto.manage',%s)
            ON CONFLICT(user_id,permission_code) DO UPDATE SET effect=EXCLUDED.effect""", [user.id, effect])

    def request_item(self, name='Calibración solicitada de prueba', kind='trabajo', quantity=1):
        self.client.force_authenticate(self.tech)
        response = self.client.post('/api/solicitudes-catalogo/', dict(
            ingreso_id=self.ingreso, tipo=kind, nombre=name, cantidad=quantity,
            observaciones='Verificar antes de entregar.'), format='json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['id']

    def resolve(self, request_id, **data):
        self.client.force_authenticate(self.manager)
        return self.client.patch(f'/api/solicitudes-catalogo/{request_id}/', data, format='json')

    def notices(self, request_id, key=CREATED_KEY, user=None):
        sql = "SELECT * FROM notifications WHERE notification_key=%s AND entity_type='technical_catalog_request' AND entity_id=%s"
        args = [key, str(request_id)]
        if user is not None:
            sql += ' AND user_id=%s'
            args.append(user.id)
        return q(sql + ' ORDER BY id', args)

    def revision(self):
        return q('SELECT revision,scope_revision FROM technical_interventions WHERE ingreso_id=%s', [self.ingreso], one=True)

    def prepare(self):
        self.client.force_authenticate(self.tech)
        current = self.client.get(self.base).json()
        response = self.client.patch(self.base, dict(revision=current['revision'], diagnostico='Requiere calibración.',
            minutos_estimados=60, items=[
                dict(tipo='trabajo', trabajo_id=self.work, cantidad_prevista=1, cantidad_realizada=1),
                dict(tipo='repuesto', repuesto_id=self.part, cantidad_prevista=2, cantidad_realizada=1),
            ]), format='json')
        self.assertEqual(response.status_code, 200, response.content)

    def test_request_reaches_effective_managers_and_retry_is_idempotent(self):
        delegated = self.user('delegated', 'tecnico')
        denied = self.user('denied', 'admin')
        inactive = self.user('inactive', 'jefe', active=False)
        self.permission(delegated, 'allow')
        self.permission(denied, 'deny')
        request_id = self.request_item()
        self.assertEqual(len(self.notices(request_id, user=self.manager)), 1)
        self.assertEqual(len(self.notices(request_id, user=delegated)), 1)
        for user in [self.tech, self.other, denied, inactive]:
            self.assertEqual(self.notices(request_id, user=user), [])
        notice = self.notices(request_id, user=self.manager)[0]
        self.assertIn(f'/ingresos/{self.ingreso}?tab=presupuesto', notice['href'])
        self.assertIn(f'solicitud_catalogo={request_id}', notice['href'])
        self.assertTrue(notice['bell_enabled'])
        before = self.revision()
        retry = self.client.post('/api/solicitudes-catalogo/', dict(ingreso_id=self.ingreso,
            tipo='trabajo', nombre='  CALIBRACIÓN SOLICITADA DE PRUEBA  '), format='json')
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json()['id'], request_id)
        self.assertEqual(self.revision(), before)
        self.assertEqual(len(self.notices(request_id, user=self.manager)), 1)

    def test_request_respects_disabled_notification_preference(self):
        exec_void("""INSERT INTO notification_user_preferences(user_id,notification_key,bell_enabled)
            VALUES (%s,%s,FALSE)""", [self.manager.id, CREATED_KEY])
        request_id = self.request_item()
        self.assertEqual(self.notices(request_id, user=self.manager), [])
        self.assertIsNotNone(q('SELECT id FROM technical_catalog_requests WHERE id=%s', [request_id], one=True))

    def test_create_and_approve_unblocks_submission_and_notifies_requester(self):
        self.prepare()
        request_id = self.request_item()
        current = self.client.get(self.base).json()
        self.assertEqual(current['estado_revision'], 'alta_pendiente')
        blocked = self.client.post(self.base + 'enviar/', {'revision': current['revision']}, format='json')
        self.assertEqual(blocked.status_code, 400, blocked.content)
        result = self.resolve(request_id, estado='aprobada', crear_trabajo=True)
        self.assertEqual(result.status_code, 200, result.content)
        request_row = q('SELECT * FROM technical_catalog_requests WHERE id=%s', [request_id], one=True)
        self.assertEqual(request_row['estado'], 'aprobada')
        self.assertEqual(request_row['resolved_by'], self.manager.id)
        created = q('SELECT * FROM technical_work_catalog WHERE id=%s', [request_row['resolved_catalog_id']], one=True)
        self.assertEqual(created['nombre'], 'Calibración solicitada de prueba')
        self.assertTrue(created['activo'])
        self.assertIsNotNone(self.notices(request_id, user=self.manager)[0]['read_at'])
        resolved = self.notices(request_id, key=RESOLVED_KEY, user=self.tech)
        self.assertEqual(len(resolved), 1)
        self.assertIn(f'/ingresos/{self.ingreso}?tab=diagnostico', resolved[0]['href'])
        self.client.force_authenticate(self.tech)
        current = self.client.get(self.base).json()
        self.assertNotEqual(current['estado_revision'], 'alta_pendiente')
        self.assertEqual(len(current['items']), 3)
        sent = self.client.post(self.base + 'enviar/', {'revision': current['revision']}, format='json')
        self.assertEqual(sent.status_code, 200, sent.content)

    def test_approve_existing_work_and_retries_do_not_duplicate_scope(self):
        self.prepare()
        request_id = self.request_item()
        result = self.resolve(request_id, estado='aprobada', catalog_id=self.work)
        self.assertEqual(result.status_code, 200, result.content)
        rows = q('SELECT * FROM technical_intervention_items WHERE ingreso_id=%s AND trabajo_id=%s', [self.ingreso, self.work])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['cantidad_prevista'], 1)
        self.assertEqual(rows[0]['cantidad_realizada'], 1)
        before = self.revision()
        repeated = self.resolve(request_id, estado='aprobada', catalog_id=self.work)
        self.assertEqual(repeated.status_code, 200, repeated.content)
        self.assertEqual(self.revision(), before)
        self.assertEqual(len(self.notices(request_id, key=RESOLVED_KEY, user=self.tech)), 1)

    def test_create_work_reuses_existing_name_without_duplicate_catalog_entry(self):
        name = q('SELECT nombre FROM technical_work_catalog WHERE id=%s', [self.work], one=True)['nombre']
        request_id = self.request_item(name=name.upper())
        result = self.resolve(request_id, estado='aprobada', crear_trabajo=True)
        self.assertEqual(result.status_code, 200, result.content)
        request_row = q('SELECT resolved_catalog_id FROM technical_catalog_requests WHERE id=%s', [request_id], one=True)
        self.assertEqual(request_row['resolved_catalog_id'], self.work)
        self.assertEqual(q('SELECT COUNT(*) AS n FROM technical_work_catalog WHERE LOWER(BTRIM(nombre))=LOWER(%s)', [name], one=True)['n'], 1)

    def test_create_work_with_reviewed_name_and_tells_requester(self):
        request_id = self.request_item(name='PRESION')
        invalid = self.resolve(request_id, estado='aprobada', crear_trabajo=True, nombre_trabajo='x' * 251)
        self.assertEqual(invalid.status_code, 400, invalid.content)
        self.assertEqual(q('SELECT estado FROM technical_catalog_requests WHERE id=%s', [request_id], one=True)['estado'], 'pendiente')
        result = self.resolve(request_id, estado='aprobada', crear_trabajo=True, nombre_trabajo='  Control de presión de prueba  ')
        self.assertEqual(result.status_code, 200, result.content)
        catalog_id = q('SELECT resolved_catalog_id FROM technical_catalog_requests WHERE id=%s', [request_id], one=True)['resolved_catalog_id']
        self.assertEqual(q('SELECT nombre FROM technical_work_catalog WHERE id=%s', [catalog_id], one=True)['nombre'], 'Control de presión de prueba')
        self.assertEqual(q('SELECT COUNT(*) AS n FROM technical_work_catalog WHERE LOWER(BTRIM(nombre))=%s', ['presion'], one=True)['n'], 0)
        self.assertEqual(len(q('SELECT id FROM technical_intervention_items WHERE ingreso_id=%s AND trabajo_id=%s', [self.ingreso, catalog_id])), 1)
        notice = self.notices(request_id, key=RESOLVED_KEY, user=self.tech)[0]
        self.assertIn('Se agregó como «Control de presión de prueba».', notice['body'])

    def test_approve_existing_part_adds_quantity_once_without_changing_execution_or_stock(self):
        self.prepare()
        request_id = self.request_item(kind='repuesto', quantity=2)
        for _ in range(2):
            result = self.resolve(request_id, estado='aprobada', catalog_id=self.part)
            self.assertEqual(result.status_code, 200, result.content)
        rows = q('SELECT * FROM technical_intervention_items WHERE ingreso_id=%s AND repuesto_id=%s', [self.ingreso, self.part])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['cantidad_prevista'], Decimal('4'))
        self.assertEqual(rows[0]['cantidad_realizada'], Decimal('1'))
        self.assertEqual(q('SELECT stock_on_hand FROM catalogo_repuestos WHERE id=%s', [self.part], one=True)['stock_on_hand'], 20)

    def test_approval_associates_the_part_with_the_order_equipment(self):
        brand = exec_returning("INSERT INTO marcas(nombre) VALUES ('Marca de solicitudes') RETURNING id")
        model = exec_returning("INSERT INTO models(marca_id,nombre) VALUES (%s,'Modelo S-1') RETURNING id", [brand])
        exec_void('UPDATE devices SET marca_id=%s,model_id=%s WHERE id=(SELECT device_id FROM ingresos WHERE id=%s)',
                  [brand, model, self.ingreso])
        request_id = self.request_item(kind='repuesto')
        result = self.resolve(request_id, estado='aprobada', catalog_id=self.part)
        self.assertEqual(result.status_code, 200, result.content)
        # Sin esperar a que el técnico envíe la carga.
        self.assertEqual(q('SELECT estado FROM catalogo_repuestos WHERE id=%s', [self.part], one=True)['estado'],
                         'Marca de solicitudes | Modelo S-1')

    def test_full_part_list_for_the_request_search(self):
        exec_void("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda)
            SELECT 'CAT-REQ-ALL-' || n, 'Repuesto de la lista completa ' || n, 0, 'ARS' FROM generate_series(1,60) n""")
        self.client.force_authenticate(self.manager)
        limited = self.client.get(self.base + 'repuestos/', {'q': 'lista completa'}).json()
        full = self.client.get(self.base + 'repuestos/', {'todos': '1'}).json()
        self.assertEqual(len(limited), 50)
        active = q('SELECT COUNT(*) AS n FROM catalogo_repuestos WHERE activo', one=True)['n']
        self.assertEqual(len(full), active)
        self.assertTrue({'id', 'codigo', 'nombre', 'tipo_articulo'} <= set(full[0]))
        self.assertFalse(set(full[0]) & {'costo_neto', 'precio_venta', 'multiplicador'})

    def test_rejection_needs_reason_and_only_closes_its_own_notice(self):
        first = self.request_item('Primer trabajo solicitado')
        second = self.request_item('Segundo trabajo solicitado')
        before = self.revision()
        invalid = self.resolve(first, estado='rechazada', respuesta='  ')
        self.assertEqual(invalid.status_code, 400, invalid.content)
        self.assertEqual(self.revision(), before)
        self.assertIsNone(self.notices(first, user=self.manager)[0]['read_at'])
        self.assertEqual(self.notices(first, key=RESOLVED_KEY), [])
        valid = self.resolve(first, estado='rechazada', respuesta='Usar la revisión técnica del catálogo.')
        self.assertEqual(valid.status_code, 200, valid.content)
        self.assertIsNotNone(self.notices(first, user=self.manager)[0]['read_at'])
        self.assertIsNone(self.notices(second, user=self.manager)[0]['read_at'])
        notice = self.notices(first, key=RESOLVED_KEY, user=self.tech)[0]
        self.assertIn('Usar la revisión técnica del catálogo.', notice['body'])

    def test_invalid_approval_and_creation_leave_request_and_scope_unchanged(self):
        request_id = self.request_item(kind='repuesto')
        before = self.revision()
        work_count = q('SELECT COUNT(*) AS n FROM technical_work_catalog', one=True)['n']
        for data in [dict(estado='aprobada', crear_trabajo=True), dict(estado='aprobada', catalog_id=2147483647)]:
            invalid = self.resolve(request_id, **data)
            self.assertEqual(invalid.status_code, 400, invalid.content)
            self.assertEqual(self.revision(), before)
            self.assertEqual(q('SELECT estado FROM technical_catalog_requests WHERE id=%s', [request_id], one=True)['estado'], 'pendiente')
            self.assertEqual(self.notices(request_id, key=RESOLVED_KEY), [])
        self.assertEqual(q('SELECT COUNT(*) AS n FROM technical_work_catalog', one=True)['n'], work_count)

    def test_assigned_technician_permissions_and_commercial_data_boundaries(self):
        request_id = self.request_item()
        self.client.force_authenticate(self.other)
        forbidden = self.client.post('/api/solicitudes-catalogo/', dict(ingreso_id=self.ingreso,
            tipo='trabajo', nombre='Solicitud ajena'), format='json')
        self.assertEqual(forbidden.status_code, 403, forbidden.content)
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.get('/api/solicitudes-catalogo/').status_code, 403)
        self.assertEqual(self.client.patch(f'/api/solicitudes-catalogo/{request_id}/', dict(estado='aprobada', catalog_id=self.work), format='json').status_code, 403)
        current = self.client.get(self.base).json()
        self.assertEqual(current['solicitudes'][0]['id'], request_id)
        for row in current['solicitudes']:
            self.assertFalse(set(row) & {'precio', 'precio_final', 'costo_neto', 'precio_u', 'multiplicador', 'importe'})
        self.client.force_authenticate(self.manager)
        listed = self.client.get('/api/solicitudes-catalogo/')
        self.assertEqual(listed.status_code, 200, listed.content)
        self.assertTrue(any(row['id'] == request_id for row in listed.json()))

    def test_backfill_recovers_pending_notices_once_and_ignores_resolved_requests(self):
        pending = self.request_item('Pendiente para recuperar')
        resolved = self.request_item('Resuelta antes de recuperar')
        result = self.resolve(resolved, estado='rechazada', respuesta='Duplicada.')
        self.assertEqual(result.status_code, 200, result.content)
        exec_void('DELETE FROM notifications WHERE notification_key=%s AND entity_type=%s AND entity_id=ANY(%s)',
            [CREATED_KEY, 'technical_catalog_request', [str(pending), str(resolved)]])
        for _ in range(2):
            call_command('notify_pending_technical_catalog_requests', stdout=StringIO())
        self.assertEqual(len(self.notices(pending, user=self.manager)), 1)
        self.assertEqual(self.notices(resolved), [])

    @override_settings(QUOTES_SAVE_DIR='')
    def test_request_after_issue_preserves_document_and_waits_for_manual_extension_review(self):
        self.prepare()
        current = self.client.get(self.base).json()
        sent = self.client.post(self.base + 'enviar/', {'revision': current['revision']}, format='json')
        self.assertEqual(sent.status_code, 200, sent.content)
        self.client.force_authenticate(self.manager)
        quote_base = f'/api/quotes/{self.ingreso}/'
        quote = self.client.get(quote_base).json()
        pdf = b'%PDF-presupuesto-original-inmutable'
        with patch('service.views.quotes_views.render_quote_pdf', return_value=('Original.pdf', pdf)):
            issued = self.client.post(quote_base + 'emitir/',
                {'technical_revision': quote['technical']['technical_revision']}, format='json')
        self.assertEqual(issued.status_code, 200, issued.content)
        quote_id = issued.json()['quote_id']

        def frozen_version():
            return (
                q('SELECT * FROM quotes WHERE id=%s', [quote_id], one=True),
                q('SELECT * FROM quote_items WHERE quote_id=%s ORDER BY id', [quote_id]),
                q("SELECT filename,encode(pdf,'hex') AS pdf FROM technical_quote_documents WHERE quote_id=%s", [quote_id], one=True),
            )

        frozen = frozen_version()
        before_scope = self.revision()['scope_revision']
        request_id = self.request_item('Verificación adicional posterior a la emisión')
        approved = self.resolve(request_id, estado='aprobada', crear_trabajo=True)
        self.assertEqual(approved.status_code, 200, approved.content)
        self.assertGreater(self.revision()['scope_revision'], before_scope)
        self.assertEqual(frozen_version(), frozen)
        self.client.force_authenticate(self.tech)
        extension = self.client.get(self.base).json()
        self.assertEqual(extension['estado_revision'], 'ampliacion_pendiente')
        self.assertNotEqual(extension['submitted_revision'], extension['scope_revision'])
        sent = self.client.post(self.base + 'enviar/', {'revision': extension['revision']}, format='json')
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(sent.json()['submitted_revision'], sent.json()['scope_revision'])
        self.assertEqual(frozen_version(), frozen)
        self.assertEqual(q('SELECT COUNT(*) AS n FROM quotes WHERE ingreso_id=%s', [self.ingreso], one=True)['n'], 1)
        self.assertEqual(q('SELECT stock_on_hand FROM catalogo_repuestos WHERE id=%s', [self.part], one=True)['stock_on_hand'], 20)
        self.client.force_authenticate(self.manager)
        review = self.client.get(quote_base).json()
        self.assertTrue(review['technical']['requiere_actualizacion'])
        self.assertEqual(review['estado'], 'presupuestado')
