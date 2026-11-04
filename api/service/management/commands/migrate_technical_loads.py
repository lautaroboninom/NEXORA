"""Pasa las OS en curso a la carga técnica a partir de sus textos de diagnóstico y trabajos.

Sin --aplicar solo lee: arma la propuesta y, con --informe, la deja en un HTML para
revisarla. Con --aplicar crea la carga técnica de cada OS que todavía no la tiene, en
su propio savepoint, y vuelve a correr sin duplicar nada.
"""

import json
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from service import technical_interventions as technical
from service import technical_migration as migration
from service.models import User
from service.views.helpers import exec_returning, exec_void, q

ORDERS_SQL = """
SELECT i.id, i.estado::text AS estado, COALESCE(i.resolucion::text, '') AS resolucion,
       COALESCE(i.presupuesto_estado::text, '') AS presupuesto_estado, i.asignado_a,
       COALESCE(NULLIF(d.tipo_equipo, ''), m.tipo_equipo, '') AS tipo_equipo, COALESCE(b.nombre, '') AS marca,
       COALESCE(m.nombre, '') AS modelo,
       COALESCE(NULLIF(i.equipo_variante, ''), NULLIF(d.variante, ''), m.variante, '') AS variante,
       COALESCE(i.descripcion_problema, '') AS diagnostico, COALESCE(i.trabajos_realizados, '') AS trabajos
  FROM ingresos i
  JOIN devices d ON d.id = i.device_id
  LEFT JOIN models m ON m.id = d.model_id
  LEFT JOIN marcas b ON b.id = COALESCE(d.marca_id, m.marca_id)
 WHERE i.estado::text <> ALL(%s)
   AND NOT EXISTS (SELECT 1 FROM technical_interventions t WHERE t.ingreso_id = i.id)
   AND (%s::int[] IS NULL OR i.id = ANY(%s::int[]))
 ORDER BY i.id
"""


def load_orders(ids=None):
    orders = q(ORDERS_SQL, [sorted(technical.CLOSED_STATES), ids, ids]) or []
    for order in orders:
        quote = q("""SELECT id, COALESCE(version_num, 1) AS version, estado::text AS estado FROM quotes
                     WHERE ingreso_id=%s ORDER BY COALESCE(version_num, 1) DESC, id DESC LIMIT 1""", [order['id']], one=True)
        if quote:
            quote['items'] = q("""SELECT id, tipo::text AS tipo, descripcion, qty, repuesto_id, repuesto_codigo
                                  FROM quote_items WHERE quote_id=%s ORDER BY id""", [quote['id']]) or []
        order['presupuesto'] = quote
    return orders


def ensure_works():
    ids = {}
    for name in migration.WORKS:
        row = q('SELECT id FROM technical_work_catalog WHERE LOWER(BTRIM(nombre))=LOWER(%s)', [name], one=True)
        ids[name] = row['id'] if row else exec_returning(
            'INSERT INTO technical_work_catalog(nombre) VALUES (%s) RETURNING id', [name])
    return ids


def apply_proposal(proposal, order, by_code, work_ids, user):
    ingreso_id = order['id']
    technical._audit(user, ingreso_id)
    exec_void("""INSERT INTO technical_interventions(ingreso_id,revision,scope_revision,sin_falla,updated_by)
                 VALUES (%s,1,1,%s,%s)""", [ingreso_id, proposal['sin_falla'], user.id])
    for work in proposal['trabajos']:
        exec_void("""INSERT INTO technical_intervention_items(ingreso_id,tipo,trabajo_id,cantidad_prevista,cantidad_realizada)
                     VALUES (%s,'trabajo',%s,1,%s)""", [ingreso_id, work_ids[work['nombre']], 1 if work['realizado'] else 0])
    linked = {}
    for part in proposal['repuestos']:
        part_id = by_code[part['codigo']]['id']
        quantity = part['cantidad']
        item_id = exec_returning("""INSERT INTO technical_intervention_items(ingreso_id,tipo,repuesto_id,cantidad_prevista,cantidad_realizada)
                                    VALUES (%s,'repuesto',%s,%s,%s) RETURNING id""",
                                 [ingreso_id, part_id, quantity, quantity if part['realizado'] else 0])
        linked[part_id] = item_id
    requester = order['asignado_a'] or user.id
    for request in proposal['solicitudes']:
        exec_void("""INSERT INTO technical_catalog_requests(ingreso_id,tipo,nombre,cantidad,observaciones,created_by)
                     VALUES (%s,'repuesto',%s,%s,%s,%s)""",
                  [ingreso_id, request['nombre'], request['cantidad'],
                   f"Pedido al pasar la OS a la carga técnica, por «{request['origen']}».", requester])
    quote = order.get('presupuesto')
    if proposal['vinculo'] and quote:
        # Los ítems del presupuesto quedan unidos a la carga: no se duplican al enviarla.
        for item in quote['items']:
            if item['tipo'] == 'repuesto' and item['repuesto_id'] in linked:
                exec_void('UPDATE quote_items SET technical_item_id=%s WHERE id=%s', [linked.pop(item['repuesto_id']), item['id']])
        if proposal['vinculo'] == 'emitido':
            # Lo emitido ya es la versión de esta carga: no aparece como ampliación pendiente.
            exec_void("UPDATE technical_interventions SET submitted_revision=1,submitted_at=now() WHERE ingreso_id=%s", [ingreso_id])
            exec_void("UPDATE quotes SET technical_revision=1,technical_snapshot=%s::jsonb WHERE id=%s",
                      [technical._json(technical.technical_snapshot(ingreso_id)), quote['id']])
    technical.remember_equipment(technical.ingreso_data(ingreso_id))


class Command(BaseCommand):
    help = 'Arma la carga técnica de las OS en curso a partir de sus textos de diagnóstico y trabajos.'

    def add_arguments(self, parser):
        parser.add_argument('--informe', help='Ruta del HTML con la propuesta para revisar.')
        parser.add_argument('--propuesta', help='Ruta del JSON con la propuesta.')
        parser.add_argument('--ordenes', help='Números de OS separados por coma, para limitar la corrida.')
        parser.add_argument('--aplicar', action='store_true', help='Crea las cargas técnicas propuestas.')
        parser.add_argument('--usuario', help='Correo o id de quien aplica la migración (queda en la auditoría).')

    def handle(self, *args, **options):
        if not technical.available():
            raise CommandError('Falta el esquema de carga técnica: corré apply_technical_interventions_schema.')
        ids = [int(value) for value in options['ordenes'].split(',')] if options['ordenes'] else None
        orders = load_orders(ids)
        parts = q('SELECT id, codigo, nombre FROM catalogo_repuestos WHERE activo') or []
        by_code = {row['codigo']: row for row in parts}
        by_id = {row['id']: row for row in parts}
        proposals = [migration.interpret(order, by_code, by_id) for order in orders]
        created = [p for p in proposals if p['accion'] == 'crear']
        if options['propuesta']:
            Path(options['propuesta']).write_text(json.dumps(proposals, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        if options['informe']:
            html = migration.build_report(proposals, {o['id']: o for o in orders}, by_code, datetime.now())
            Path(options['informe']).write_text(html, encoding='utf-8')
        self.stdout.write(f'OS abiertas sin carga técnica: {len(orders)}; con carga propuesta: {len(created)}; '
                          f'omitidas: {len(proposals) - len(created)}.')
        if not options['aplicar']:
            self.stdout.write('Vista previa: no se escribió nada. Usá --aplicar para crear las cargas.')
            return
        value = str(options['usuario'] or '').strip()
        if not value:
            raise CommandError('Indicá con --usuario quién aplica la migración.')
        user = User.objects.filter(id=int(value)).first() if value.isdigit() else User.objects.filter(email__iexact=value).first()
        if user is None:
            raise CommandError('No existe el usuario indicado.')
        orders_by_id = {o['id']: o for o in orders}
        applied, failed = 0, []
        with transaction.atomic():
            work_ids = ensure_works()
            for proposal in created:
                try:
                    with transaction.atomic():
                        apply_proposal(proposal, orders_by_id[proposal['ingreso_id']], by_code, work_ids, user)
                    applied += 1
                except Exception as exc:  # una OS con datos inesperados no frena al resto
                    failed.append((proposal['ingreso_id'], str(exc)))
        for ingreso_id, error in failed:
            self.stderr.write(f'OS {ingreso_id:05d}: no se aplicó ({error}).')
        self.stdout.write(self.style.SUCCESS(f'Cargas técnicas creadas: {applied}. Con error: {len(failed)}.'))
