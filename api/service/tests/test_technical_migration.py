import json
import tempfile
from datetime import datetime
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase

from service import technical_migration as migration
from service.models import User
from service.views.helpers import exec_returning, exec_void, q

CODES = ['1208017', '1208013', '1208002', '1504004', '1504005', '1518001', '1517003', '1510004', 'PS-025',
         'R25266', 'R12116', 'R12146', 'X-1']
CATALOG = {code: dict(id=index + 1, codigo=code, nombre=f'Repuesto {code}') for index, code in enumerate(CODES)}
BY_ID = {row['id']: row for row in CATALOG.values()}


def order(catalog=CATALOG, **data):
    base = dict(id=1, estado='diagnosticado', resolucion='', tipo_equipo='Concentrador de oxígeno', marca='Longfian',
                modelo='JAY-5', variante='', trabajos='', diagnostico='', presupuesto=None, derivacion_activa=False)
    base.update(data)
    return migration.interpret(base, catalog, {row['id']: row for row in catalog.values()})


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

    def test_an_active_derivation_is_skipped_whatever_the_state(self):
        proposal = order(trabajos='cambio de filtros', derivacion_activa=True)
        self.assertEqual(proposal['accion'], 'omitir')
        self.assertIn('derivación activa', proposal['motivo'])

    def test_an_issued_quote_keeps_its_items_and_notes_the_rest(self):
        quote = dict(id=7, estado='aprobado', items=[dict(id=70, tipo='repuesto', descripcion='Compresor', qty=1,
                                                          repuesto_id=CATALOG['PS-025']['id'])])
        proposal = order(modelo='JAY-5Q', trabajos='cambiar compresor - cambiar filtros - cambiar pila alarma', presupuesto=quote)
        self.assertEqual(proposal['vinculo'], 'emitido')
        self.assertEqual([(r['codigo'], r['items_presupuesto']) for r in proposal['repuestos']], [('PS-025', [70])])
        self.assertEqual(sorted(proposal['fuera_del_presupuesto']), ['1208002', '1208017'])
        self.assertEqual(proposal['solicitudes'], [])
        # Lo que el texto suma al presupuesto queda como aviso en la carga, no solo en el informe.
        self.assertIn('fuera del presupuesto emitido', '\n'.join(proposal['notas']))
        self.assertIn('Batería de alarma para concentrador (9 V)', '\n'.join(proposal['notas']))

    def test_a_rejected_quote_does_not_add_its_items(self):
        quote = dict(id=8, estado='rechazado', items=[dict(id=80, tipo='repuesto', descripcion='Compresor', qty=1,
                                                           repuesto_id=CATALOG['PS-025']['id'])])
        _, parts, _ = summary(order(modelo='JAY-5Q', trabajos='cambio de filtros', presupuesto=quote))
        self.assertEqual(parts, {'1208017': (1, True), '1208002': (1, True)})

    def test_repeated_quote_rows_add_up_in_one_technical_item(self):
        rows = [dict(id=90 + n, tipo='repuesto', descripcion='Compresor', qty=1, repuesto_id=CATALOG['PS-025']['id']) for n in range(2)]
        proposal = order(modelo='JAY-5Q', presupuesto=dict(id=9, estado='pendiente', items=rows), trabajos='control ok')
        part = next(r for r in proposal['repuestos'] if r['codigo'] == 'PS-025')
        self.assertEqual((part['cantidad'], part['items_presupuesto']), (2, [90, 91]))

    def test_a_missing_article_added_to_the_catalog_is_found_by_name(self):
        catalog = {**CATALOG, 'BAT-9V': dict(id=99, codigo='BAT-9V', nombre='Batería de alarma 9 V para concentrador')}
        _, parts, requests = summary(order(catalog=catalog, trabajos='cambio de pila alarma'))
        self.assertEqual(parts, {'BAT-9V': (1, True)})
        self.assertEqual(requests, {})

    def test_fingerprint_follows_what_the_migration_reads(self):
        base = dict(id=1, estado='diagnosticado', trabajos='cambio de filtros', diagnostico='', presupuesto=None)
        self.assertEqual(migration.fingerprint(base), migration.fingerprint(dict(base)))
        self.assertNotEqual(migration.fingerprint(base), migration.fingerprint({**base, 'trabajos': 'cambio de filtros - control ok'}))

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
                                      datetime(2026, 11, 4))
        self.assertIn('OS 00001', html)
        self.assertIn('Batería de alarma para concentrador (9 V)', html)


class TechnicalMigrationApplyTests(TestCase):
    def setUp(self):
        if connection.settings_dict['NAME'] != 'test_nexora_technical_dev':
            self.skipTest('Requiere la base de pruebas aislada test_nexora_technical_dev.')
        self.manager = User.objects.create(nombre='Jefatura de migración', email='migracion-jefe@example.invalid', rol='jefe')
        self.tech = User.objects.create(nombre='Técnico de migración', email='migracion-tecnico@example.invalid', rol='tecnico')
        customer = exec_returning("INSERT INTO customers(razon_social) VALUES ('Cliente de migración') RETURNING id")
        self.part = exec_returning("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda,stock_on_hand,stock_min)
            VALUES ('MIG-TEST','Batería de migración',10,'ARS',5,0) RETURNING id""")
        self.issued = self.order(customer, 'MIGRACION-1', 'presupuestado',
                                 'Se realizo: - control de funcionamiento - limpieza interna externa - cambio de batería')
        self.draft = self.order(customer, 'MIGRACION-2', 'pendiente', 'cambio de batería - control ok', rows=2)
        self.folder = Path(tempfile.mkdtemp())

    def order(self, customer, serial, state, text, rows=1):
        device = exec_returning("INSERT INTO devices(customer_id,numero_serie,tipo_equipo) VALUES (%s,%s,'Monitor') RETURNING id", [customer, serial])
        ingreso = exec_returning("""INSERT INTO ingresos(device_id,motivo,asignado_a,fecha_ingreso,trabajos_realizados,descripcion_problema)
            VALUES (%s,(SELECT unnest(enum_range(NULL::motivo_ingreso)) LIMIT 1),%s,now(),%s,'Batería agotada') RETURNING id""",
            [device, self.tech.id, text])
        quote = exec_returning("INSERT INTO quotes(ingreso_id,version_num,estado) VALUES (%s,1,%s) RETURNING id", [ingreso, state])
        for _ in range(rows):
            exec_void("INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,repuesto_id) VALUES (%s,'repuesto','Batería',1,100,%s)",
                      [quote, self.part])
        return dict(ingreso=ingreso, quote=quote)

    def run_command(self, *args, ids):
        output = StringIO()
        call_command('migrate_technical_loads', *args, ordenes=','.join(map(str, ids)), stdout=output, stderr=output)
        return output.getvalue()

    def preview(self, *ids):
        path = self.folder / 'propuesta.json'
        self.assertIn('no se escribió nada', self.run_command('--propuesta', str(path), ids=ids))
        return path

    def apply(self, path, *ids):
        return self.run_command('--aplicar', '--propuesta', str(path), '--usuario', self.manager.email, ids=ids)

    def test_apply_links_the_issued_quote_without_changing_what_the_client_received(self):
        path = self.preview(self.issued['ingreso'])
        self.assertIsNone(q('SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s', [self.issued['ingreso']], one=True))
        self.assertIn('Cargas técnicas creadas: 1', self.apply(path, self.issued['ingreso']))
        names = {row['nombre'] for row in q("""SELECT COALESCE(w.nombre,r.nombre) AS nombre FROM technical_intervention_items t
                     LEFT JOIN technical_work_catalog w ON w.id=t.trabajo_id LEFT JOIN catalogo_repuestos r ON r.id=t.repuesto_id
                     WHERE t.ingreso_id=%s""", [self.issued['ingreso']])}
        self.assertEqual(names, {'Revisión técnica', 'Limpieza y desinfección interna y externa', 'Batería de migración'})
        quote = q('SELECT technical_revision,technical_snapshot FROM quotes WHERE id=%s', [self.issued['quote']], one=True)
        self.assertEqual(quote['technical_revision'], 1)
        # Sin detalle técnico, el PDF y el portal siguen mostrando el texto que recibió el cliente.
        self.assertIsNone(quote['technical_snapshot'])
        self.assertIsNotNone(q('SELECT technical_item_id FROM quote_items WHERE quote_id=%s', [self.issued['quote']], one=True)['technical_item_id'])
        row = q('SELECT submitted_revision,notas_migracion FROM technical_interventions WHERE ingreso_id=%s', [self.issued['ingreso']], one=True)
        self.assertEqual(row['submitted_revision'], 1)
        self.assertIn('fuera del presupuesto emitido', row['notas_migracion'])
        self.assertEqual(q("SELECT trabajos_realizados FROM ingresos WHERE id=%s", [self.issued['ingreso']], one=True)['trabajos_realizados'],
                         'Se realizo: - control de funcionamiento - limpieza interna externa - cambio de batería')
        # Volver a correrla no duplica: la OS ya tiene su carga técnica.
        self.assertIn('Ya tenían carga técnica', self.apply(path, self.issued['ingreso']))

    def test_a_draft_with_repeated_rows_keeps_one_linked_row_with_the_total(self):
        path = self.preview(self.draft['ingreso'])
        self.apply(path, self.draft['ingreso'])
        rows = q('SELECT qty,technical_item_id FROM quote_items WHERE quote_id=%s', [self.draft['quote']])
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0]['qty']), 2)
        self.assertIsNotNone(rows[0]['technical_item_id'])

    def test_an_order_changed_after_the_preview_is_not_applied(self):
        path = self.preview(self.issued['ingreso'])
        exec_void("UPDATE ingresos SET trabajos_realizados=trabajos_realizados || ' - cambio de cable' WHERE id=%s", [self.issued['ingreso']])
        with self.assertRaises(CommandError):
            self.apply(path, self.issued['ingreso'])
        self.assertIsNone(q('SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s', [self.issued['ingreso']], one=True))
        proposals = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(proposals[0]['accion'], 'crear')
