"""Emisor de consumos, devoluciones y ajustes por conteo con evidencia remota e identidad estable."""
from collections import defaultdict
from decimal import Decimal
import zlib

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import repuestos_unidades
from .bejerman_sdk import BejermanSDKClient
from .repuestos_bejerman_sync import code_key, fetch_stock, publish_stock
from .repuestos_compras import lookup_repuestos_stock_document
from .repuestos_stock import TIPOS_AJUSTE, decimal, execute, json_value, production_reservations, query, stock_lock

INBOUND_TYPES = ('reversion', 'ajuste_entrada')
# En los movimientos de STOCK el SDK lee la causa de esta clave, con tilde (manual del SDK,
# «Movimientos de Stock»). Comprobante_CodigoCausaEmision es la de ventas y compras: en
# stock se ignora sin error y la causa queda vacía en MovStock.mstcem_Cod.
CAUSA_KEY = 'Comprobante_CausaEmisión'
# Lo que se resta del depósito y por eso exige saldo antes de emitir.
OUTBOUND_TYPES = ('consumo', 'ajuste_salida')


def movement_cause(operation):
    if operation['tipo'] in TIPOS_AJUSTE:
        return str(getattr(settings, 'BEJERMAN_REPUESTOS_CAUSA_CONTEO', 'DS') or 'DS').strip()
    return str(getattr(settings, 'BEJERMAN_REPUESTOS_CAUSA_EMISION', 'REP') or 'REP').strip()


def emission_enabled(operation):
    """Los ajustes por conteo tienen su propio interruptor; los consumos, el general."""
    if operation['tipo'] in TIPOS_AJUSTE:
        return bool(getattr(settings, 'BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED', False))
    return bool(getattr(settings, 'BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED', False))


def disabled_message(operation):
    if operation['tipo'] in TIPOS_AJUSTE:
        return 'La emisión de ajustes por conteo está deshabilitada en este entorno.'
    return 'La emisión de movimientos de repuestos está deshabilitada en este entorno.'


def second_unit_flags(items):
    """Por repuesto, si la clase de su artículo tiene segunda unidad (None si no se leyó)."""
    ids = sorted({int(item['repuesto_id']) for item in items if item.get('repuesto_id')})
    if not ids:
        return {}
    rows = query('SELECT id,bejerman_tiene_um2 FROM catalogo_repuestos WHERE id=ANY(%s)', [ids]) or []
    return {int(row['id']): row.get('bejerman_tiene_um2') for row in rows}


def movement_payload(operation, deposit, items, um2=None):
    """Comprobante de stock del movimiento. `um2` indica, por repuesto, si la clase de su
    artículo tiene segunda unidad: una clase sin ella (Metros, Kilos) la registra en cero."""
    inbound = operation['tipo'] in INBOUND_TYPES
    origin = f"NEXORA-REP-{operation['id']}-{'ENT' if inbound else 'SAL'}-{deposit}"
    # Identidad propia por depósito: dos SAL de la misma aprobación no comparten
    # número, ni invaden el rango de los comprobantes numerados por OS.
    number = f"{90000000 + zlib.crc32(origin.encode('utf-8')) % 10000000:08d}"
    sign = 1 if inbound else -1
    payload = []
    for item in items:
        quantity = decimal(item['cantidad']) * sign
        tiene_um2 = (um2 or {}).get(int(item['repuesto_id'])) if item.get('repuesto_id') else None
        payload.append({
            'Comprobante_FechaEmision': timezone.localdate().isoformat(),
            'Comprobante_Tipo': 'ENT' if inbound else 'SAL',
            'Comprobante_Letra': '', 'Comprobante_PtoVenta': '', 'Comprobante_Numero': number,
            'Comprobante_Art_CodGen': item['codigo'], 'Comprobante_ArtCodTipo': '1',
            'Comprobante_ArtPartida': item.get('partida') or '',
            'Comprobante_ArtDeposito': deposit,
            'Comprobante_CantidadUM1': float(quantity),
            'Comprobante_CantidadUM2': float(repuestos_unidades.cantidad_um2(quantity, tiene_um2)),
            'Comprobante_PrecioTotalMonLocal': 0,
            CAUSA_KEY: movement_cause(operation),
            'Comprobante_IdOrigen': origin,
        })
    return origin, payload


def check_conversion_factor(operation, items):
    """El payload informa UM2 = UM1 (o cero sin segunda unidad): sólo es correcto con factor 1.

    Un ajuste por conteo exige el factor leído del maestro; un consumo de
    presupuesto conserva el comportamiento anterior mientras no se conozca.
    """
    ids = sorted({int(item['repuesto_id']) for item in items if item.get('repuesto_id')})
    if not ids:
        return
    rows = query('SELECT id,bejerman_codigo,bejerman_factor_conversion FROM catalogo_repuestos WHERE id=ANY(%s)', [ids])
    for row in rows or []:
        factor = row.get('bejerman_factor_conversion')
        if factor is None:
            if operation['tipo'] in TIPOS_AJUSTE:
                raise ValueError(f"Falta leer el factor de conversión de {row.get('bejerman_codigo')}; "
                                 'se completa con la próxima sincronización del catálogo.')
            continue
        if decimal(factor) != 1:
            raise ValueError(f"{row.get('bejerman_codigo')} tiene factor de conversión {decimal(factor).normalize():f}: "
                             'el movimiento queda retenido hasta validar la segunda unidad de medida.')


def verify_evidence(rows, payload):
    """Una cabecera única y todos los renglones exactos, sin depender de deltas."""
    if not rows:
        return False
    headers = {(str(row.get('remote_company')), str(row.get('remote_branch')),
                str(row.get('remote_document_id'))) for row in rows}
    if len(headers) != 1 or any(not row.get('remote_document_id') for row in rows):
        raise ValueError('Hay más de una cabecera o una cabecera incompleta para el movimiento.')
    expected = defaultdict(Decimal)
    actual = defaultdict(Decimal)
    expected_um2 = defaultdict(Decimal)
    actual_um2 = defaultdict(Decimal)
    expected_type = payload[0]['Comprobante_Tipo']
    expected_cause = str(payload[0].get(CAUSA_KEY) or payload[0].get('Comprobante_CodigoCausaEmision') or '').strip().upper()
    for item in payload:
        key = (code_key(item['Comprobante_Art_CodGen']), item['Comprobante_ArtDeposito'],
               str(item.get('Comprobante_ArtPartida') or '').strip())
        expected[key] += decimal(item['Comprobante_CantidadUM1'])
        expected_um2[key] += decimal(item['Comprobante_CantidadUM2'])
    line_ids = set()
    for row in rows:
        if row.get('document_type') != expected_type or str(row.get('circuit') or '').upper() not in ('STOCK', 'S'):
            raise ValueError('La evidencia pertenece a otro tipo o circuito de comprobante.')
        line_id = str(row.get('remote_line_id'))
        if line_id in line_ids or row.get('remote_line_id') is None:
            raise ValueError('La evidencia contiene renglones duplicados o incompletos.')
        line_ids.add(line_id)
        if row.get('origin') != payload[0]['Comprobante_IdOrigen']:
            raise ValueError('El comprobante pertenece a otro identificador de origen.')
        # Si Bejerman registró una causa, tiene que ser la enviada.
        cause = str(row.get('cause') or '').strip().upper()
        if cause and expected_cause and cause != expected_cause:
            raise ValueError('El comprobante tiene otra causa de emisión.')
        # En el circuito STOCK los campos CantStockUM1/2 pueden ser cero.
        # Los movimientos físicos se expresan en CantUM1/2, con signo SAL/ENT.
        if row.get('quantity') is None or row.get('quantity_um2') is None:
            raise ValueError('El comprobante no informa ambas unidades de medida.')
        quantity = decimal(row['quantity'])
        key = (code_key(row.get('article_code')), str(row.get('deposit_code') or '').strip(),
               str(row.get('partida') or '').strip())
        actual[key] += quantity
        actual_um2[key] += decimal(row['quantity_um2'])
    if dict(expected) != dict(actual) or dict(expected_um2) != dict(actual_um2):
        raise ValueError('Los artículos, partidas o cantidades no coinciden con el movimiento solicitado.')
    return True


def save_operation(operation, state, response, error=None):
    execute('UPDATE repuestos_presupuesto_operaciones SET estado=%s,response_payload=%s::jsonb,'
            'last_error=%s,updated_at=NOW() WHERE id=%s', [state, json_value(response), error, operation['id']])


def _check_stock(items, readings, deposit, *, protect_production=False):
    stock = defaultdict(Decimal)
    for row in readings:
        key = (code_key(row['articleCode']), str(row.get('partida') or '').strip())
        stock[key] += decimal(row.get('availableQuantity')) if row.get('availableQuantity') is not None else decimal(row['realQuantity']) - decimal(row.get('committedQuantity'))
    demand = defaultdict(Decimal)
    for item in items:
        if not item.get('vinculado'):
            raise ValueError('El repuesto está pendiente de vincular con Bejerman.')
        if item.get('controla_partida') and not item.get('partida'):
            raise ValueError('Falta seleccionar una partida del repuesto.')
        key = (code_key(item['codigo']), str(item.get('partida') or '').strip())
        demand[key] += decimal(item['cantidad'])
    if protect_production and deposit == 'VAL':
        demand_by_id = defaultdict(Decimal)
        codes_by_id = {}
        for item in items:
            if not item.get('repuesto_id'):
                raise ValueError('El consumo no identifica el repuesto para comprobar reservas de producción.')
            rid = int(item['repuesto_id'])
            code = code_key(item['codigo'])
            if rid in codes_by_id and codes_by_id[rid] != code:
                raise ValueError('El consumo contiene códigos distintos para un mismo repuesto.')
            codes_by_id[rid] = code
            demand_by_id[rid] += decimal(item['cantidad'])
        reserved = production_reservations(demand_by_id.keys(), deposito=deposit)
        for rid, quantity in demand_by_id.items():
            code = codes_by_id[rid]
            total_key = (code, '')
            total = (stock[total_key] if total_key in stock else
                     sum((qty for (article, part), qty in stock.items() if article == code and part), Decimal(0)))
            # Sin saldo suficiente el motivo es la falta de stock, haya o no reservas:
            # culpar a producción mandaba a buscar una orden que no existe.
            if total < quantity:
                raise ValueError(f'Stock insuficiente de {code} en {deposit}. El movimiento permanece pendiente.')
            reserved_qty = reserved.get((rid, deposit), Decimal(0))
            if total - reserved_qty < quantity:
                raise ValueError(f'El stock de {code} en {deposit} está reservado para producción '
                                 f'({reserved_qty.normalize():f} de {total.normalize():f}); el consumo permanece pendiente.')
    for (code, partida), quantity in demand.items():
        available = stock[(code, partida)]
        if not partida and not available:
            available = sum((qty for (article, part), qty in stock.items() if article == code and part), Decimal(0))
        if available < quantity:
            raise ValueError(f'Stock insuficiente de {code} en {deposit}. El movimiento permanece pendiente.')


def process_operation(operation_id, *, client=None, reader=None):
    with stock_lock():
        return _process_operation_locked(operation_id, client=client, reader=reader)


def _process_operation_locked(operation_id, *, client=None, reader=None):
    """Un resultado incierto se consulta; nunca vuelve a enviarse automáticamente."""
    with stock_lock(), transaction.atomic():
        operation = query('SELECT * FROM repuestos_presupuesto_operaciones WHERE id=%s FOR UPDATE', [operation_id], one=True)
        if not operation or operation['estado'] in ('succeeded', 'cancelled'):
            return
        # No tocar ni reenviar movimientos con componentes retenidos: continúan
        # pendientes hasta que la conciliación de producción libere la barrera.
        items = (operation.get('request_payload') or {}).get('items') or []
        ids = sorted({int(item['repuesto_id']) for item in items if item.get('repuesto_id')})
        if ids and query("SELECT EXISTS(SELECT 1 FROM production_component_guards "
                         "WHERE order_id IS NOT NULL AND repuesto_id=ANY(%s)) AS existe", [ids], one=True)['existe']:
            return
        response = operation.get('response_payload') or {}
        response.setdefault('documents', {})
        save_operation(operation, 'running', response)
    if client is None:
        from .repuestos_bejerman_reader import validate_repuestos_environment
        validate_repuestos_environment()
        client = BejermanSDKClient(company_key='SEPID', actor_user_id=operation.get('created_by'), allow_system_credentials=True)
    # El bloqueo de sesión se conserva durante lectura, envío y publicación.
    with stock_lock():
        waiting = query("SELECT id,response_payload FROM repuestos_presupuesto_operaciones "
                        "WHERE id<>%s AND estado IN ('running','failed_review','blocked')", [operation_id])
        if any(any(doc.get('status') in ('sending', 'uncertain') for doc in
                   ((other.get('response_payload') or {}).get('documents') or {}).values()) for other in waiting):
            save_operation(operation, 'blocked', response, 'Primero debe resolverse el resultado de otro movimiento enviado.')
            return
        groups = defaultdict(list)
        if operation['tipo'] == 'reversion':
            original = query('SELECT * FROM repuestos_presupuesto_operaciones WHERE id=%s',
                             [operation['origen_operacion_id']], one=True)
            if not original:
                save_operation(operation, 'failed_review', response, 'No se encontró el consumo original.')
                return
            original_docs = (original.get('response_payload') or {}).get('documents') or {}
            if any(doc.get('status') in ('sending', 'uncertain') for doc in original_docs.values()):
                save_operation(operation, 'blocked', response, 'Se está verificando el consumo original antes de devolverlo.')
                return
            for deposit, document in original_docs.items():
                if document.get('status') == 'confirmed':
                    groups[deposit] = document['items']
            if not groups:
                with transaction.atomic():
                    execute("UPDATE repuestos_presupuesto_operaciones SET estado='cancelled',updated_at=NOW() WHERE id=%s", [original['id']])
                    save_operation(operation, 'cancelled', response)
                return
        else:
            # Sólo un consumo de presupuesto puede tener una devolución que lo anule.
            reversal = query("SELECT id FROM repuestos_presupuesto_operaciones WHERE origen_operacion_id=%s AND tipo='reversion'",
                             [operation_id], one=True) if operation['tipo'] == 'consumo' else None
            if reversal and not any(doc.get('status') in ('sending', 'uncertain') for doc in response['documents'].values()):
                save_operation(operation, 'cancelled', response)
                return
            for item in operation['request_payload'].get('items', []):
                document = response['documents'].get(item.get('deposito') or 'VAL') or {}
                if reversal and document.get('status') not in ('sending', 'uncertain', 'confirmed'):
                    continue
                if item.get('controla_stock') is not False:
                    groups[item.get('deposito') or 'VAL'].append(item)
        errors = []
        uncertain = False
        for deposit, items in groups.items():
            document = response['documents'].get(deposit) or {}
            if document.get('status') == 'confirmed':
                continue
            origin, proposed = movement_payload(operation, deposit, items, um2=second_unit_flags(items))
            payload = document.get('payload') or proposed
            sent = document.get('status') in ('sending', 'uncertain')
            try:
                existing = lookup_repuestos_stock_document(origin, reader=reader)
                confirmed = verify_evidence(existing, payload)
                if not confirmed and sent:
                    document.update(status='uncertain', origin=origin, payload=payload, items=items)
                    response['documents'][deposit] = document
                    uncertain = True
                    errors.append('El movimiento enviado todavía no tiene evidencia remota; se verificará sin reenviarlo.')
                    continue
                if not confirmed:
                    if not emission_enabled(operation):
                        errors.append(disabled_message(operation))
                        continue
                    check_conversion_factor(operation, items)
                    if operation['tipo'] in OUTBOUND_TYPES:
                        _check_stock(items, fetch_stock(client, deposit), deposit,
                                     protect_production=operation['tipo'] == 'consumo')
                    # Congelar antes de invocar: si el proceso cae, el próximo solo verifica.
                    document = {'status': 'sending', 'origin': origin, 'payload': payload, 'items': items}
                    with transaction.atomic():
                        query('SELECT id FROM repuestos_presupuesto_operaciones WHERE id=%s FOR UPDATE', [operation_id])
                        cancelled = operation['tipo'] == 'consumo' and query(
                            "SELECT id FROM repuestos_presupuesto_operaciones WHERE origen_operacion_id=%s AND tipo='reversion'", [operation_id], one=True)
                        if cancelled:
                            save_operation(operation, 'cancelled', response)
                            return
                        response['documents'][deposit] = document
                        save_operation(operation, 'running', response)
                    sent = True
                    client.ingresar_lista_comprobantes_stock_json(payload, numera_flex='N')
                    existing = lookup_repuestos_stock_document(origin, reader=reader)
                    confirmed = verify_evidence(existing, payload)
                if not confirmed:
                    raise ValueError('Bejerman no confirmó el movimiento; requiere verificación.')
                fresh = fetch_stock(client, deposit)
                with transaction.atomic():
                    publish_stock({deposit: fresh}, skip_keys=set(), only_ids={item['repuesto_id'] for item in items if item.get('repuesto_id')})
                    document.update(status='confirmed', origin=origin, payload=payload, items=items, evidence=existing)
                    response['documents'][deposit] = document
                    save_operation(operation, 'running', response)
            except Exception as exc:
                errors.append(str(exc))
                if sent:
                    document.update(status='uncertain', origin=origin, payload=payload, items=items)
                    response['documents'][deposit] = document
                    uncertain = True
        final_state = 'failed_review' if uncertain else 'blocked' if errors else 'succeeded'
        save_operation(operation, final_state, response, '\n'.join(errors) or None)


def process_pending_operations(limit=10):
    # Evita que un lote de operaciones retenidas impida procesar las demás.
    # El filtro no cambia su estado; cada una conserva su evidencia para revisión.
    operations = query("""SELECT o.id FROM repuestos_presupuesto_operaciones o
        WHERE o.estado NOT IN ('succeeded','cancelled')
          AND NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(o.request_payload->'items')='array'
                     THEN o.request_payload->'items' ELSE '[]'::jsonb END) item
              JOIN production_component_guards g ON g.repuesto_id::text=item->>'repuesto_id'
             WHERE g.order_id IS NOT NULL
          ) ORDER BY o.updated_at,o.id LIMIT %s""", [limit])
    for operation in operations:
        try:
            process_operation(operation['id'])
        except Exception as exc:
            execute('UPDATE repuestos_presupuesto_operaciones SET last_error=%s,updated_at=NOW() WHERE id=%s', [str(exc), operation['id']])
    return len(operations)
