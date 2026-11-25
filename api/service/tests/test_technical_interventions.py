import json
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, SimpleTestCase
from rest_framework.test import APIClient

from service.models import User
from service import technical_interventions as technical
from service.views.helpers import q, exec_returning, exec_void


class LaborCalculationTests(SimpleTestCase):
    def test_second_to_sixth_and_seventh_hour_boundaries(self):
        for minutes,expected in [(30,'100.00'),(60,'100.00'),(80,'120.00'),(360,'400.00'),
                                 (361,'400.50'),(390,'415.00'),(420,'430.00'),(480,'460.00')]:
            with self.subTest(minutes=minutes):
                self.assertEqual(technical.calculate_labor(minutes,100,60,30),Decimal(expected))
        self.assertEqual(technical.calculate_labor(420,100,60),Decimal('460.00'))

    def test_business_hourly_table_applies_the_increase_once(self):
        from service.management.commands.load_technical_hourly_rates import adjusted_rates
        rates={row[0]:row[1:4] for row in adjusted_rates()}
        self.assertEqual(rates['Aspiradores'],(Decimal('24909.21'),Decimal('10073.57'),Decimal('6959.92')))
        self.assertEqual(rates['Inogen'],(Decimal('80711.44'),Decimal('40355.72'),Decimal('32284.58')))

    def test_minimum_and_proportional_minutes(self):
        for minutes, expected in [(1,'100.00'),(30,'100.00'),(60,'100.00'),(80,'120.00'),(120,'160.00'),(150,'190.00')]:
            with self.subTest(minutes=minutes):
                self.assertEqual(technical.calculate_labor(minutes,100,60),Decimal(expected))

    def test_invalid_times_and_values(self):
        from rest_framework.exceptions import ValidationError
        for value in [-1,0,True,1.5,'NaN',525601]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                technical.calculate_labor(value,100,60)
        for value in ['NaN','Infinity',-1,'12.333']:
            with self.subTest(rate=value),self.assertRaises(ValidationError):
                technical.calculate_labor(60,value,60)


class TechnicalInterventionAPITests(TestCase):
    """Ejecutar con settings_technical_dev: clona únicamente la base aislada."""

    def setUp(self):
        self.manager = User.objects.create(nombre='Jefatura técnica',email='jefatura-tecnica-test@example.invalid',rol='jefe')
        self.tech = User.objects.create(nombre='Técnico de prueba',email='tecnico-carga-test@example.invalid',rol='tecnico')
        self.other = User.objects.create(nombre='Otro técnico',email='otro-carga-test@example.invalid',rol='tecnico')
        customer = exec_returning("INSERT INTO customers(razon_social) VALUES ('Cliente de prueba técnica') RETURNING id")
        device = exec_returning("INSERT INTO devices(customer_id,numero_serie,tipo_equipo) VALUES (%s,'TECNICA-PRUEBA','Concentrador') RETURNING id",[customer])
        self.ingreso = exec_returning("""INSERT INTO ingresos(device_id,motivo,asignado_a,fecha_ingreso)
                         VALUES (%s,(SELECT unnest(enum_range(NULL::motivo_ingreso)) LIMIT 1),%s,now()) RETURNING id""",[device,self.tech.id])
        self.part = exec_returning("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda,stock_on_hand,stock_min)
                         VALUES ('TEC-TEST','Filtro técnico de prueba',10,'ARS',20,0) RETURNING id""")
        self.work = q("SELECT id FROM technical_work_catalog ORDER BY id LIMIT 1",one=True)['id']
        exec_void("DELETE FROM technical_labor_rates WHERE tipo_equipo='concentrador' AND marca IS NULL")
        exec_void("INSERT INTO technical_labor_rates(tipo_equipo,primera_hora,hora_adicional) VALUES ('concentrador',100,60)")
        exec_void("UPDATE technical_billing_config SET diagnostico_limpieza=35 WHERE id=1")
        self.client = APIClient()
        self.client.force_authenticate(self.tech)
        self.base = f'/api/ingresos/{self.ingreso}/intervencion/'
        self.quote_base = f'/api/quotes/{self.ingreso}/'

    def save(self,**changes):
        data = self.client.get(self.base).json()
        payload = dict(revision=data['revision'],diagnostico='No concentra correctamente.',minutos_estimados=80,
                       minutos_reales=0,sin_falla=False,items=[dict(tipo='trabajo',trabajo_id=self.work,cantidad_prevista=1,cantidad_realizada=0),
                       dict(tipo='repuesto',repuesto_id=self.part,cantidad_prevista=1,cantidad_realizada=0)])
        if data['items']:
            payload['items']=data['items']
        payload.update(changes)
        response = self.client.patch(self.base,payload,format='json')
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def send(self):
        current = self.client.get(self.base).json()
        response = self.client.post(self.base+'enviar/',{'revision':current['revision']},format='json')
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def quote(self):
        self.client.force_authenticate(self.manager)
        response=self.client.get(self.quote_base)
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def issue(self):
        quote=self.quote()
        with patch('service.views.quotes_views.render_quote_pdf',return_value=('Presupuesto.pdf',b'%PDF-documento-original')):
            response=self.client.post(self.quote_base+'emitir/',{'technical_revision':quote['technical']['technical_revision']},format='json')
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def approve(self):
        self.client.force_authenticate(self.manager)
        with patch('service.views.quotes_views.notify_presupuesto_aprobado'),patch('service.views.quotes_views.notify_quote_mg_approved'),patch('service.views.quotes_views.notify_repair_ready_for_remito'):
            response=self.client.post(self.quote_base+'aprobar/',{},format='json')
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def test_single_load_submit_and_idempotent_draft(self):
        saved=self.save()
        self.assertEqual(saved['estado_revision'],'en_preparacion')
        self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                         dict(estado='ingresado',fecha_servicio=None))
        self.send()
        confirmed=q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True)
        self.assertEqual(confirmed['estado'],'diagnosticado')
        self.assertIsNotNone(confirmed['fecha_servicio'])
        self.send()
        self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),confirmed)
        quote=self.quote()
        self.assertEqual(len(quote['items']),3)
        self.assertEqual(Decimal(quote['mano_obra']),Decimal('120.00'))
        self.assertEqual(self.stock(),20)

    def test_incomplete_submission_keeps_diagnosis_in_preparation(self):
        for changes in [dict(diagnostico=''),dict(items=[]),dict(minutos_estimados=0)]:
            with self.subTest(changes=changes):
                saved=self.save(**changes)
                response=self.client.post(self.base+'enviar/',{'revision':saved['revision']},format='json')
                self.assertEqual(response.status_code,400,response.content)
                self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                                 dict(estado='ingresado',fecha_servicio=None))
                self.assertIsNone(self.client.get(self.base).json()['submitted_revision'])

    def test_failed_draft_generation_does_not_complete_diagnosis(self):
        from rest_framework.exceptions import ValidationError
        saved=self.save()
        with patch('service.technical_interventions.sync_draft',side_effect=ValidationError('No se pudo preparar el borrador.')):
            response=self.client.post(self.base+'enviar/',{'revision':saved['revision']},format='json')
        self.assertEqual(response.status_code,400,response.content)
        self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                         dict(estado='ingresado',fecha_servicio=None))
        self.assertIsNone(self.client.get(self.base).json()['submitted_revision'])

    def test_general_sheet_fields_do_not_bypass_explicit_submission(self):
        endpoint=f'/api/ingresos/{self.ingreso}/'
        with patch('service.views.ingresos_views.sync_plan_from_ingreso_fecha_servicio',return_value={'status':'skipped'}):
            response=self.client.patch(endpoint,{'descripcion_problema':'Diagnóstico en preparación.'},format='json')
            self.assertEqual(response.status_code,200,response.content)
            self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                             dict(estado='ingresado',fecha_servicio=None))
            response=self.client.patch(endpoint,{'fecha_servicio':'2026-10-25T12:00:00Z'},format='json')
            self.assertEqual(response.status_code,200,response.content)
            before=q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True)
            self.assertEqual(before['estado'],'ingresado')
            self.save()
            response=self.client.patch(endpoint,{'descripcion_problema':'Diagnóstico corregido, todavía sin enviar.'},format='json')
            self.assertEqual(response.status_code,200,response.content)
            self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),before)
        self.send()
        self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                         dict(estado='diagnosticado',fecha_servicio=before['fecha_servicio']))

    def test_legacy_sheet_without_technical_schema_keeps_its_transition(self):
        with patch('service.technical_interventions.available',return_value=False), \
                patch('service.views.ingresos_views.sync_plan_from_ingreso_fecha_servicio',return_value={'status':'skipped'}):
            response=self.client.patch(f'/api/ingresos/{self.ingreso}/',{'descripcion_problema':'Diagnóstico por el circuito anterior.'},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(q('SELECT estado::text FROM ingresos WHERE id=%s',[self.ingreso],one=True)['estado'],'diagnosticado')

    def test_submission_preserves_existing_service_date_and_advanced_states(self):
        exec_void("UPDATE ingresos SET fecha_servicio=now()-interval '3 days' WHERE id=%s",[self.ingreso])
        date=q('SELECT fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True)['fecha_servicio']
        self.save();self.send()
        self.assertEqual(q('SELECT fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True)['fecha_servicio'],date)
        for state in ['presupuestado','reparar','reparado','controlado_sin_defecto','no_se_repara']:
            with self.subTest(state=state):
                exec_void('UPDATE ingresos SET estado=%s WHERE id=%s',[state,self.ingreso])
                self.save(observaciones='Actualización técnica en estado '+state+'.');self.send()
                self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                                 dict(estado=state,fecha_servicio=date))

    def configure_work_price(self, amount='35000.00', work=None):
        self.client.force_authenticate(self.manager)
        response=self.client.put('/api/tarifas-mano-obra/',{'trabajo_id':work or self.work,'precio':amount},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.client.force_authenticate(self.tech)

    def charge(self, **data):
        self.client.force_authenticate(self.manager)
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',data,format='json')
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def work_line(self, quote):
        return quote['technical']['labor_snapshot']['trabajos'][0]['technical_item_id']

    def test_quote_starts_by_hours_even_when_a_work_has_a_price(self):
        self.configure_work_price();self.save(minutos_estimados=180);self.send()
        quote=self.quote()
        labor=quote['technical']['labor_snapshot']
        self.assertEqual(labor['modo_cobro'],'horas')
        # Tres horas: la primera a 100 y dos más a 60.
        self.assertEqual(Decimal(quote['mano_obra']),Decimal('220.00'))
        self.assertEqual(Decimal(next(row for row in quote['items'] if row['tipo']=='servicio')['precio_u']),0)
        part=next(row for row in quote['items'] if row['tipo']=='repuesto')
        self.assertEqual(Decimal(quote['subtotal']),Decimal('220.00')+Decimal(part['subtotal']))
        # La otra forma de cobro queda calculada para compararlas.
        self.assertEqual((Decimal(labor['importe_horas']),Decimal(labor['importe_trabajos'])),(Decimal('220.00'),Decimal('35000.00')))
        self.assertIsNone(quote['technical']['motivo_bloqueo'])

    def test_charging_by_work_adds_each_work_price_and_the_parts(self):
        self.configure_work_price();self.save();self.send();quote=self.quote()
        part=next(row for row in quote['items'] if row['tipo']=='repuesto')
        self.assertEqual(self.client.patch(self.quote_base+f"items/{part['id']}/",{'precio_u':99},format='json').status_code,200)
        quote=self.charge(modo_cobro='trabajos')
        self.assertEqual(Decimal(quote['subtotal']),Decimal('35099.00'))
        self.assertEqual((Decimal(quote['mano_obra']),Decimal(quote['tot_trabajos']),Decimal(quote['tot_repuestos'])),
                         (Decimal(0),Decimal('35000.00'),Decimal('99.00')))
        self.assertFalse(any(row['tipo']=='mano_obra' for row in quote['items']))
        # Volver a cobrar por horas recupera la mano de obra y deja el trabajo sin cargo.
        quote=self.charge(modo_cobro='horas')
        self.assertEqual(Decimal(quote['subtotal']),Decimal('219.00'))
        self.assertEqual(Decimal(quote['tot_trabajos']),0)
        self.issue()

    def test_work_without_price_must_be_completed_before_issuing(self):
        exec_void('UPDATE technical_work_catalog SET precio=NULL WHERE id=%s',[self.work])
        self.save();self.send()
        quote=self.charge(modo_cobro='trabajos')
        self.assertEqual(quote['technical']['motivo_bloqueo'],'Falta el precio de 1 trabajo. Completalo, destildalo si no se cobra o cobrá por horas.')
        response=self.client.post(self.quote_base+'emitir/',{'technical_revision':quote['technical']['technical_revision']},format='json')
        self.assertEqual(response.status_code,400,response.content)
        quote=self.charge(precios_trabajos={str(self.work_line(quote)):'500'})
        self.assertIsNone(quote['technical']['motivo_bloqueo'])
        self.assertEqual(Decimal(quote['tot_trabajos']),500)
        # El precio cargado en el presupuesto se conserva al pasar por horas y volver.
        self.charge(modo_cobro='horas');quote=self.charge(modo_cobro='trabajos')
        self.assertEqual(Decimal(quote['tot_trabajos']),500)
        self.issue()

    def test_reviewed_work_price_overrides_the_catalog_until_cleared(self):
        self.configure_work_price();self.save();self.send();quote=self.quote()
        line=str(self.work_line(quote))
        quote=self.charge(modo_cobro='trabajos',precios_trabajos={line:'30000'})
        self.assertEqual(Decimal(quote['tot_trabajos']),30000)
        self.configure_work_price('40000.00')
        self.assertEqual(Decimal(self.charge()['tot_trabajos']),30000)
        self.assertEqual(Decimal(self.charge(precios_trabajos={line:None})['tot_trabajos']),40000)
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'precios_trabajos':{'999999':'1'}},format='json')
        self.assertEqual(response.status_code,400,response.content)

    def test_every_work_adds_its_own_price(self):
        self.configure_work_price()
        second=exec_returning("INSERT INTO technical_work_catalog(nombre,precio) VALUES ('Otro trabajo con precio',140000) RETURNING id")
        saved=self.save()
        self.save(items=[*saved['items'],dict(tipo='trabajo',trabajo_id=second,cantidad_prevista=2,cantidad_realizada=0)])
        self.send()
        quote=self.charge(modo_cobro='trabajos')
        self.assertEqual(Decimal(quote['tot_trabajos']),Decimal('315000.00'))
        self.issue()

    def test_catalog_price_must_be_positive_and_can_be_removed(self):
        from django.db import IntegrityError, transaction
        self.client.force_authenticate(self.manager)
        response=self.client.put('/api/tarifas-mano-obra/',{'trabajo_id':self.work,'precio':'0'},format='json')
        self.assertEqual(response.status_code,400,response.content)
        self.assertIn('mayor que cero',response.content.decode('utf-8'))
        self.configure_work_price()
        self.client.force_authenticate(self.manager)
        response=self.client.put('/api/tarifas-mano-obra/',{'trabajo_id':self.work,'precio':''},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertIsNone(next(row for row in response.json()['precios_trabajos'] if row['id']==self.work)['precio'])
        with self.assertRaises(IntegrityError),transaction.atomic():
            exec_void('UPDATE technical_work_catalog SET precio=0 WHERE id=%s',[self.work])

    def test_previous_screen_is_asked_to_reload(self):
        self.save();self.send();self.quote()
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'precio_final_trabajo_id':None,'minutos_presupuestados':80},format='json')
        self.assertEqual(response.status_code,400,response.content)
        self.assertIn('Recargá la página',response.content.decode('utf-8'))

    def test_work_prices_and_configuration_are_never_exposed_to_technicians(self):
        self.configure_work_price()
        works=self.client.get('/api/catalogo-trabajos/?todos=1').json()
        self.assertTrue(all(set(row)=={'id','nombre','activo'} for row in works))
        self.assertEqual(self.client.get('/api/tarifas-mano-obra/').status_code,403)
        self.assertEqual(self.client.put('/api/tarifas-mano-obra/',{'trabajo_id':self.work,'precio':1},format='json').status_code,403)
        data=self.save();self.send()
        self.assertNotIn('precio',str(self.client.get(self.base).json()))
        self.assertEqual(self.client.patch(self.base,{'revision':data['revision'],'precio':1},format='json').status_code,400)

    def test_work_charging_needs_no_hourly_rate_and_is_frozen_at_issue(self):
        self.configure_work_price()
        exec_void("DELETE FROM technical_labor_rates WHERE tipo_equipo='concentrador'")
        self.save();self.send()
        self.assertIn('tarifa de mano de obra',self.quote()['technical']['motivo_bloqueo'])
        self.charge(modo_cobro='trabajos');issued=self.issue()
        self.configure_work_price('40000.00')
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json()
        for item in data['items']:item['cantidad_realizada']=item['cantidad_prevista']
        self.save(items=data['items'],minutos_reales=180)
        unchanged=self.quote()
        self.assertEqual(unchanged['subtotal'],issued['subtotal'])
        self.assertFalse(unchanged['technical']['requiere_actualizacion'])

    def test_extension_keeps_work_charging_and_reviewed_prices(self):
        self.configure_work_price();self.save();self.send();quote=self.quote()
        self.charge(modo_cobro='trabajos',precios_trabajos={str(self.work_line(quote)):'30000'})
        original=self.issue();self.approve()
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json();data['items'][1]['cantidad_prevista']=3
        self.save(items=data['items']);self.send()
        self.client.force_authenticate(self.manager)
        version=self.client.post(self.quote_base+'versiones/',{},format='json')
        self.assertEqual(version.status_code,200,version.content)
        self.assertEqual(version.json()['technical']['labor_snapshot']['modo_cobro'],'trabajos')
        self.assertEqual(Decimal(version.json()['tot_trabajos']),30000)
        self.issue();self.approve();self.approve()
        self.assertEqual(self.stock(),17)
        document=self.client.get(self.quote_base+f"pdf/?quote_id={original['quote_id']}")
        self.assertEqual(document.content,b'%PDF-documento-original')

    def test_schema_update_converts_final_price_drafts_and_drops_its_columns(self):
        from service.management.commands.apply_technical_interventions_schema import retire_final_price
        self.save(minutos_estimados=180);self.send();quote=self.quote()
        part=next(row for row in quote['items'] if row['tipo']=='repuesto')
        # Borrador con el cobro anterior: repuestos en $0 con su precio aparte y un renglón con el precio final.
        exec_void("""ALTER TABLE quote_items ADD COLUMN technical_final_price BOOLEAN NOT NULL DEFAULT FALSE,
                     ADD COLUMN precio_u_fuera_precio_final NUMERIC(12,2) NULL""")
        exec_void("""UPDATE quote_items SET precio_u_fuera_precio_final=precio_u,precio_u=0
                     WHERE quote_id=%s AND tipo IN ('repuesto','servicio')""",[quote['quote_id']])
        exec_void("DELETE FROM quote_items WHERE quote_id=%s AND tipo='mano_obra'",[quote['quote_id']])
        exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,technical_final_price)
                     VALUES (%s,'servicio','Revisión técnica · Precio final de la reparación',1,0,TRUE)""",[quote['quote_id']])
        exec_void("""UPDATE quotes SET labor_snapshot=labor_snapshot||'{"modo_cobro":"precio_final","precio_final_trabajo_id":1,"importe":"0.00"}'::jsonb
                     WHERE id=%s""",[quote['quote_id']])
        drafts,remaining=retire_final_price()
        self.assertEqual([row['id'] for row in drafts],[quote['quote_id']])
        self.assertFalse(remaining)
        self.assertFalse(q("""SELECT 1 AS x FROM information_schema.columns WHERE table_name='quote_items'
                              AND column_name IN ('technical_final_price','precio_u_fuera_precio_final')"""))
        converted=self.quote()
        self.assertEqual(converted['technical']['labor_snapshot']['modo_cobro'],'horas')
        self.assertNotIn('precio_final_trabajo_id',converted['technical']['labor_snapshot'])
        self.assertEqual(Decimal(converted['mano_obra']),Decimal('220.00'))
        self.assertEqual(next(row for row in converted['items'] if row['tipo']=='repuesto')['precio_u'],part['precio_u'])
        self.assertEqual(len([row for row in converted['items'] if row['tipo']=='servicio']),1)
        self.assertEqual(Decimal(converted['subtotal']),Decimal('220.00')+Decimal(part['subtotal']))

    def test_configured_fixed_prices_keep_confirmed_amounts(self):
        from service.management.commands.load_technical_fixed_prices import FIXED_PRICES
        self.assertEqual([Decimal(amount) for _,amount in FIXED_PRICES],list(map(Decimal,['35000','30000','40000','140000'])))

    def test_rate_administration_and_brand_override_are_frozen_at_issue(self):
        self.client.force_authenticate(self.manager)
        response=self.client.put('/api/tarifas-mano-obra/',dict(marca='Inogen',todos_los_tipos=True,
            primera_hora=500,hora_adicional=250,hora_desde_septima=100),format='json')
        self.assertEqual(response.status_code,200,response.content)
        # Una tarifa de la marca para un solo tipo no pisa la que vale para todos sus tipos.
        other=self.client.put('/api/tarifas-mano-obra/',dict(tipo_equipo='Otra referencia',marca=' inogen ',
            primera_hora=700,hora_adicional=350,hora_desde_septima=100),format='json')
        self.assertEqual(other.status_code,200,other.content)
        other_id=next(row['id'] for row in other.data['tarifas'] if row['tipo_equipo']=='otra referencia')
        duplicate=self.client.put('/api/tarifas-mano-obra/',dict(id=other_id,marca='inogen',todos_los_tipos=True,
            primera_hora=500,hora_adicional=250,hora_desde_septima=100),format='json')
        self.assertEqual(duplicate.status_code,400,duplicate.content)
        existing=q("SELECT id FROM marcas WHERE LOWER(nombre)='inogen' ORDER BY id LIMIT 1",one=True)
        brand=existing['id'] if existing else exec_returning("INSERT INTO marcas(nombre) VALUES ('Inogen') RETURNING id")
        exec_void('UPDATE devices SET marca_id=%s WHERE id=(SELECT device_id FROM ingresos WHERE id=%s)',[brand,self.ingreso])
        self.client.force_authenticate(self.tech)
        self.save(minutos_estimados=420);self.send()
        issued=self.issue()
        self.assertEqual(Decimal(issued['mano_obra']),Decimal('1850.00'))
        self.assertEqual(issued['technical']['labor_snapshot']['marca_tarifa'],'Inogen')
        self.assertEqual(Decimal(issued['technical']['labor_snapshot']['hora_desde_septima']),100)
        updated=self.client.put('/api/tarifas-mano-obra/',dict(marca='Inogen',todos_los_tipos=True,
            primera_hora=900,hora_adicional=500,hora_desde_septima=250),format='json')
        self.assertEqual(updated.status_code,200,updated.content)
        self.assertEqual(self.quote()['mano_obra'],issued['mano_obra'])

    def test_rate_api_keeps_legacy_additional_rate_when_third_band_is_omitted(self):
        self.client.force_authenticate(self.manager)
        response=self.client.put('/api/tarifas-mano-obra/',dict(tipo_equipo='Concentrador',
            primera_hora=100,hora_adicional=60,hora_desde_septima=30),format='json')
        self.assertEqual(response.status_code,200,response.content)
        response=self.client.put('/api/tarifas-mano-obra/',dict(tipo_equipo='Concentrador',primera_hora=100,hora_adicional=60),format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.client.force_authenticate(self.tech)
        self.save(minutos_estimados=390);self.send()
        self.assertEqual(Decimal(self.quote()['mano_obra']),Decimal('415.00'))

    def test_single_labor_time_preserves_history_and_calculates_decimal_hours(self):
        self.save(minutos_estimados=90,minutos_reales=40);self.send()
        quote=self.quote()
        self.assertEqual(Decimal(quote['mano_obra']),Decimal('130.00'))
        self.assertEqual(next(row['descripcion'] for row in quote['items'] if row['tipo']=='mano_obra'),'Mano de obra (1,5 h)')
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json()
        saved=self.client.patch(self.base,{'revision':data['revision'],'minutos_estimados':120},format='json')
        self.assertEqual(saved.status_code,200,saved.content)
        self.assertEqual(saved.json()['minutos_reales'],40)
        self.send()
        self.assertEqual(Decimal(self.quote()['mano_obra']),Decimal('160.00'))

    def test_technical_responses_and_commercial_permissions(self):
        self.save();self.send()
        for suffix in ['', 'repuestos/?q=TEC', 'trabajos/']:
            response=self.client.get(self.base+suffix)
            self.assertEqual(response.status_code,200,response.content)
            text=response.content.decode('utf-8')
            for secret in ['costo','precio','multiplicador','subtotal','importe']:
                self.assertNotIn(secret,text)
        self.assertEqual(self.client.get(self.quote_base).status_code,403)
        self.assertEqual(self.client.get('/api/tarifas-mano-obra/').status_code,403)
        # Un técnico no asignado ve la intervención, pero no la modifica.
        self.client.force_authenticate(self.other)
        seen=self.client.get(self.base)
        self.assertEqual(seen.status_code,200,seen.content)
        self.assertFalse(seen.json()['puede_editar'])
        self.assertEqual(self.client.patch(self.base,{'revision':seen.json()['revision'],'diagnostico':'Ajeno'},format='json').status_code,403)

    def test_stale_save_and_submission(self):
        data=self.save()
        response=self.client.patch(self.base,{'revision':data['revision']-1,'minutos_reales':50},format='json')
        self.assertEqual(response.status_code,409)
        response=self.client.post(self.base+'enviar/',{'revision':data['revision']-1},format='json')
        self.assertEqual(response.status_code,409)

    def test_technical_parts_include_configured_equipment_without_commercial_data(self):
        equipment = ['Longfian | JAY-5', 'Longfian | JAY-10 | Doble flujo']
        exec_void("UPDATE catalogo_repuestos SET estado=%s WHERE id=%s",['\n'.join(equipment),self.part])
        response=self.client.get(self.base+'repuestos/?q=TEC-TEST')
        self.assertEqual(response.status_code,200,response.content)
        part=next(row for row in response.json() if row['id']==self.part)
        self.assertEqual(set(part),{'id','codigo','nombre','tipo_articulo','requiere_lote_numero_serie','equipos_asociados','asociado'})
        self.assertEqual(part['equipos_asociados'],equipment)
        # Sin tipo cargado, la ficha es nueva: el buscador lo muestra junto al nombre.
        self.assertEqual(part['tipo_articulo'],'nuevo')
        self.assertFalse(part['requiere_lote_numero_serie'])
        exec_void("UPDATE catalogo_repuestos SET estado=NULL WHERE id=%s",[self.part])
        response=self.client.get(self.base+'repuestos/?q=TEC-TEST')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(next(row for row in response.json() if row['id']==self.part)['equipos_asociados'],[])

    def test_part_traceability_is_optional_or_required_by_the_catalog(self):
        saved=self.save()
        part=next(item for item in saved['items'] if item['tipo']=='repuesto')
        part['cantidad_realizada']=part['cantidad_prevista']
        part['lote_numero_serie']='NS-MANUAL-1'
        saved=self.save(items=saved['items'])
        stored=next(item for item in saved['items'] if item['tipo']=='repuesto')
        self.assertEqual(stored['lote_numero_serie'],'NS-MANUAL-1')

        exec_void('UPDATE catalogo_repuestos SET bejerman_controla_partida=TRUE WHERE id=%s',[self.part])
        stored['lote_numero_serie']=''
        response=self.client.patch(self.base,{'revision':saved['revision'],'items':saved['items']},format='json')
        self.assertEqual(response.status_code,400,response.content)
        self.assertIn('lote o número de serie',response.content.decode('utf-8'))

        stored['lote_numero_serie']='LOTE-OBLIGATORIO-2'
        response=self.client.patch(self.base,{'revision':saved['revision'],'items':saved['items']},format='json')
        self.assertEqual(response.status_code,200,response.content)
        tracked=next(item for item in response.json()['items'] if item['tipo']=='repuesto')
        self.assertTrue(tracked['requiere_lote_numero_serie'])
        self.assertEqual(tracked['lote_numero_serie'],'LOTE-OBLIGATORIO-2')

    def test_parts_search_matches_every_word_and_offers_similar_parts_on_request(self):
        exec_void("UPDATE catalogo_repuestos SET nombre='Carcasa frontal para concentrador TEC-JAY (usada)' WHERE id=%s",[self.part])
        other=exec_returning("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda,stock_on_hand,stock_min)
                                VALUES ('TEC-TEST-OTRO','Rueda para concentrador TEC-JAY',10,'ARS',5,0) RETURNING id""")
        # Las palabras se buscan por separado y en cualquier orden.
        found=self.client.get(self.base+'repuestos/',{'q':'tec-jay carcasa'})
        self.assertEqual(found.status_code,200,found.content)
        self.assertEqual([row['id'] for row in found.json()],[self.part])
        self.assertNotIn('parecido',found.json()[0])
        requested='Carcasa posterior para concentrador TEC-JAY (usada)'
        self.assertEqual(self.client.get(self.base+'repuestos/',{'q':requested}).json(),[])
        # Quien resuelve la solicitud ve los más parecidos para no duplicar fichas.
        similar=self.client.get(self.base+'repuestos/',{'q':requested,'parecidos':'1'}).json()
        self.assertEqual(similar[0]['id'],self.part)
        self.assertIn(other,[row['id'] for row in similar])
        self.assertTrue(all(row['parecido'] for row in similar))
        self.assertEqual(self.client.get(self.base+'repuestos/',{'q':'para (de)','parecidos':'1'}).json(),[])

    def test_parts_search_ignores_accents_and_compares_numbers(self):
        exec_void("UPDATE catalogo_repuestos SET nombre='Pack Batería TEC-JAY 3,6V 80mA Ni-Mh' WHERE id=%s",[self.part])
        found=self.client.get(self.base+'repuestos/',{'q':'bateria tec-jay 3.6v'})
        self.assertEqual(found.status_code,200,found.content)
        self.assertEqual([row['id'] for row in found.json()],[self.part])
        requested={'q':'pila tec-jay 3.6V 80mAh','parecidos':'1'}
        self.assertIn(self.part,[row['id'] for row in self.client.get(self.base+'repuestos/',requested).json()])
        # 3,6 no es 13,6 ni 80 es 180: los números se comparan enteros.
        exec_void("UPDATE catalogo_repuestos SET nombre='Pack TEC-JAY 13,6V 180mA' WHERE id=%s",[self.part])
        self.assertNotIn(self.part,[row['id'] for row in self.client.get(self.base+'repuestos/',requested).json()])

    def test_pending_requests_include_the_order_equipment(self):
        self.set_equipment('Doble flujo')
        created=self.client.post('/api/solicitudes-catalogo/',dict(ingreso_id=self.ingreso,tipo='repuesto',nombre='Pieza faltante'),format='json')
        self.assertEqual(created.status_code,201,created.content)
        self.client.force_authenticate(self.manager)
        rows=self.client.get('/api/solicitudes-catalogo/').json()
        row=next(row for row in rows if row['id']==created.json()['id'])
        self.assertEqual(row['equipo'],'Marca técnica de prueba | Modelo T-1 | Doble flujo')

    def set_equipment(self,variante):
        brand=q("SELECT id FROM marcas WHERE nombre='Marca técnica de prueba'",one=True)
        brand=brand['id'] if brand else exec_returning("INSERT INTO marcas(nombre) VALUES ('Marca técnica de prueba') RETURNING id")
        model=q("SELECT id FROM models WHERE marca_id=%s",[brand],one=True)
        model=model['id'] if model else exec_returning("INSERT INTO models(marca_id,nombre,tipo_equipo) VALUES (%s,'Modelo T-1','Concentrador') RETURNING id",[brand])
        exec_void("UPDATE devices SET marca_id=%s,model_id=%s,variante=%s WHERE id=(SELECT device_id FROM ingresos WHERE id=%s)",[brand,model,variante,self.ingreso])

    def clear_work_equipment(self):
        # La base de demostración ya asocia sus trabajos con los equipos donde se usaron.
        exec_void("UPDATE technical_work_catalog SET equipos='' WHERE id=%s",[self.work])

    def work_equipment(self):
        return q('SELECT equipos FROM technical_work_catalog WHERE id=%s',[self.work],one=True)['equipos']

    def part_equipment(self):
        return q('SELECT estado FROM catalogo_repuestos WHERE id=%s',[self.part],one=True)['estado']

    def test_used_articles_are_associated_with_their_equipment(self):
        self.clear_work_equipment();self.set_equipment('Doble flujo')
        other=exec_returning("""INSERT INTO catalogo_repuestos(codigo,nombre,costo_neto,costo_moneda,stock_on_hand,stock_min)
                                VALUES ('TEC-TEST-OTRO','Repuesto de otro equipo',10,'ARS',5,0) RETURNING id""")
        works=self.client.get(self.base+'trabajos/')
        self.assertEqual(works.status_code,200,works.content)
        self.assertFalse(any(row['asociado'] for row in works.json()))
        self.save();self.save()
        self.assertEqual(self.work_equipment(),'Marca técnica de prueba | Modelo T-1')
        self.assertEqual(self.part_equipment(),'Marca técnica de prueba | Modelo T-1 | Doble flujo')
        works=self.client.get(self.base+'trabajos/').json()
        self.assertEqual([row['id'] for row in works if row['asociado']],[self.work])
        parts=self.client.get(self.base+'repuestos/?q=TEC-TEST').json()
        self.assertEqual([(row['id'],row['asociado']) for row in parts],[(self.part,True),(other,False)])
        # Otra variante del mismo modelo ya tiene el trabajo y suma su línea en el repuesto.
        self.set_equipment('Simple')
        self.save()
        self.assertEqual(self.work_equipment(),'Marca técnica de prueba | Modelo T-1')
        self.assertEqual(self.part_equipment(),'Marca técnica de prueba | Modelo T-1 | Doble flujo\nMarca técnica de prueba | Modelo T-1 | Simple')

    def test_brand_association_covers_its_models_and_devices_without_model_are_not_associated(self):
        before=self.work_equipment()
        self.save()
        self.assertEqual(self.work_equipment(),before)
        self.assertIsNone(self.part_equipment())
        exec_void("UPDATE catalogo_repuestos SET estado='MARCA TECNICA DE PRUEBA' WHERE id=%s",[self.part])
        self.set_equipment('')
        self.save()
        self.assertEqual(self.part_equipment(),'MARCA TECNICA DE PRUEBA')

    def test_work_equipment_is_managed_only_by_administration(self):
        self.clear_work_equipment();self.set_equipment('');self.save()
        works=self.client.get(self.base+'trabajos/')
        self.assertEqual(works.status_code,200,works.content)
        self.assertTrue(all(set(row)=={'id','nombre','asociado'} for row in works.json()))
        self.assertEqual(self.client.patch(f'/api/catalogo-trabajos/{self.work}/',{'equipos':[]},format='json').status_code,403)
        self.client.force_authenticate(self.manager)
        listed=next(row for row in self.client.get('/api/catalogo-trabajos/?todos=1').json() if row['id']==self.work)
        self.assertEqual(listed['equipos'],['Marca técnica de prueba | Modelo T-1'])
        self.assertEqual(self.client.patch(f'/api/catalogo-trabajos/{self.work}/',{'equipos':'texto'},format='json').status_code,400)
        response=self.client.patch(f'/api/catalogo-trabajos/{self.work}/',{'equipos':[]},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.work_equipment(),'')
        # Quien solo ve la intervención consulta el catálogo, pero no corrige sus equipos.
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.base+'trabajos/').status_code,200)
        self.assertEqual(self.client.patch(f'/api/catalogo-trabajos/{self.work}/',{'equipos':[]},format='json').status_code,403)

    def test_progress_keeps_scope_and_quoted_price(self):
        self.save();self.send();issued=self.issue()
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json()
        for item in data['items']:item['cantidad_realizada']=item['cantidad_prevista']
        result=self.save(items=data['items'],minutos_reales=150)
        self.assertEqual(result['scope_revision'],issued['technical']['technical_revision'])
        quote=self.quote()
        self.assertEqual(quote['mano_obra'],issued['mano_obra'])
        self.assertFalse(quote['technical']['requiere_actualizacion'])

    def test_changes_during_review_prevent_issue(self):
        self.save();self.send();quote=self.quote()
        self.client.force_authenticate(self.tech);self.save(diagnostico='Diagnóstico corregido.')
        self.client.force_authenticate(self.manager)
        response=self.client.post(self.quote_base+'emitir/',{'technical_revision':quote['technical']['technical_revision']},format='json')
        self.assertEqual(response.status_code,409)

    def test_execution_of_previously_selected_inactive_articles(self):
        self.save();self.send();issued=self.issue()
        exec_void("UPDATE technical_work_catalog SET activo=FALSE WHERE id=%s",[self.work])
        exec_void("UPDATE catalogo_repuestos SET activo=FALSE WHERE id=%s",[self.part])
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json()
        for item in data['items']:item['cantidad_realizada']=item['cantidad_prevista']
        saved=self.save(items=data['items'],minutos_reales=100)
        self.assertEqual(saved['scope_revision'],issued['technical']['technical_revision'])
        extra=dict(tipo='trabajo',trabajo_id=self.work,cantidad_prevista=1,cantidad_realizada=0)
        result=self.client.patch(self.base,{'revision':saved['revision'],'items':[*saved['items'],extra]},format='json')
        self.assertEqual(result.status_code,400)

    def test_missing_rate_blocks_issue_until_review(self):
        exec_void("DELETE FROM technical_labor_rates WHERE tipo_equipo='concentrador'")
        self.save();self.send();quote=self.quote()
        self.assertTrue(quote['technical']['labor_snapshot']['tarifa_pendiente'])
        response=self.client.post(self.quote_base+'emitir/',{'technical_revision':quote['technical']['technical_revision']},format='json')
        self.assertEqual(response.status_code,400)
        self.client.put('/api/tarifas-mano-obra/',dict(tipo_equipo='Concentrador',primera_hora=100,hora_adicional=60),format='json')
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'minutos_presupuestados':80},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.issue()

    def test_no_fault_global_fee_and_bonus(self):
        self.save(sin_falla=True,minutos_estimados=0);self.send()
        quote=self.quote();self.assertEqual(Decimal(quote['mano_obra']),35)
        # «bonificado» es el campo de las pantallas anteriores: deja el diagnóstico sin cobrar.
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'bonificado':True},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(Decimal(response.json()['mano_obra']),0)
        self.assertFalse(response.json()['technical']['labor_snapshot']['diagnostico']['cobrar'])
        self.issue()

    def test_no_fault_charges_by_work_starting_with_the_diagnostic_fee(self):
        self.configure_work_price('500.00');self.save(sin_falla=True,minutos_estimados=0);self.send()
        quote=self.quote();labor=quote['technical']['labor_snapshot']
        part=next(row for row in quote['items'] if row['tipo']=='repuesto')
        self.assertEqual(labor['modo_cobro'],'trabajos')
        self.assertEqual(labor['diagnostico'],dict(cobrar=True,precio_catalogo='35.00',precio_revisado=None,precio='35.00'))
        # El trabajo cargado queda sin cobrar hasta que el jefe lo tilda.
        self.assertFalse(labor['trabajos'][0]['cobrar'])
        self.assertEqual((Decimal(quote['mano_obra']),Decimal(quote['tot_trabajos'])),(Decimal(35),Decimal(0)))
        self.assertIsNone(quote['technical']['motivo_bloqueo'])
        line=str(self.work_line(quote))
        quote=self.charge(cobrar_trabajos={line:True},precio_diagnostico='20')
        self.assertEqual((Decimal(quote['mano_obra']),Decimal(quote['tot_trabajos'])),(Decimal(20),Decimal(500)))
        self.assertEqual(next(row['descripcion'] for row in quote['items'] if row['tipo']=='mano_obra'),'Diagnóstico y limpieza')
        # Sin nada tildado se cobran solo los repuestos, y el diagnóstico figura bonificado.
        quote=self.charge(cobrar_trabajos={line:False},cobrar_diagnostico=False)
        self.assertEqual(Decimal(quote['subtotal']),Decimal(part['subtotal']))
        self.assertEqual(next(row['descripcion'] for row in quote['items'] if row['tipo']=='mano_obra'),'Diagnóstico y limpieza (bonificado)')
        self.assertIsNone(quote['technical']['motivo_bloqueo'])
        # El importe corregido se conserva hasta borrarlo, que vuelve a la tarifa general.
        quote=self.charge(cobrar_diagnostico=True)
        self.assertEqual(Decimal(quote['mano_obra']),20)
        quote=self.charge(precio_diagnostico=None)
        self.assertEqual(Decimal(quote['mano_obra']),35)
        self.issue()

    def test_unchecked_work_is_not_charged_and_needs_no_price(self):
        exec_void('UPDATE technical_work_catalog SET precio=NULL WHERE id=%s',[self.work])
        self.save();self.send();quote=self.charge(modo_cobro='trabajos')
        self.assertTrue(quote['technical']['labor_snapshot']['trabajos'][0]['cobrar'])
        self.assertIn('Falta el precio de 1 trabajo',quote['technical']['motivo_bloqueo'])
        quote=self.charge(cobrar_trabajos={str(self.work_line(quote)):False})
        self.assertIsNone(quote['technical']['motivo_bloqueo'])
        self.assertEqual(Decimal(quote['tot_trabajos']),0)
        self.assertEqual(Decimal(quote['subtotal']),Decimal(quote['tot_repuestos']))
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'cobrar_trabajos':{'999999':True}},format='json')
        self.assertEqual(response.status_code,400,response.content)
        response=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'cobrar_trabajos':{str(self.work_line(quote)):'si'}},format='json')
        self.assertEqual(response.status_code,400,response.content)
        self.issue()

    def test_previous_no_fault_calculation_moves_to_work_charging(self):
        self.configure_work_price('500.00');self.save(sin_falla=True,minutos_estimados=0);self.send();quote=self.quote()
        # Así quedaba guardado antes: fijo por horas con la tarifa general bonificada y sin «diagnostico».
        exec_void("""UPDATE quotes SET labor_snapshot=(labor_snapshot-'diagnostico')
                     ||'{"modo_cobro":"horas","bonificado":true,"importe":"0.00"}'::jsonb WHERE id=%s""",[quote['quote_id']])
        quote=self.charge()
        labor=quote['technical']['labor_snapshot']
        self.assertEqual(labor['modo_cobro'],'trabajos')
        self.assertFalse(labor['diagnostico']['cobrar'])
        self.assertFalse(labor['trabajos'][0]['cobrar'])
        self.assertEqual((Decimal(quote['mano_obra']),Decimal(quote['tot_trabajos'])),(Decimal(0),Decimal(0)))

    def test_pending_request_requires_resolution(self):
        self.save()
        response=self.client.post('/api/solicitudes-catalogo/',dict(ingreso_id=self.ingreso,tipo='trabajo',nombre='Calibración solicitada'),format='json')
        self.assertEqual(response.status_code,201,response.content)
        data=self.client.get(self.base).json()
        self.assertEqual(data['estado_revision'],'alta_pendiente')
        self.assertEqual(self.client.post(self.base+'enviar/',{'revision':data['revision']},format='json').status_code,400)
        self.assertEqual(q('SELECT estado::text,fecha_servicio FROM ingresos WHERE id=%s',[self.ingreso],one=True),
                         dict(estado='ingresado',fecha_servicio=None))
        self.client.force_authenticate(self.manager)
        created=self.client.post('/api/catalogo-trabajos/',{'nombre':'Calibración solicitada'},format='json')
        result=self.client.patch(f"/api/solicitudes-catalogo/{response.json()['id']}/",{'estado':'aprobada','catalog_id':created.json()['id']},format='json')
        self.assertEqual(result.status_code,200,result.content)
        self.client.force_authenticate(self.tech);self.send()
        self.assertEqual(len(self.client.get(self.base).json()['items']),3)

    def test_approved_extension_consumes_only_difference_and_preserves_document(self):
        self.save();self.send()
        # El jefe elige de qué depósito sale un repuesto de la carga técnica, y la ampliación lo conserva.
        part=next(row for row in self.quote()['items'] if row['tipo']=='repuesto')
        chosen=self.client.patch(self.quote_base+f"items/{part['id']}/",{'stock_deposito':'SAR'},format='json')
        self.assertEqual(chosen.status_code,200,chosen.content)
        original=self.issue();self.approve();self.approve()
        self.assertEqual(self.stock(),19)
        self.client.force_authenticate(self.tech)
        current=self.client.get(self.base).json()
        current['items'][1]['cantidad_prevista']=3
        self.save(items=current['items']);self.send()
        self.client.force_authenticate(self.manager)
        version=self.client.post(self.quote_base+'versiones/',{},format='json')
        self.assertEqual(version.status_code,200,version.content)
        self.assertEqual(next(row for row in version.json()['items'] if row['tipo']=='repuesto')['stock_deposito'],'SAR')
        self.assertEqual(self.stock(),19)
        self.issue();self.approve();self.approve()
        self.assertEqual(self.stock(),17)
        old=q("SELECT estado::text FROM quotes WHERE id=%s",[original['quote_id']],one=True)
        self.assertEqual(old['estado'],'sustituido')
        response=self.client.get(self.quote_base+f"pdf/?quote_id={original['quote_id']}")
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.content,b'%PDF-documento-original')
        self.assertEqual(q("SELECT COUNT(*) AS n FROM quotes WHERE ingreso_id=%s AND estado='aprobado'",[self.ingreso],one=True)['n'],1)

    def test_emitted_items_are_immutable(self):
        self.save();self.send();quote=self.issue()
        item=quote['items'][0]
        response=self.client.patch(self.quote_base+f"items/{item['id']}/",{'precio_u':999},format='json')
        self.assertEqual(response.status_code,400)

    def test_individual_permission_override(self):
        exec_void("INSERT INTO user_permission_overrides(user_id,permission_code,effect) VALUES (%s,'action.presupuesto.manage','allow')",[self.other.id])
        self.client.force_authenticate(self.other)
        response=self.client.put('/api/tarifas-mano-obra/',dict(tipo_equipo='Otro equipo',primera_hora=50,hora_adicional=20),format='json')
        self.assertEqual(response.status_code,200,response.content)

    def test_repeated_submission_preserves_reviewed_hours_and_part_price(self):
        self.save();self.send();quote=self.quote()
        part=next(row for row in quote['items'] if row['tipo']=='repuesto')
        result=self.client.patch(self.quote_base+f"items/{part['id']}/",{'precio_u':99},format='json')
        self.assertEqual(result.status_code,200,result.content)
        result=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'minutos_presupuestados':120},format='json')
        self.assertEqual(result.status_code,200,result.content)
        self.client.force_authenticate(self.tech);self.send()
        quote=self.quote()
        self.assertEqual(Decimal(quote['mano_obra']),160)
        self.assertEqual(Decimal(next(row for row in quote['items'] if row['tipo']=='repuesto')['precio_u']),99)

    def test_scope_has_one_source_and_malformed_catalog_items_are_rejected(self):
        data=self.save();self.send();quote=self.quote()
        part=next(row for row in quote['items'] if row['tipo']=='repuesto')
        self.assertEqual(self.client.patch(self.quote_base+f"items/{part['id']}/",{'qty':5},format='json').status_code,400)
        self.assertEqual(self.client.post(self.quote_base+'items/',{'tipo':'repuesto','qty':1,'descripcion':'Duplicado','precio_u':20},format='json').status_code,400)
        self.client.force_authenticate(self.tech)
        response=self.client.patch(self.base,{'revision':data['revision'],'items':[{'tipo':'repuesto','repuesto_id':'inválido'}]},format='json')
        self.assertEqual(response.status_code,400)

    def test_history_preserves_legacy_text_and_hides_commercial_changes(self):
        exec_void("UPDATE ingresos SET trabajos_realizados='Texto histórico conservado.' WHERE id=%s",[self.ingreso])
        data=self.save()
        self.assertEqual(data['trabajos_historicos'],'Texto histórico conservado.')
        self.send();self.issue()
        self.client.force_authenticate(self.tech)
        response=self.client.get(f'/api/ingresos/{self.ingreso}/historial/')
        self.assertEqual(response.status_code,200,response.content)
        for row in response.json():
            self.assertNotIn(row['table_name'],['quotes','quote_items','technical_labor_rates','technical_billing_config'])

    def test_portal_extension_uses_same_stock_delta(self):
        from service.views.portal_integration_views import _approve_budget_from_portal
        self.save();self.send();self.issue();self.approve()
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json();data['items'][1]['cantidad_prevista']=3
        self.save(items=data['items']);self.send()
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(self.quote_base+'versiones/',{},format='json').status_code,200)
        issued=self.issue()
        with patch('service.views.portal_integration_views._save_budget_pdf_copy'):
            self.assertTrue(_approve_budget_from_portal({'id':self.ingreso,'quote_id':issued['quote_id']})[0])
            self.assertFalse(_approve_budget_from_portal({'id':self.ingreso,'quote_id':issued['quote_id']})[0])
        self.assertEqual(self.stock(),17)

    def test_real_pdf_renders_structured_diagnosis_and_work(self):
        import fitz
        self.save();self.send();quote=self.quote()
        result=self.client.post(self.quote_base+'emitir/',{'technical_revision':quote['technical']['technical_revision']},format='json')
        self.assertEqual(result.status_code,200,result.content)
        response=self.client.get(self.quote_base+'pdf/')
        self.assertEqual(response.status_code,200,response.content)
        with fitz.open(stream=response.content,filetype='pdf') as document:
            text='\n'.join(page.get_text() for page in document)
        self.assertIn('No concentra correctamente.',text)
        self.assertIn('Filtro técnico de prueba',text)

    def test_existing_pdf_download_uses_frozen_title_without_changing_bytes(self):
        import fitz
        from urllib.parse import quote
        title='OS 00021-1 Centro Respiratorio del Sur · DEMO'
        with fitz.open() as document:
            document.new_page()
            document.set_metadata({'title':title})
            pdf=document.tobytes()
        self.save();self.send();current=self.quote()
        with patch('service.views.quotes_views.render_quote_pdf',return_value=('nombre-anterior.pdf',pdf)):
            issued=self.client.post(self.quote_base+'emitir/',{'technical_revision':current['technical']['technical_revision']},format='json')
        self.assertEqual(issued.status_code,200,issued.content)
        response=self.client.get(self.quote_base+f"pdf/?quote_id={current['quote_id']}")
        self.assertEqual(response.status_code,200,response.content)
        self.assertTrue(response['Content-Disposition'].startswith('inline;'))
        self.assertIn(quote(title+'.pdf'),response['Content-Disposition'])
        self.assertEqual(response.content,pdf)
        metadata=self.client.get(self.quote_base+f"pdf-info/?quote_id={current['quote_id']}")
        self.assertEqual(metadata.status_code,200,metadata.content)
        self.assertEqual(metadata.json()['filename'],title+'.pdf')
        named_url=metadata.json()['url']
        self.assertTrue(named_url.endswith('/'+quote(title+'.pdf')+f"?quote_id={current['quote_id']}"),named_url)
        named=self.client.get(named_url)
        self.assertEqual(named.status_code,200,named.content)
        self.assertEqual(named.content,pdf)
        self.assertEqual(named['Content-Location'],named_url)
        incorrect=self.client.get(named_url.replace(quote(title+'.pdf'),'nombre-incorrecto.pdf'))
        self.assertEqual(incorrect.status_code,302)
        self.assertEqual(incorrect['Location'],named_url)
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.get(self.quote_base+'pdf/').status_code,403)
        self.assertEqual(self.client.get(named_url).status_code,403)
        self.assertEqual(self.client.get(self.quote_base+'pdf-info/').status_code,403)

    def test_complete_repair_keeps_real_time(self):
        self.save();self.send();self.issue();self.approve()
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json()
        for item in data['items']:item['cantidad_realizada']=item['cantidad_prevista']
        self.save(items=data['items'],minutos_reales=110)
        response=self.client.post(f'/api/ingresos/{self.ingreso}/reparado/',{},format='json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(q("SELECT estado::text FROM ingresos WHERE id=%s",[self.ingreso],one=True)['estado'],'reparado')
        self.assertEqual(self.client.get(self.base).json()['minutos_reales'],110)

    def test_technician_must_request_catalog_creation(self):
        result=self.client.post('/api/repuestos/',{'subrubro_codigo':'1208','nombre':'Alta sin revisión'},format='json')
        self.assertEqual(result.status_code,403)
        result=self.client.post('/api/catalogo-trabajos/',{'nombre':'Alta sin revisión'},format='json')
        self.assertEqual(result.status_code,403)

    def test_technician_enabled_by_management_creates_parts(self):
        # Habilitado por jefatura, por 24 h o sin vencimiento, el técnico da de alta repuestos como jefatura.
        exec_void("INSERT INTO repuestos_stock_permisos(tecnico_id,enabled_by,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                  [self.tech.id,self.manager.id])
        result=self.client.post('/api/repuestos/',{'subrubro_codigo':'1208','nombre':'Alta habilitada por 24 h'},format='json')
        self.assertEqual(result.status_code,201,result.content)
        self.client.force_authenticate(self.other)
        result=self.client.post('/api/repuestos/',{'subrubro_codigo':'1208','nombre':'Alta sin habilitación'},format='json')
        self.assertEqual(result.status_code,403)
        exec_void("INSERT INTO user_permission_overrides(user_id,permission_code,effect) VALUES (%s,'action.spare_parts.manage_permanent','allow')",
                  [self.other.id])
        result=self.client.post('/api/repuestos/',{'subrubro_codigo':'1208','nombre':'Alta con permiso permanente'},format='json')
        self.assertEqual(result.status_code,201,result.content)

    def test_legacy_approved_budget_is_changed_by_annulling_it_first(self):
        initial=self.quote()
        exec_void("INSERT INTO quote_items(quote_id,tipo,repuesto_id,descripcion,qty,precio_u) VALUES (%s,'repuesto',%s,'Filtro anterior',1,20)",[initial['quote_id'],self.part])
        with patch('service.views.quotes_views.render_quote_pdf',return_value=('Anterior.pdf',b'%PDF-anterior')):
            issued=self.client.post(self.quote_base+'emitir/',{},format='json')
        self.assertEqual(issued.status_code,200,issued.content)
        self.approve()
        self.assertFalse(self.quote()['can_create_new_version'])
        # Un presupuesto aprobado no se modifica con una versión nueva: primero se revoca la aprobación.
        response=self.client.post(self.quote_base+'versiones/',{},format='json')
        self.assertEqual(response.status_code,400,response.content)
        with patch('service.views.quotes_views.notify_quote_approved_annulled',return_value={'notified':False}):
            cancelled=self.client.post(self.quote_base+'anular/',{'motivo':'Se agrega un filtro que pidió el cliente.'},format='json')
        self.assertEqual(cancelled.status_code,200,cancelled.content)
        draft=cancelled.json()
        self.assertTrue(draft['is_editable'])
        self.assertIsNone(draft['technical'])
        self.assertEqual(draft['version_num'],2)
        result=self.client.patch(self.quote_base+f"items/{draft['items'][0]['id']}/",{'qty':3},format='json')
        self.assertEqual(result.status_code,200,result.content)
        with patch('service.views.quotes_views.render_quote_pdf',return_value=('Ampliado.pdf',b'%PDF-ampliado')):
            self.assertEqual(self.client.post(self.quote_base+'emitir/',{},format='json').status_code,200)
        self.approve();self.approve()
        self.assertEqual(self.stock(),17)

    def test_existing_no_fault_action_selects_the_global_diagnostic_fee(self):
        self.save()
        result=self.client.post(f'/api/ingresos/{self.ingreso}/controlado-sin-defecto/',{},format='json')
        self.assertEqual(result.status_code,200,result.content)
        self.assertTrue(self.client.get(self.base).json()['sin_falla'])
        self.send()
        self.assertEqual(Decimal(self.quote()['mano_obra']),35)

    def test_diagnosis_deny_is_effective_even_with_budget_permission(self):
        exec_void("INSERT INTO user_permission_overrides(user_id,permission_code,effect) VALUES (%s,'action.presupuesto.manage','allow'),(%s,'action.ingreso.edit_diagnosis','deny')",[self.tech.id,self.tech.id])
        result=self.client.patch(self.base,{'revision':0,'diagnostico':'No permitido'},format='json')
        self.assertEqual(result.status_code,403)

    def test_cancelling_unapproved_extension_keeps_consumed_baseline(self):
        self.save();self.send();self.issue();self.approve()
        self.client.force_authenticate(self.tech)
        data=self.client.get(self.base).json();data['items'][1]['cantidad_prevista']=3
        self.save(items=data['items']);self.send()
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(self.quote_base+'versiones/',{},format='json').status_code,200)
        self.issue()
        result=self.client.post(self.quote_base+'anular/',{},format='json')
        self.assertEqual(result.status_code,200,result.content)
        self.issue();self.approve()
        self.assertEqual(self.stock(),17)

    def reject(self):
        self.client.force_authenticate(self.manager)
        with patch('service.views.quotes_views.notify_presupuesto_rechazado_reparado'), \
             patch('service.views.quotes_views.notify_quote_approved_annulled',return_value={'notified':False}):
            response=self.client.post(self.quote_base+'rechazar/',{'rechazo_comentario':'El cliente no acepta.',
                                      'presupuesto_rechazado_cobro_neto':'1000'},format='json')
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def stock(self):
        # Bejerman descuenta el stock: queda el inicial menos los consumos vigentes, netos de sus reversiones.
        consumed = Decimal(0)
        for row in q("SELECT tipo,request_payload FROM repuestos_presupuesto_operaciones WHERE ingreso_id=%s AND estado<>'cancelled'",[self.ingreso]) or []:
            payload = row['request_payload'] if isinstance(row['request_payload'],dict) else json.loads(row['request_payload'])
            quantity = sum(Decimal(item['cantidad']) for item in payload['items'] if item['repuesto_id']==self.part)
            consumed += quantity if row['tipo']=='consumo' else -quantity
        return 20-consumed

    def order_state(self):
        return q("SELECT estado::text AS estado FROM ingresos WHERE id=%s",[self.ingreso],one=True)['estado']

    def change_part_quantity(self,quantity):
        self.client.force_authenticate(self.tech)
        items=self.client.get(self.base).json()['items']
        for item in items:
            if item['tipo']=='repuesto':
                item['cantidad_prevista']=quantity
        self.save(items=items);self.send()

    def pending_ids(self):
        from django.db import connection
        from service.views.colas_views import _ids,_sql_pendientes_presupuesto
        with connection.cursor() as cur:
            return _ids(cur,_sql_pendientes_presupuesto(),[])

    def test_submit_records_the_state_event_and_an_extension_returns_to_pending(self):
        self.save()
        self.assertNotIn(self.ingreso,self.pending_ids())
        self.send()
        event=q("SELECT a_estado::text AS a_estado FROM ingreso_events WHERE ticket_id=%s ORDER BY id DESC LIMIT 1",[self.ingreso],one=True)
        self.assertEqual(event['a_estado'],'diagnosticado')
        self.assertIn(self.ingreso,self.pending_ids())
        self.issue();self.approve()
        self.assertEqual(self.order_state(),'reparar')
        self.assertNotIn(self.ingreso,self.pending_ids())
        self.change_part_quantity(2)
        self.assertEqual(self.order_state(),'diagnosticado')
        self.assertIn(self.ingreso,self.pending_ids())
        self.assertTrue(self.quote()['can_create_new_version'])

    def test_rejected_extension_rejects_everything_and_returns_the_approved_stock(self):
        self.save();self.send();self.issue();self.approve()
        self.assertEqual(self.stock(),19)
        self.change_part_quantity(2)
        self.client.force_authenticate(self.manager)
        created=self.client.post(self.quote_base+'versiones/',{},format='json')
        self.assertEqual(created.status_code,200,created.content)
        self.issue();self.reject()
        self.assertEqual(self.stock(),20)
        states=[row['estado'] for row in q("SELECT estado::text AS estado FROM quotes WHERE ingreso_id=%s ORDER BY version_num",[self.ingreso])]
        self.assertEqual(states,['anulado','rechazado'])
        self.assertEqual(q("SELECT presupuesto_estado::text AS p FROM ingresos WHERE id=%s",[self.ingreso],one=True)['p'],'rechazado')

    def test_rejection_can_be_reverted(self):
        self.save();self.send();self.issue();self.reject()
        self.assertTrue(self.quote()['can_revert_rejection'])
        reverted=self.client.post(self.quote_base+'revertir-rechazo/',{},format='json')
        self.assertEqual(reverted.status_code,200,reverted.content)
        row=q("""SELECT presupuesto_estado::text AS presupuesto,resolucion,presupuesto_rechazado_cobro_neto AS cobro
                 FROM ingresos WHERE id=%s""",[self.ingreso],one=True)
        self.assertEqual(row,dict(presupuesto='presupuestado',resolucion=None,cobro=None))
        self.approve()
        self.assertEqual(self.stock(),19)

    def test_after_a_rejection_the_technician_can_send_another_solution(self):
        self.save();self.send();self.issue();self.reject()
        self.change_part_quantity(3)
        self.assertEqual(self.order_state(),'diagnosticado')
        self.client.force_authenticate(self.manager)
        created=self.client.post(self.quote_base+'versiones/',{},format='json')
        self.assertEqual(created.status_code,200,created.content)
        self.assertEqual(created.json()['version_num'],2)

    def test_approved_quote_without_changes_is_annulled_and_copied_as_quoted(self):
        self.save();self.send()
        self.client.force_authenticate(self.manager)
        revised=self.client.patch(self.quote_base+'mano-obra-tecnica/',{'minutos_presupuestados':200},format='json')
        self.assertEqual(revised.status_code,200,revised.content)
        issued=self.issue();self.approve()
        self.assertFalse(self.quote()['can_create_new_version'])
        self.assertEqual(self.client.post(self.quote_base+'versiones/',{},format='json').status_code,400)
        with patch('service.views.quotes_views.notify_quote_approved_annulled',return_value={'notified':False}):
            cancelled=self.client.post(self.quote_base+'anular/',{'motivo':'El cliente pidió corregir el precio.'},format='json')
        self.assertEqual(cancelled.status_code,200,cancelled.content)
        self.assertEqual(Decimal(cancelled.json()['mano_obra']),Decimal(issued['mano_obra']))
        self.assertEqual(cancelled.json()['technical']['labor_snapshot']['minutos_presupuestados'],200)
        self.assertEqual(self.stock(),20)

    def test_annulling_after_the_technician_sent_a_fix_takes_the_sent_load(self):
        # OS 29953: el técnico corrigió la cantidad y la envió con el presupuesto ya emitido, y
        # después el jefe lo anuló. El reemplazo copiaba lo anulado y nadie podía incorporar la
        # corrección: el técnico la veía enviada y sobre un borrador no se abre otra versión.
        self.save();self.send();self.issue()
        self.change_part_quantity(2)
        self.client.force_authenticate(self.manager)
        cancelled=self.client.post(self.quote_base+'anular/',{'motivo':'Error en la cantidad de filtros.'},format='json')
        self.assertEqual(cancelled.status_code,200,cancelled.content)
        draft=cancelled.json()
        self.assertEqual(draft['version_num'],2)
        self.assertFalse(draft['technical']['requiere_actualizacion'])
        self.assertEqual([Decimal(item['qty']) for item in draft['items'] if item['tipo']=='repuesto'],[Decimal(2)])
        self.issue()

    def test_annulling_keeps_the_quoted_scope_while_the_change_is_not_sent(self):
        self.save();self.send();self.issue()
        self.client.force_authenticate(self.tech)
        items=self.client.get(self.base).json()['items']
        for item in items:
            if item['tipo']=='repuesto':
                item['cantidad_prevista']=2
        self.save(items=items)
        self.client.force_authenticate(self.manager)
        draft=self.client.post(self.quote_base+'anular/',{},format='json').json()
        self.assertTrue(draft['technical']['requiere_actualizacion'])
        self.assertEqual([Decimal(item['qty']) for item in draft['items'] if item['tipo']=='repuesto'],[Decimal(1)])
        # Al enviarla, la corrección entra al borrador.
        self.client.force_authenticate(self.tech)
        self.send()
        draft=self.quote()
        self.assertFalse(draft['technical']['requiere_actualizacion'])
        self.assertEqual([Decimal(item['qty']) for item in draft['items'] if item['tipo']=='repuesto'],[Decimal(2)])

    def test_deactivated_part_is_reported_instead_of_failing(self):
        self.save()
        exec_void("UPDATE catalogo_repuestos SET activo=FALSE WHERE id=%s",[self.part])
        current=self.client.get(self.base).json()
        response=self.client.post(self.base+'enviar/',{'revision':current['revision']},format='json')
        self.assertEqual(response.status_code,400,response.content)
        self.assertIn('fue desactivado en el catálogo',response.content.decode('utf-8'))

    def test_rate_hierarchy_uses_the_most_specific_scope(self):
        brand=exec_returning("INSERT INTO marcas(nombre) VALUES ('Marca de jerarquía') RETURNING id")
        model=exec_returning("INSERT INTO models(marca_id,nombre,tipo_equipo) VALUES (%s,'Modelo J-1','Concentrador') RETURNING id",[brand])
        exec_void("UPDATE devices SET marca_id=%s,model_id=%s,variante='Doble' WHERE id=(SELECT device_id FROM ingresos WHERE id=%s)",[brand,model,self.ingreso])
        rate=lambda: technical.matching_rate(technical.ingreso_data(self.ingreso))['primera_hora']
        self.assertEqual(rate(),100)
        for scope,first in [((None,'Marca de jerarquía',None,None),200),(('concentrador','Marca de jerarquía',None,None),300),
                            ((None,None,model,None),400),((None,None,model,'doble'),500)]:
            technical.save_rate(scope,first,60,None)
            self.assertEqual(rate(),first)
        # Otra variante del mismo modelo usa la tarifa del modelo.
        exec_void("UPDATE devices SET variante='Simple' WHERE id=(SELECT device_id FROM ingresos WHERE id=%s)",[self.ingreso])
        self.assertEqual(rate(),400)

    def test_metrics_count_work_prices_as_labor(self):
        from service.views.metricas_views import _revenue_sql
        quote_id=self.quote()['quote_id']
        exec_void("DELETE FROM quote_items WHERE quote_id=%s",[quote_id])
        exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u)
                     VALUES (%s,'repuesto','Pieza',2,300),(%s,'servicio','Revisión técnica',1,1000),(%s,'mano_obra','Mano de obra (1 h)',1,50)""",
                  [quote_id,quote_id,quote_id])
        labor,_=_revenue_sql('mano_obra')
        parts,_=_revenue_sql('repuesto')
        totals=q(f"SELECT SUM({labor}) AS labor,SUM({parts}) AS parts FROM quote_items qi WHERE qi.quote_id=%s",[quote_id],one=True)
        self.assertEqual((totals['labor'],totals['parts']),(1050,600))

    def test_pending_catalog_request_is_closed_with_the_order(self):
        self.save()
        created=self.client.post('/api/solicitudes-catalogo/',dict(ingreso_id=self.ingreso,tipo='repuesto',nombre='Pieza faltante'),format='json')
        self.assertEqual(created.status_code,201,created.content)
        exec_void("UPDATE ingresos SET estado='entregado' WHERE id=%s",[self.ingreso])
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get('/api/solicitudes-catalogo/').status_code,200)
        row=q("SELECT estado,respuesta FROM technical_catalog_requests WHERE id=%s",[created.json()['id']],one=True)
        self.assertEqual(row['estado'],'rechazada')
        self.assertIn('se cerró',row['respuesta'])
        self.client.force_authenticate(self.tech)
        again=self.client.post('/api/solicitudes-catalogo/',dict(ingreso_id=self.ingreso,tipo='repuesto',nombre='Otra pieza'),format='json')
        self.assertEqual(again.status_code,400,again.content)
