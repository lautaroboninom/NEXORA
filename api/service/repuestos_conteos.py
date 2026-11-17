"""Conteo físico de repuestos: el conteo ajusta el stock, no queda como observación.

Nuevos: la diferencia contra lo esperado se encola como ENT o SAL con la causa de
conteo (DS) y la registra el emisor de movimientos, con identidad estable y
verificación posterior. Lo esperado es el último saldo de Bejerman sincronizado,
menos los consumos de NEXORA que todavía no salieron, más los ajustes y
devoluciones pendientes: así un consumo aprobado y no emitido no se descuenta dos
veces. Saldo y pendientes se leen en una sola sentencia (la misma foto MVCC en la
que el emisor publica el stock y confirma el documento), sin consultar Bejerman en
vivo: desde producción una lectura de depósito tarda entre 15 y 60 segundos.
Usados: el stock vive sólo en el depósito TALLER de NEXORA y el conteo lo fija
directamente, con su movimiento local.
"""
from collections import defaultdict
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .repuestos_stock import DEPOSITO_TALLER, DEPOSITOS, TIPOS_AJUSTE, decimal, execute, json_value, query

MAX_PARTIDA = 100
SIGNOS = {'consumo': -1, 'ajuste_salida': -1, 'ajuste_entrada': 1, 'reversion': 1}


def esperado_fisico(stock_real, consumo_pendiente=0, ajuste_pendiente=0):
    """Lo que debería haber en el estante: Bejerman más lo que NEXORA ya movió."""
    return decimal(stock_real) - decimal(consumo_pendiente) + decimal(ajuste_pendiente)


def antiguedad_maxima_lectura():
    """Un conteo se compara con una lectura reciente del saldo de Bejerman."""
    return max(600, int(getattr(settings, 'BEJERMAN_REPUESTOS_STOCK_SECONDS', 60) or 60) * 5)


def _cantidad(value, *, decimales=4):
    if value in (None, ''):
        raise ValidationError('Ingrese la cantidad contada.')
    try:
        quantity = decimal(value)
    except ValueError:
        raise ValidationError('Cantidad inválida.')
    if quantity < 0:
        raise ValidationError('La cantidad contada debe ser mayor o igual a cero.')
    if quantity != quantity.quantize(Decimal(1).scaleb(-decimales)):
        raise ValidationError(f'La cantidad admite hasta {decimales} decimales.')
    return quantity


def _articulo(repuesto_id, *, lock=False):
    article = query("""SELECT id,codigo,nombre,activo,bejerman_codigo,bejerman_controla_stock,
               bejerman_controla_partida,bejerman_factor_conversion,COALESCE(tipo_articulo,'nuevo') AS tipo_articulo
          FROM catalogo_repuestos WHERE id=%s""" + (' FOR UPDATE' if lock else ''), [repuesto_id], one=True)
    if not article or article.get('activo') is False:
        raise ValidationError('Repuesto no encontrado.')
    return article


def _insert_conteo(article_id, deposito, partida, cantidad, *, stock_bejerman=None, esperado=None,
                   diferencia=None, consumo=Decimal(0), ajuste=Decimal(0), resultado, grupo, nota, user_id):
    row = query("""INSERT INTO repuestos_conteos
        (repuesto_id,deposito,partida,cantidad,stock_bejerman,esperado,diferencia,consumo_pendiente,
         ajuste_pendiente,resultado,grupo,nota,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                [article_id, deposito, partida, cantidad, stock_bejerman, esperado, diferencia, consumo, ajuste,
                 resultado, grupo, nota, user_id], one=True)
    return row['id']


def _marcar_conteo(article_id):
    execute('UPDATE catalogo_repuestos SET fecha_ultimo_conteo=CURRENT_DATE,updated_at=NOW() WHERE id=%s', [article_id])


def registrar_conteo(repuesto_id, data, user):
    nota = str(data.get('nota') or '').strip() or None
    user_id = getattr(user, 'id', None)
    with transaction.atomic():
        # La ficha bloqueada serializa dos conteos simultáneos del mismo repuesto:
        # el segundo ve el ajuste pendiente del primero y no lo duplica.
        article = _articulo(repuesto_id, lock=True)
        if article['tipo_articulo'] == 'usado':
            return _conteo_taller(article, data, user_id, nota)
        return _conteo_bejerman(article, data, user_id, nota)


def _conteo_taller(article, data, user_id, nota):
    deposito = str(data.get('deposito') or DEPOSITO_TALLER).strip().upper()
    if deposito != DEPOSITO_TALLER:
        raise ValidationError('Los repuestos usados se cuentan en el depósito Taller.')
    if data.get('partidas'):
        raise ValidationError('Los repuestos usados no llevan partida.')
    cantidad = _cantidad(data.get('cantidad'), decimales=2)
    grupo = str(uuid.uuid4())
    execute("INSERT INTO repuestos_stock_local(repuesto_id,deposito,cantidad) VALUES (%s,'TALLER',0) "
            'ON CONFLICT DO NOTHING', [article['id']])
    actual = query("SELECT cantidad FROM repuestos_stock_local WHERE repuesto_id=%s AND deposito='TALLER' FOR UPDATE",
                   [article['id']], one=True)
    previo = decimal(actual['cantidad'])
    diferencia = cantidad - previo
    resultado = 'ajuste_local' if diferencia else 'sin_diferencia'
    conteo_id = _insert_conteo(article['id'], DEPOSITO_TALLER, '', cantidad, esperado=previo, diferencia=diferencia,
                               resultado=resultado, grupo=grupo, nota=nota, user_id=user_id)
    if diferencia:
        execute("UPDATE repuestos_stock_local SET cantidad=%s,updated_at=NOW() WHERE repuesto_id=%s AND deposito='TALLER'",
                [cantidad, article['id']])
        execute('UPDATE catalogo_repuestos SET stock_on_hand=%s WHERE id=%s', [cantidad, article['id']])
        execute("""INSERT INTO repuestos_movimientos
            (repuesto_id,tipo,qty,stock_prev,stock_new,ref_tipo,ref_id,nota,created_by,deposito)
            VALUES (%s,'ajuste_conteo',%s,%s,%s,'conteo',%s,%s,%s,'TALLER')""",
                [article['id'], diferencia, previo, cantidad, conteo_id, nota, user_id])
    _marcar_conteo(article['id'])
    return {
        'ok': True, 'resultado': resultado, 'deposito': DEPOSITO_TALLER, 'grupo': grupo,
        'stock_bejerman': None, 'stock_anterior': previo, 'stock_nuevo': cantidad,
        'diferencia': diferencia, 'ajustes': [],
        'lineas': [{'partida': '', 'contado': cantidad, 'esperado': previo, 'diferencia': diferencia}],
    }


def _lineas(data, controla_partida, legal_partidas=()):
    partidas = data.get('partidas')
    if not controla_partida:
        if partidas:
            raise ValidationError('Este artículo no controla partida: cargá sólo la cantidad total.')
        return [('', _cantidad(data.get('cantidad')))]
    if not isinstance(partidas, list) or not partidas:
        raise ValidationError('Este artículo controla partida: cargá la cantidad contada de cada partida.')
    # SQL Server compara partidas sin distinguir mayúsculas: una partida existente
    # escrita con otra grafía se ajusta con la grafía de Bejerman, no se duplica.
    known = {str(code).upper(): code for code in legal_partidas}
    lineas, vistas = [], set()
    for row in partidas:
        if not isinstance(row, dict):
            raise ValidationError('Cada partida debe indicar su código y la cantidad contada.')
        partida = str(row.get('partida') or '').strip()
        if not partida:
            raise ValidationError('Hay una partida sin código.')
        if len(partida) > MAX_PARTIDA:
            raise ValidationError('La partida no puede superar los 100 caracteres.')
        partida = known.get(partida.upper(), partida)
        if partida.upper() in vistas:
            raise ValidationError(f'La partida {partida} está repetida.')
        vistas.add(partida.upper())
        lineas.append((partida, _cantidad(row.get('cantidad'))))
    return lineas


def contexto_deposito(article_id, deposito):
    """Saldo sincronizado y movimientos de NEXORA que Bejerman todavía no refleja.

    Una sola sentencia: el emisor publica el saldo nuevo y confirma su documento
    en la misma transacción, así que acá se ven las dos cosas o ninguna.
    """
    rows = query("""
        WITH legal AS (
          SELECT partida,stock_real,sincronizado_at FROM repuestos_stock_bejerman
           WHERE repuesto_id=%s AND company_key='SEPID' AND deposito=%s
        ), items AS (
          SELECT o.tipo,COALESCE(item->>'partida','') AS partida,
                 COALESCE(NULLIF(item->>'cantidad','')::numeric,0) AS cantidad,
                 COALESCE(o.response_payload #>> ARRAY['documents',%s,'status'],'') AS documento,
                 COALESCE(orig.response_payload #>> ARRAY['documents',%s,'status'],'') AS original
            FROM repuestos_presupuesto_operaciones o
            LEFT JOIN repuestos_presupuesto_operaciones orig ON orig.id=o.origen_operacion_id
           CROSS JOIN LATERAL jsonb_array_elements(COALESCE(o.request_payload->'items','[]'::jsonb)) item
           WHERE o.estado NOT IN ('succeeded','cancelled')
             AND item->>'repuesto_id'=%s AND COALESCE(NULLIF(item->>'deposito',''),'VAL')=%s
        )
        SELECT 'legal' AS fuente,partida,stock_real AS cantidad,NULL::text AS tipo,NULL::text AS documento,
               NULL::text AS original,sincronizado_at FROM legal
        UNION ALL
        SELECT 'pendiente',partida,cantidad,tipo,documento,original,NULL::timestamptz FROM items
    """, [article_id, deposito, deposito, deposito, str(article_id), deposito])
    legal, leido, incierto = {}, None, False
    consumo, ajuste = defaultdict(Decimal), defaultdict(Decimal)
    for row in rows:
        partida = str(row.get('partida') or '').strip()
        if row['fuente'] == 'legal':
            legal[partida] = decimal(row['cantidad'])
            if not partida:
                leido = row.get('sincronizado_at')
            continue
        if row['documento'] in ('sending', 'uncertain'):
            incierto = True
            continue
        quantity = decimal(row['cantidad'])
        if row['documento'] == 'confirmed' or quantity <= 0 or row['tipo'] not in SIGNOS:
            continue
        # Una devolución sólo vuelve a sumar si su consumo llegó a salir de Bejerman.
        if row['tipo'] == 'reversion' and row['original'] != 'confirmed':
            continue
        if row['tipo'] == 'consumo':
            consumo[partida] += quantity
        else:
            ajuste[partida] += quantity * SIGNOS[row['tipo']]
    return {'legal': legal, 'leido': leido, 'incierto': incierto, 'consumo': consumo, 'ajuste': ajuste}


def _validar_lectura(contexto, deposito):
    if contexto['incierto']:
        raise ValidationError('Hay un movimiento de este repuesto sin confirmar en Bejerman. '
                              'Esperá a que se verifique y volvé a contar.')
    leido = contexto['leido']
    if leido is None:
        raise ValidationError(f'Todavía no hay una lectura del stock de Bejerman en {deposito}. '
                              'Sincronizá y volvé a contar en unos minutos.')
    antiguedad = (timezone.now() - leido).total_seconds()
    if antiguedad > antiguedad_maxima_lectura():
        raise ValidationError(f'La última lectura del stock de Bejerman es de hace {int(antiguedad // 60)} minutos. '
                              'Esperá a la próxima sincronización y volvé a contar.')


def _validar_articulo_bejerman(article):
    if not article.get('bejerman_codigo'):
        raise ValidationError('Vinculá el repuesto con su artículo de Bejerman antes de contarlo.')
    if article.get('bejerman_controla_stock') is False:
        return
    factor = article.get('bejerman_factor_conversion')
    if factor is None:
        raise ValidationError('Todavía no se leyó el factor de conversión del artículo en Bejerman. '
                              'Sincronizá y volvé a contar en unos minutos.')
    if decimal(factor) != 1:
        raise ValidationError(f'El artículo tiene factor de conversión {decimal(factor).normalize():f} entre sus '
                              'unidades de medida: por ahora el ajuste se hace directamente en Bejerman.')


def _linea_ajustada(article, deposito, partida, contado, contexto):
    if partida:
        real = contexto['legal'].get(partida, Decimal(0))
        consumo = contexto['consumo'].get(partida, Decimal(0))
        ajuste = contexto['ajuste'].get(partida, Decimal(0))
    else:
        real = contexto['legal'].get('', Decimal(0))
        consumo = sum(contexto['consumo'].values(), Decimal(0))
        ajuste = sum(contexto['ajuste'].values(), Decimal(0))
    esperado = esperado_fisico(real, consumo, ajuste)
    return {'partida': partida, 'contado': contado, 'stock_bejerman': real, 'consumo_pendiente': consumo,
            'ajuste_pendiente': ajuste, 'esperado': esperado, 'diferencia': contado - esperado}


def _item_ajuste(article, deposito, linea, conteo_id):
    return {'repuesto_id': article['id'], 'codigo': article['bejerman_codigo'],
            'cantidad': str(abs(linea['diferencia'])), 'deposito': deposito, 'partida': linea['partida'] or None,
            'vinculado': True, 'controla_stock': True,
            'controla_partida': bool(article.get('bejerman_controla_partida')),
            'contado': str(linea['contado']), 'esperado': str(linea['esperado']), 'conteo_id': conteo_id}


def _conteo_bejerman(article, data, user_id, nota):
    _validar_articulo_bejerman(article)
    deposito = str(data.get('deposito') or 'VAL').strip().upper()
    if deposito not in DEPOSITOS:
        raise ValidationError('Seleccione VAL o SAR.')
    controla_partida = bool(article.get('bejerman_controla_partida'))
    grupo = str(uuid.uuid4())
    if article.get('bejerman_controla_stock') is False:
        lineas = _lineas(data, controla_partida)
        for partida, cantidad in lineas:
            _insert_conteo(article['id'], deposito, partida, cantidad, resultado='sin_control_stock',
                           grupo=grupo, nota=nota, user_id=user_id)
        _marcar_conteo(article['id'])
        return {'ok': True, 'resultado': 'sin_control_stock', 'deposito': deposito, 'grupo': grupo,
                'stock_bejerman': None, 'diferencia': None, 'ajustes': [],
                'lineas': [{'partida': partida, 'contado': cantidad} for partida, cantidad in lineas],
                'mensaje': 'El artículo no controla stock en Bejerman: el conteo queda registrado sin movimiento.'}
    contexto = contexto_deposito(article['id'], deposito)
    _validar_lectura(contexto, deposito)
    lineas = _lineas(data, controla_partida, [code for code in contexto['legal'] if code])
    if controla_partida and contexto['consumo'].get(''):
        raise ValidationError('Hay consumos pendientes de este repuesto sin partida asignada en '
                              f'{deposito}. Asignales la partida antes de contar.')
    detalle, entradas, salidas = [], [], []
    for partida, contado in lineas:
        linea = _linea_ajustada(article, deposito, partida, contado, contexto)
        conteo_id = _insert_conteo(article['id'], deposito, partida, contado, stock_bejerman=linea['stock_bejerman'],
                                   esperado=linea['esperado'], diferencia=linea['diferencia'],
                                   consumo=linea['consumo_pendiente'], ajuste=linea['ajuste_pendiente'],
                                   resultado='ajuste' if linea['diferencia'] else 'sin_diferencia',
                                   grupo=grupo, nota=nota, user_id=user_id)
        detalle.append(linea)
        if linea['diferencia']:
            (entradas if linea['diferencia'] > 0 else salidas).append(_item_ajuste(article, deposito, linea, conteo_id))
    ajustes = encolar_ajustes(grupo, entradas, salidas, user_id)
    _marcar_conteo(article['id'])
    return {
        'ok': True, 'resultado': 'ajuste' if ajustes else 'sin_diferencia', 'deposito': deposito, 'grupo': grupo,
        'stock_bejerman': contexto['legal'].get('', Decimal(0)), 'leido_at': contexto['leido'],
        'diferencia': sum((row['diferencia'] for row in detalle), Decimal(0)),
        'lineas': detalle, 'ajustes': ajustes,
        'emision_habilitada': bool(getattr(settings, 'BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED', False)),
    }


def encolar_ajustes(grupo, entradas, salidas, user_id):
    """Una ENT y/o una SAL por conteo; el emisor las registra en Bejerman."""
    causa = str(getattr(settings, 'BEJERMAN_REPUESTOS_CAUSA_CONTEO', 'DS') or 'DS').strip()
    ajustes = []
    for tipo, items in (('ajuste_entrada', entradas), ('ajuste_salida', salidas)):
        if not items:
            continue
        payload = {'items': items, 'conteo_grupo': grupo, 'causa': causa, 'warnings': []}
        row = query("""INSERT INTO repuestos_presupuesto_operaciones
            (tipo,estado,company_key,request_payload,created_by,conteo_grupo)
            VALUES (%s,'pending','SEPID',%s::jsonb,%s,%s) RETURNING id""",
                    [tipo, json_value(payload), user_id, grupo], one=True)
        ajustes.append({'id': row['id'], 'tipo': tipo, 'renglones': len(items),
                        'cantidad': sum((decimal(item['cantidad']) for item in items), Decimal(0))})
    if ajustes:
        execute("UPDATE repuestos_sync_estado SET requested=TRUE,updated_at=NOW() WHERE company_key='SEPID'")
    return ajustes


def descartar_ajuste(operacion_id, user):
    """Un ajuste bloqueado (sin saldo, sin factor) se descarta y se vuelve a contar.

    Basta el bloqueo de la fila: el emisor marca la operación como «running»
    antes de enviar nada, y un ajuste en curso no se puede descartar.
    """
    with transaction.atomic():
        operation = query('SELECT * FROM repuestos_presupuesto_operaciones WHERE id=%s FOR UPDATE', [operacion_id], one=True)
        if not operation or operation['tipo'] not in TIPOS_AJUSTE:
            raise ValidationError('Sólo se pueden descartar ajustes por conteo.')
        if operation['estado'] not in ('pending', 'blocked'):
            raise ValidationError('El ajuste ya se procesó o se está verificando en Bejerman.')
        documents = (operation.get('response_payload') or {}).get('documents') or {}
        if any(doc.get('status') in ('sending', 'uncertain', 'confirmed') for doc in documents.values()):
            raise ValidationError('El ajuste ya tiene un comprobante enviado; verificá su resultado antes de descartarlo.')
        execute("UPDATE repuestos_presupuesto_operaciones SET estado='cancelled',last_error=%s,updated_at=NOW() WHERE id=%s",
                ['Ajuste descartado desde NEXORA.', operacion_id])
        execute("INSERT INTO repuestos_conciliaciones(tipo,detalle,created_by) VALUES ('descarte_ajuste',%s::jsonb,%s)",
                [json_value({'operacion_id': operacion_id, 'conteo_grupo': operation.get('conteo_grupo'),
                             'items': (operation.get('request_payload') or {}).get('items', [])}),
                 getattr(user, 'id', None)])
    return {'ok': True}


def ajustar_conteos_historicos(*, desde, hasta, deposito='VAL', aplicar=False, user_id=None):
    """Los conteos cargados como observación generan su ajuste, si nada cambió desde entonces.

    Se usa el último conteo de cada artículo; los anteriores quedan como
    reemplazados. Sólo se ajusta si lo esperado hoy coincide con el saldo de
    Bejerman del momento del conteo; si no, el artículo queda para recontar.
    Todos los ajustes comparten un grupo: una ENT y/o una SAL en total.
    """
    deposito = str(deposito or '').strip().upper()
    if deposito not in DEPOSITOS:
        raise ValueError('Seleccione VAL o SAR.')
    reporte = {'deposito': deposito, 'ajustar': [], 'sin_control_stock': [], 'recontar': [],
               'reemplazados': [], 'aplicado': False, 'ajustes': []}
    with transaction.atomic():
        conteos = query("""
            SELECT c.*,cr.bejerman_codigo,cr.nombre,cr.bejerman_controla_stock,cr.bejerman_controla_partida,
                   cr.bejerman_factor_conversion,COALESCE(cr.tipo_articulo,'nuevo') AS tipo_articulo
              FROM repuestos_conteos c JOIN catalogo_repuestos cr ON cr.id=c.repuesto_id
             WHERE c.resultado='observacion' AND c.deposito=%s
               AND c.created_at>=%s::date AND c.created_at<(%s::date + 1)
             ORDER BY c.repuesto_id,c.created_at DESC,c.id DESC
             FOR UPDATE OF c
        """, [deposito, desde, hasta])
        ultimos = {}
        for conteo in conteos:
            if conteo['repuesto_id'] in ultimos:
                reporte['reemplazados'].append(conteo['id'])
            else:
                ultimos[conteo['repuesto_id']] = conteo
        entradas, salidas, cierres = [], [], []
        for conteo in ultimos.values():
            resumen = {'conteo_id': conteo['id'], 'repuesto_id': conteo['repuesto_id'],
                       'codigo': conteo['bejerman_codigo'], 'nombre': conteo['nombre'],
                       'contado': conteo['cantidad'], 'stock_bejerman_conteo': conteo['stock_bejerman']}
            if conteo['bejerman_controla_stock'] is False:
                reporte['sin_control_stock'].append(resumen)
                continue
            if (conteo['tipo_articulo'] != 'nuevo' or not conteo['bejerman_codigo']
                    or conteo['bejerman_controla_partida'] or conteo['bejerman_factor_conversion'] is None
                    or decimal(conteo['bejerman_factor_conversion']) != 1):
                reporte['recontar'].append({**resumen, 'motivo': 'Requiere un conteo nuevo (partida, vínculo o factor de conversión).'})
                continue
            contexto = contexto_deposito(conteo['repuesto_id'], deposito)
            try:
                _validar_lectura(contexto, deposito)
            except ValidationError as exc:
                reporte['recontar'].append({**resumen, 'motivo': str(exc.detail[0] if isinstance(exc.detail, list) else exc.detail)})
                continue
            article = {'id': conteo['repuesto_id'], 'bejerman_codigo': conteo['bejerman_codigo'],
                       'bejerman_controla_partida': False}
            linea = _linea_ajustada(article, deposito, '', decimal(conteo['cantidad']), contexto)
            anterior = conteo['stock_bejerman']
            if anterior is None or linea['esperado'] != decimal(anterior):
                motivo = ('El saldo de Bejerman cambió desde el conteo.'
                          if anterior is None or linea['stock_bejerman'] != decimal(anterior)
                          else 'Tiene consumos o ajustes pendientes que el conteo anterior no consideraba.')
                reporte['recontar'].append({**resumen, 'esperado_hoy': linea['esperado'],
                                            'motivo': motivo + ' Hay que volver a contarlo.'})
                continue
            reporte['ajustar'].append({**resumen, 'esperado_hoy': linea['esperado'], 'diferencia': linea['diferencia']})
            cierres.append((conteo['id'], linea))
            if linea['diferencia']:
                (entradas if linea['diferencia'] > 0 else salidas).append(
                    _item_ajuste(article, deposito, linea, conteo['id']))
        if not aplicar:
            return reporte
        grupo = str(uuid.uuid4())
        for conteo_id, linea in cierres:
            execute("""UPDATE repuestos_conteos SET grupo=%s,esperado=%s,diferencia=%s,consumo_pendiente=%s,
                       ajuste_pendiente=%s,resultado=%s WHERE id=%s""",
                    [grupo, linea['esperado'], linea['diferencia'], linea['consumo_pendiente'], linea['ajuste_pendiente'],
                     'ajuste' if linea['diferencia'] else 'sin_diferencia', conteo_id])
        sin_control = [row['conteo_id'] for row in reporte['sin_control_stock']]
        if sin_control:
            execute("UPDATE repuestos_conteos SET resultado='sin_control_stock' WHERE id=ANY(%s)", [sin_control])
        if reporte['reemplazados']:
            execute("UPDATE repuestos_conteos SET resultado='reemplazado' WHERE id=ANY(%s)", [reporte['reemplazados']])
        reporte['ajustes'] = encolar_ajustes(grupo, entradas, salidas, user_id)
        reporte['grupo'] = grupo
        reporte['aplicado'] = True
    return reporte
