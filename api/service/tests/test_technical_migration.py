from io import StringIO

from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase

from service import technical_migration as migration
from service.models import User
from service.views.helpers import exec_returning, exec_void, q

CODES = ['1208017', '1208013', '1208002', '1504004', '1504005', '1518001', '1517003', '1510004', 'PS-025',
         'R25266', 'R12116', 'R12146', 'X-1']
CATALOG = {code: dict(id=index + 1, codigo=code, nombre=f'Repuesto {code}') for index, code in enumerate(CODES)}
BY_ID = {row['id']: row for row in CATALOG.values()}


def order(**data):
    base = dict(id=1, estado='diagnosticado', resolucion='', tipo_equipo='Concentrador de oxígeno', marca='Longfian',
                modelo='JAY-5', variante='', trabajos='', diagnostico='', presupuesto=None)
    base.update(data)
    return migration.interpret(base, CATALOG, BY_ID)


def summary(proposal):
    return ({w['nombre']: w['realizado'] for w in proposal['trabajos']},
            {r['codigo']: (r['cantidad'], r['realizado']) for r in proposal['repuestos']},
            {r['nombre']: r['realizado'] for r in proposal['solicitudes']})


class TechnicalMigrationInterpretationTests(SimpleTestCase):
    def test_done_and_pending_follow_how_the_technician_wrote_them(self):
        works, parts, requests = summary(order(trabajos='kit compresor + rulemanes - cambio de filtros - control y limpieza del equipo '
                                                         'necesita: cambiar zeolita - cambiar pila alarma'))
        self.assertEqual(works, {migration.COMPRESOR: True, migration.LIMPIEZA: True, migration.REVISION: True})
        self.assertEqual(parts, {'1518001': (2, True), '1517003': (2, True), '1510004': (2, True),
                                 '1208017': (1, True), '1208013': (1, True), '1504004': (1, False)})
        self.assertEqual(requests, {'Batería de alarma para concentrador (9 V)': False})

    def test_diagnosis_waiting_for_parts_is_pending(self):
        works, parts, _ = summary(order(modelo='JAY-5Q', trabajos='Piezas reemplazadas:',
                                        diagnostico='cambio de filtros - cambio de ceolita - control del equipo en espera de repuesto'))
        self.assertEqual(parts, {'1208017': (1, False), '1208002': (1, False), '1504005': (1, False)})
        self.assertEqual(works, {migration.REVISION: False})

    def test_a_fault_description_is_not_a_job(self):
        self.assertEqual(order(diagnostico='rule manes interno del compresor dañados')['accion'], 'omitir')
        self.assertEqual(order(trabajos='se envía a sarmiento')['accion'], 'omitir')
        self.assertEqual(order(estado='derivado', trabajos='cambio de filtros')['accion'], 'omitir')

    def test_an_issued_quote_keeps_its_items_and_notes_the_rest(self):
        quote = dict(estado='aprobado', items=[dict(tipo='repuesto', descripcion='Compresor', qty=1, repuesto_id=CATALOG['PS-025']['id'])])
        proposal = order(modelo='JAY-5Q', trabajos='cambiar compresor - cambiar filtros', presupuesto=quote)
        self.assertEqual(proposal['vinculo'], 'emitido')
        self.assertEqual([r['codigo'] for r in proposal['repuestos']], ['PS-025'])
        self.assertEqual(sorted(proposal['fuera_del_presupuesto']), ['1208002', '1208017'])

    def test_a_replacement_list_applies_to_every_item_with_its_quantity(self):
        _, parts, requests = summary(order(estado='reparado', marca='Medix', modelo='PC-305', tipo_equipo='Incubadora',
                                           trabajos='REEMPLAZO DE CABLEADO DE MODULO DE CONTROL, PASACANULAS ANGULAR (2), '
                                                    'BISAGRAS PORTILLO (2), TRABA PORTILLO (1)'))
        self.assertEqual(parts, {'R25266': (2, True), 'R12116': (2, True), 'R12146': (1, True)})
        self.assertEqual(requests, {'Cableado interno del equipo': True})

    def test_report_lists_proposals_and_missing_articles(self):
        proposal = order(trabajos='cambio de filtros - cambio de pila alarma')
        html = migration.build_report([proposal], {1: dict(id=1, estado='diagnosticado', tipo_equipo='Concentrador',
                                                           trabajos='cambio de filtros', diagnostico='')}, CATALOG,
                                      __import__('datetime').datetime(2026, 11, 4))
        self.assertIn('OS 00001', html)
        self.assertIn('Batería de alarma para concentrador (9 V)', html)


class TechnicalMigrationApplyTests(TestCase):
    def setUp(self):
        if connection.settings_dict['NAME'] != 'test_nexora_technical_dev':
            self.skipTest('Requiere la base de pruebas aislada test_nexora_technical_dev.')
        self.manager = User.objects.create(nombre='Jefatura de migración', email='migracion-jefe@example.invalid', rol='jefe')
        self.tech = User.objects.create(nombre='Técnico de migración', email='migracion-tecnico@example.invalid', rol='tecnico')
        customer = exec_returning("INSERT INTO customers(razon_social) VALUES ('Cliente de migración') RETURNING id")
        device = exec_returning("INSERT INTO devices(customer_id,numero_serie,tipo_equipo) VALUES (%s,'MIGRACION-1','Monitor') RETURNING id", [customer])
        self.ingreso = exec_returning("""INSERT INTO ingresos(device_id,motivo,asignado_a,fecha_ingreso,trabajos_realizados,descripcion_problema)
            VALUES (%s,(SELECT unnest(enum_range(NULL::motivo_ingreso)) LIMIT 1),%s,now(),
                    'Se realizo: - control de funcionamiento - limpieza interna externa - cambio de batería','Batería agotada') RETURNING id""",
            [device, self.tech.id])
        self.part = exec_returning("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda,stock_on_hand,stock_min)
            VALUES ('MIG-TEST','Batería de migración',10,'ARS',5,0) RETURNING id""")
        self.quote = exec_returning("INSERT INTO quotes(ingreso_id,version_num,estado) VALUES (%s,1,'presupuestado') RETURNING id", [self.ingreso])
        self.item = exec_returning("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,repuesto_id)
            VALUES (%s,'repuesto','Batería',1,100,%s) RETURNING id""", [self.quote, self.part])

    def run_command(self, *args):
        output = StringIO()
        call_command('migrate_technical_loads', *args, ordenes=str(self.ingreso), stdout=output, stderr=output)
        return output.getvalue()

    def test_preview_writes_nothing_and_apply_links_the_issued_quote(self):
        self.assertIn('no se escribió nada', self.run_command())
        self.assertIsNone(q('SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s', [self.ingreso], one=True))
        self.assertIn('Cargas técnicas creadas: 1', self.run_command('--aplicar', '--usuario', self.manager.email))
        items = q("""SELECT t.tipo,COALESCE(w.nombre,r.nombre) AS nombre,t.cantidad_realizada FROM technical_intervention_items t
                     LEFT JOIN technical_work_catalog w ON w.id=t.trabajo_id LEFT JOIN catalogo_repuestos r ON r.id=t.repuesto_id
                     WHERE t.ingreso_id=%s ORDER BY t.id""", [self.ingreso])
        self.assertEqual({row['nombre'] for row in items},
                         {'Revisión técnica', 'Limpieza y desinfección interna y externa', 'Batería de migración'})
        linked = q('SELECT technical_item_id FROM quote_items WHERE id=%s', [self.item], one=True)['technical_item_id']
        self.assertIsNotNone(linked)
        self.assertEqual(q('SELECT technical_revision FROM quotes WHERE id=%s', [self.quote], one=True)['technical_revision'], 1)
        self.assertEqual(q('SELECT submitted_revision FROM technical_interventions WHERE ingreso_id=%s', [self.ingreso], one=True)['submitted_revision'], 1)
        # Volver a correrla no duplica: la OS ya tiene su carga técnica.
        self.assertIn('OS abiertas sin carga técnica: 0', self.run_command('--aplicar', '--usuario', self.manager.email))
        self.assertEqual(q('SELECT COUNT(*) AS n FROM technical_intervention_items WHERE ingreso_id=%s', [self.ingreso], one=True)['n'], 3)
