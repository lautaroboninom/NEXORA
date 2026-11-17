"""Existencias confirmadas y disponibilidad operativa de repuestos SEPID.

Los repuestos nuevos tienen el saldo legal en Bejerman (VAL y SAR). Los usados
existen sólo en NEXORA, en el depósito TALLER.
"""
from collections import defaultdict
from contextlib import contextmanager
import datetime as dt
from decimal import Decimal, InvalidOperation
import json

from django.conf import settings
from django.db import connection
from django.utils import timezone

DEPOSITOS = ('VAL', 'SAR')
DEPOSITO_TALLER = 'TALLER'
TIPOS_ARTICULO = ('nuevo', 'usado')
TIPOS_AJUSTE = ('ajuste_entrada', 'ajuste_salida')
SYNC_LOCK = 726498301


def decimal(value):
    try:
        number = Decimal(str(value if value not in (None, '') else 0).replace(',', '.'))
        if not number.is_finite():
            raise ValueError('Cantidad inválida.')
        return number
    except (InvalidOperation, ValueError) as exc:
        raise ValueError('Cantidad inválida.') from exc


def query(sql, params=None, one=False):
    with connection.cursor() as cur:
        cur.execute(sql, params or [])
        columns = [column[0] for column in cur.description]
        values = [dict(zip(columns, row)) for row in cur.fetchall()]
    for row in values:
        for name in ('request_payload', 'response_payload', 'evidencia', 'last_report', 'detalle'):
            if isinstance(row.get(name), str):
                row[name] = json.loads(row[name])
    return (values[0] if values else None) if one else values


def execute(sql, params=None):
    with connection.cursor() as cur:
        cur.execute(sql, params or [])


def json_value(value):
    return json.dumps(value, ensure_ascii=False, default=str)


@contextmanager
def stock_lock(blocking=True):
    """Serializa emisor y lector; una lectura no pisa una operación incierta."""
    with connection.cursor() as cur:
        if blocking:
            cur.execute('SELECT pg_advisory_lock(%s)', [SYNC_LOCK])
            acquired = True
        else:
            cur.execute('SELECT pg_try_advisory_lock(%s)', [SYNC_LOCK])
            acquired = cur.fetchone()[0]
    try:
        yield acquired
    finally:
        if acquired:
            with connection.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(%s)', [SYNC_LOCK])


def pending_consumptions():
    pending = defaultdict(Decimal)
    operations = query("""
        SELECT request_payload, response_payload FROM repuestos_presupuesto_operaciones
        WHERE tipo='consumo' AND estado NOT IN ('succeeded','cancelled')
    """)
    for operation in operations:
        documents = (operation.get('response_payload') or {}).get('documents') or {}
        for item in (operation.get('request_payload') or {}).get('items', []):
            deposit = item.get('deposito') or 'VAL'
            if (documents.get(deposit) or {}).get('status') == 'confirmed':
                continue
            if item.get('repuesto_id') and decimal(item.get('cantidad')) > 0:
                pending[(int(item['repuesto_id']), deposit)] += decimal(item['cantidad'])
    return pending


def production_reservations(repuesto_ids=None, deposito="VAL", exclude_order_id=None):
    """Cantidades comprometidas por órdenes de producción aún activas."""
    if repuesto_ids is not None and not repuesto_ids:
        return {}
    filters = ["o.status IN ('reservada','confirmando','requiere_revision')",
               "COALESCE(c.controla_stock,TRUE)", "o.deposit_code=%s"]
    params = [str(deposito or "VAL").upper()]
    if repuesto_ids is not None:
        filters.append("c.repuesto_id=ANY(%s::int[])")
        params.append(sorted({int(value) for value in repuesto_ids}))
    if exclude_order_id is not None:
        filters.append("o.id<>%s")
        params.append(int(exclude_order_id))
    rows = query("""
        SELECT c.repuesto_id,o.deposit_code AS deposito,SUM(c.requerido) AS cantidad
          FROM production_order_components c
          JOIN production_orders o ON o.id=c.order_id
         WHERE """ + " AND ".join(filters) + " GROUP BY c.repuesto_id,o.deposit_code", params)
    return {(int(row["repuesto_id"]), row["deposito"]): decimal(row["cantidad"]) for row in rows}


def get_stock_summary(repuesto_ids=None, exclude_quote_id=None, deposito=None, exclude_production_order_id=None):
    """Una sola sentencia conserva la misma foto MVCC para toda la proyección."""
    if repuesto_ids is not None and not repuesto_ids:
        return {}
    params = []
    catalog_filter = ""
    if repuesto_ids is not None:
        catalog_filter = " WHERE id=ANY(%s)"
        params.append(sorted({int(value) for value in repuesto_ids}))
    quote_filter = ""
    if exclude_quote_id is not None:
        quote_filter = " AND q.id<>%s"
        params.append(exclude_quote_id)
    production_filter = ""
    if exclude_production_order_id is not None:
        production_filter = " AND o.id<>%s"
        params.append(int(exclude_production_order_id))
    rows = query("""
        WITH selected_catalog AS (
          SELECT id,bejerman_codigo,bejerman_controla_stock,bejerman_controla_partida,
                 COALESCE(tipo_articulo,'nuevo') AS tipo_articulo,bejerman_factor_conversion
            FROM catalogo_repuestos
        """ + catalog_filter + """
        ), latest AS (
          SELECT id,ingreso_id,estado,
                 ROW_NUMBER() OVER (PARTITION BY ingreso_id ORDER BY COALESCE(version_num,1) DESC,id DESC) AS rn
            FROM quotes
        ), reservas AS (
          SELECT qi.repuesto_id,
                 CASE WHEN cr.tipo_articulo='usado' THEN 'TALLER'
                      ELSE COALESCE(NULLIF(qi.stock_deposito,''),'VAL') END AS deposito,
                 SUM(qi.qty) AS cantidad
            FROM latest q
            JOIN ingresos i ON i.id=q.ingreso_id
            JOIN quote_items qi ON qi.quote_id=q.id
            JOIN selected_catalog cr ON cr.id=qi.repuesto_id
           WHERE q.rn=1 AND CAST(q.estado AS TEXT) IN ('pendiente','presupuestado','emitido')
             AND CAST(i.estado AS TEXT) NOT IN
                 ('entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
             AND qi.tipo='repuesto' AND qi.qty>0 AND COALESCE(cr.bejerman_controla_stock,TRUE)
        """ + quote_filter + """
           GROUP BY 1,2
        ), reservas_produccion AS (
          SELECT c.repuesto_id,o.deposit_code AS deposito,SUM(c.requerido) AS cantidad
            FROM production_order_components c
            JOIN production_orders o ON o.id=c.order_id
            JOIN selected_catalog cr ON cr.id=c.repuesto_id
           WHERE o.status IN ('reservada','confirmando','requiere_revision')
             AND COALESCE(c.controla_stock,TRUE)
        """ + production_filter + """
           GROUP BY c.repuesto_id,o.deposit_code
        ), pending_items AS (
          SELECT NULLIF(item->>'repuesto_id','')::integer AS repuesto_id,
                 COALESCE(NULLIF(item->>'deposito',''),'VAL') AS deposito,
                 COALESCE(NULLIF(item->>'cantidad','')::numeric,0) AS cantidad,
                 o.response_payload
            FROM repuestos_presupuesto_operaciones o
            CROSS JOIN LATERAL jsonb_array_elements(COALESCE(o.request_payload->'items','[]'::jsonb)) item
           WHERE o.tipo='consumo' AND o.estado NOT IN ('succeeded','cancelled')
        ), pendientes AS (
          SELECT p.repuesto_id,p.deposito,SUM(p.cantidad) AS cantidad
            FROM pending_items p JOIN selected_catalog cr ON cr.id=p.repuesto_id
           WHERE p.cantidad>0 AND COALESCE(
                 p.response_payload #>> ARRAY['documents',p.deposito,'status'],'')<>'confirmed'
           GROUP BY p.repuesto_id,p.deposito
        ), ajuste_items AS (
          -- Ajustes por conteo todavía no confirmados: suman (ENT) o restan (SAL).
          SELECT NULLIF(item->>'repuesto_id','')::integer AS repuesto_id,
                 COALESCE(NULLIF(item->>'deposito',''),'VAL') AS deposito,
                 COALESCE(item->>'partida','') AS partida,
                 COALESCE(NULLIF(item->>'cantidad','')::numeric,0)
                   * CASE WHEN o.tipo='ajuste_salida' THEN -1 ELSE 1 END AS cantidad,
                 o.response_payload
            FROM repuestos_presupuesto_operaciones o
            CROSS JOIN LATERAL jsonb_array_elements(COALESCE(o.request_payload->'items','[]'::jsonb)) item
           WHERE o.tipo IN ('ajuste_entrada','ajuste_salida') AND o.estado NOT IN ('succeeded','cancelled')
        ), ajustes_vigentes AS (
          SELECT a.* FROM ajuste_items a JOIN selected_catalog cr ON cr.id=a.repuesto_id
           WHERE COALESCE(a.response_payload #>> ARRAY['documents',a.deposito,'status'],'')<>'confirmed'
        ), ajustes AS (
          SELECT repuesto_id,deposito,SUM(cantidad) AS cantidad,
                 SUM(CASE WHEN cantidad<0 THEN -cantidad ELSE 0 END) AS salidas
            FROM ajustes_vigentes GROUP BY repuesto_id,deposito
        ), ajustes_partida AS (
          SELECT repuesto_id,deposito,partida,SUM(cantidad) AS cantidad FROM ajustes_vigentes
           WHERE partida<>'' GROUP BY repuesto_id,deposito,partida
        )
        SELECT cr.id AS repuesto_id,cr.bejerman_codigo,cr.bejerman_controla_stock,cr.bejerman_controla_partida,
               cr.tipo_articulo,cr.bejerman_factor_conversion,
               d.deposito,s.partida,s.stock_real,s.stock_comprometido,s.stock_disponible,s.sincronizado_at,
               pb.fecha_vto_ingreso,COALESCE(ap.cantidad,0) AS ajuste_partida,
               l.cantidad AS stock_local,l.updated_at AS stock_local_at,
               COALESCE(r.cantidad,0) AS reservado_presupuestos,
               COALESCE(rp.cantidad,0) AS reservado_produccion,
               COALESCE(p.cantidad,0) AS consumo_pendiente,
               COALESCE(a.cantidad,0) AS ajuste_pendiente,
               COALESCE(a.salidas,0) AS ajuste_salida_pendiente
          FROM selected_catalog cr
          JOIN (VALUES ('VAL',1),('SAR',2),('TALLER',3)) d(deposito,orden)
            ON (d.deposito='TALLER')=(cr.tipo_articulo='usado')
          LEFT JOIN repuestos_stock_bejerman s
            ON s.repuesto_id=cr.id AND s.company_key='SEPID' AND s.deposito=d.deposito
          LEFT JOIN repuestos_partidas_bejerman pb
            ON pb.repuesto_id=cr.id AND pb.deposito=d.deposito AND pb.partida=s.partida AND s.partida<>''
          LEFT JOIN repuestos_stock_local l ON l.repuesto_id=cr.id AND l.deposito=d.deposito
          LEFT JOIN reservas r ON r.repuesto_id=cr.id AND r.deposito=d.deposito
          LEFT JOIN reservas_produccion rp ON rp.repuesto_id=cr.id AND rp.deposito=d.deposito
          LEFT JOIN pendientes p ON p.repuesto_id=cr.id AND p.deposito=d.deposito
          LEFT JOIN ajustes a ON a.repuesto_id=cr.id AND a.deposito=d.deposito
          LEFT JOIN ajustes_partida ap ON ap.repuesto_id=cr.id AND ap.deposito=d.deposito AND ap.partida=s.partida
         ORDER BY cr.id,d.orden,s.partida
    """, params)
    grouped = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row['repuesto_id']][row['deposito']].append(row)
    result = {}
    for rid, article_deposits in grouped.items():
        article = next(iter(article_deposits.values()))[0]
        if (article.get('tipo_articulo') or 'nuevo') == 'usado':
            result[rid] = _summary_usado(article_deposits, deposito)
        else:
            result[rid] = _summary_nuevo(article, article_deposits, deposito)
    return result


def _lot_order(lot):
    # Primero el lote más viejo; los que Bejerman no fecha quedan al final.
    fecha = lot.get('fecha_vto_ingreso')
    return (fecha is None, fecha or dt.date.max, str(lot.get('partida') or ''))


def _partidas(deposit_rows):
    lots = [{'partida': row['partida'], 'stock_bejerman': row['stock_real'],
             'disponible': row['stock_disponible'],
             'fecha_vto_ingreso': row.get('fecha_vto_ingreso'),
             'ajuste_pendiente': decimal(row.get('ajuste_partida'))}
            for row in deposit_rows if row.get('partida')]
    lots.sort(key=_lot_order)
    first = next((lot for lot in lots if lot['disponible'] is not None and decimal(lot['disponible']) > 0), None)
    for lot in lots:
        lot['usar_primero'] = lot is first
    return lots


def _summary_nuevo(article, article_deposits, deposito):
    deposits = []
    for code in DEPOSITOS:
        deposit_rows = article_deposits[code]
        total = next((row for row in deposit_rows if row['partida'] == ''), None)
        budget_reserved = decimal(deposit_rows[0].get('reservado_presupuestos', deposit_rows[0].get('reservado_nexora')))
        production_reserved = decimal(deposit_rows[0].get('reservado_produccion'))
        reserved = budget_reserved + production_reserved
        consumption = decimal(deposit_rows[0]['consumo_pendiente'])
        adjustment = decimal(deposit_rows[0].get('ajuste_pendiente'))
        adjustment_out = decimal(deposit_rows[0].get('ajuste_salida_pendiente'))
        available = (decimal(total['stock_disponible']) - reserved - consumption + adjustment) if total else None
        deposits.append({
            'deposito': code,
            'stock_bejerman': total['stock_real'] if total else None,
            'comprometido_bejerman': total['stock_comprometido'] if total else None,
            'reservado_nexora': reserved, 'reservado_presupuestos': budget_reserved,
            'reservado_produccion': production_reserved, 'consumo_pendiente': consumption,
            'ajuste_pendiente': adjustment, 'ajuste_salida_pendiente': adjustment_out,
            'disponible': available,
            'sincronizado_at': total['sincronizado_at'] if total else None,
            'partidas': _partidas(deposit_rows),
        })
    selected = [row for row in deposits if not deposito or row['deposito'] == deposito]
    complete = bool(selected) and all(row['stock_bejerman'] is not None for row in selected)
    dates = [row['sincronizado_at'] for row in selected if row['sincronizado_at']]
    last = min(dates) if dates else None
    reserved = sum((row['reservado_nexora'] for row in selected), Decimal(0))
    budget_reserved = sum((row['reservado_presupuestos'] for row in selected), Decimal(0))
    production_reserved = sum((row['reservado_produccion'] for row in selected), Decimal(0))
    consumption = sum((row['consumo_pendiente'] for row in selected), Decimal(0))
    adjustment = sum((row['ajuste_pendiente'] for row in selected), Decimal(0))
    adjustment_out = sum((row['ajuste_salida_pendiente'] for row in selected), Decimal(0))
    linked = bool(article['bejerman_codigo'])
    controlled = article['bejerman_controla_stock']
    state = 'sincronizado'
    if not linked:
        state = 'pendiente_vinculo'
    elif controlled is False:
        state = 'sin_control_stock'
    elif not complete or last is None:
        state = 'sin_datos'
    elif (timezone.now() - last).total_seconds() > max(
        180, getattr(settings, 'BEJERMAN_REPUESTOS_STOCK_SECONDS', 60) * 3
    ):
        state = 'desactualizado'
    elif consumption or adjustment:
        state = 'pendiente'
    lots = [{**lot, 'deposito': row['deposito']} for row in selected for lot in row['partidas']
            if lot['disponible'] is not None and decimal(lot['disponible']) > 0]
    lots.sort(key=_lot_order)
    oldest = lots[0] if lots else None
    summary = {
        'tipo_articulo': 'nuevo',
        'stock_bejerman': sum((row['stock_bejerman'] for row in selected), Decimal(0)) if complete else None,
        'stock_local': None,
        'reservado_nexora': reserved, 'reservado_presupuestos': budget_reserved,
        'reservado_produccion': production_reserved, 'consumo_pendiente': consumption,
        'ajuste_pendiente': adjustment, 'ajuste_salida_pendiente': adjustment_out,
        'disponible': sum((row['disponible'] for row in selected), Decimal(0)) if complete else None,
        'stock_depositos': deposits, 'estado_sync': state, 'sincronizado_at': last,
        'bejerman_vinculado': linked, 'controla_stock': controlled,
        'controla_partida': article['bejerman_controla_partida'],
        'factor_conversion': article.get('bejerman_factor_conversion'),
        'lote_mas_antiguo': {key: oldest[key] for key in ('deposito', 'partida', 'fecha_vto_ingreso')} if oldest else None,
    }
    if controlled is False:
        summary.update(stock_bejerman=None, disponible=None)
    return summary


def _summary_usado(article_deposits, deposito):
    row = (article_deposits.get(DEPOSITO_TALLER) or [{}])[0]
    local = decimal(row.get('stock_local'))
    reserved = decimal(row.get('reservado_presupuestos', row.get('reservado_nexora')))
    taller = {
        'deposito': DEPOSITO_TALLER, 'stock_bejerman': None, 'stock_local': local,
        'comprometido_bejerman': None, 'reservado_nexora': reserved,
        'consumo_pendiente': Decimal(0), 'ajuste_pendiente': Decimal(0),
        'disponible': local - reserved, 'sincronizado_at': row.get('stock_local_at'), 'partidas': [],
    }
    selected = not deposito or deposito == DEPOSITO_TALLER
    return {
        'tipo_articulo': 'usado', 'stock_bejerman': None,
        'stock_local': local if selected else None,
        'reservado_nexora': reserved if selected else Decimal(0),
        'consumo_pendiente': Decimal(0), 'ajuste_pendiente': Decimal(0),
        'disponible': (local - reserved) if selected else None,
        'stock_depositos': [taller], 'estado_sync': 'local', 'sincronizado_at': row.get('stock_local_at'),
        'bejerman_vinculado': False, 'controla_stock': None, 'controla_partida': False,
        'factor_conversion': None, 'lote_mas_antiguo': None,
    }
