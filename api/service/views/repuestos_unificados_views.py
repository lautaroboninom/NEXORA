"""Consulta del inventario, vínculo ERP y observaciones de conteo."""
import copy

from django.conf import settings
from django.db import transaction
from rest_framework import permissions
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .helpers import require_roles
from ..permissions import MappedPermissionGuard
from ..repuestos_bejerman_reader import bejerman_environment
from ..repuestos_bejerman_sync import code_key, factor_conversion, fetch_catalog, truth
from ..repuestos_conteos import descartar_ajuste, registrar_conteo
from ..repuestos_stock import (
    DEPOSITO_TALLER, DEPOSITOS, TIPOS_ARTICULO, decimal, execute, get_stock_summary, json_value, query, stock_lock,
)


def _require_manage(request):
    from .repuestos_views import _can_manage_repuestos
    require_roles(request, ['jefe', 'jefe_veedor', 'tecnico'])
    if not _can_manage_repuestos(request.user):
        raise PermissionDenied('No autorizado')


def inventory_rows(request):
    from .repuestos_views import _can_view_costs, _serialize_repuesto_cost
    from ..repuestos import get_repuestos_config

    where, params = ['cr.activo'], []
    text = str(request.GET.get('q') or '').strip()
    if text:
        where.append('(cr.codigo ILIKE %s OR cr.nombre ILIKE %s OR cr.nro_parte ILIKE %s OR cr.bejerman_codigo ILIKE %s)')
        params.extend(['%' + text + '%'] * 4)
    subrubro = request.GET.get('subrubro') or request.GET.get('subrubro_codigo')
    if subrubro:
        where.append('cr.subrubro_codigo=%s'); params.append(subrubro)
    tipo = str(request.GET.get('tipo') or '').strip().lower()
    if tipo:
        if tipo not in TIPOS_ARTICULO:
            raise ValidationError('Tipo de artículo inválido. Seleccione nuevo o usado.')
        where.append("COALESCE(cr.tipo_articulo,'nuevo')=%s"); params.append(tipo)
    equipo = str(request.GET.get('equipo') or '').strip()
    if equipo:
        from .repuestos_views import _match_equipo_filter
    order = {'codigo': 'cr.codigo', 'nombre': 'cr.nombre', 'stock': 'cr.stock_on_hand',
             'stock_on_hand': 'cr.stock_on_hand', 'stock_min': 'cr.stock_min', 'multiplicador': 'cr.multiplicador'}
    direction = 'ASC' if request.GET.get('dir') == 'asc' else 'DESC'
    sort = order.get(request.GET.get('order'), 'cr.codigo')
    rows = query("""SELECT cr.*,sr.nombre AS subrubro_nombre
        FROM catalogo_repuestos cr LEFT JOIN repuestos_subrubros sr ON sr.codigo=cr.subrubro_codigo
        WHERE """ + ' AND '.join(where) + f' ORDER BY {sort} {direction} NULLS LAST,cr.id {direction}', params)
    if equipo:
        rows = [row for row in rows if _match_equipo_filter(equipo, row.get('estado'))]
    deposit = str(request.GET.get('deposito') or '').strip().upper() or None
    if deposit and deposit not in (*DEPOSITOS, DEPOSITO_TALLER):
        raise ValidationError('Depósito inválido. Seleccione VAL, SAR o Taller.')
    if deposit:
        # Taller es sólo de usados; VAL y SAR, sólo de nuevos.
        rows = [row for row in rows if (row.get('tipo_articulo') == 'usado') == (deposit == DEPOSITO_TALLER)]
    summaries = get_stock_summary([row['id'] for row in rows], deposito=deposit)
    config = get_repuestos_config()
    allow_costs = _can_view_costs(request.user)
    availability = request.GET.get('disponibilidad') or ''
    result = []
    for row in rows:
        _serialize_repuesto_cost(row, config, allow_costs)
        row['multiplicador_aplicado'] = row.get('multiplicador') or config.get('multiplicador_general')
        row.update(summaries.get(row['id'], {}))
        usado = row.get('tipo_articulo') == 'usado'
        available = row.get('disponible')
        row['stock_on_hand'] = row.get('stock_local') if usado else row.get('stock_bejerman')
        row['stock_alerta'] = available is not None and available <= decimal(row.get('stock_min'))
        row['stock_negativo'] = available is not None and available < 0
        matches = {
            'disponible': available is not None and available > 0,
            'agotado': available is not None and available <= 0,
            'bajo': row['stock_alerta'],
            'pendiente': not usado and not row.get('bejerman_vinculado'),
            'sync': not usado and row.get('estado_sync') not in ('sincronizado', 'sin_control_stock'),
        }
        if availability and not matches.get(availability, False):
            continue
        result.append(row)
    try:
        limit = max(1, min(int(request.GET.get('limit') or 2000), 2000))
        offset = max(0, int(request.GET.get('offset') or 0))
    except (ValueError, TypeError):
        raise ValidationError('La paginación debe contener números enteros.')
    sliced = result[offset:offset + limit]
    if request.GET.get('paginated') in ('1', 'true'):
        return {'items': sliced, 'total': len(result), 'limit': limit, 'offset': offset}
    return sliced


def ultimo_conteo(repuesto_id):
    """La fecha del último conteo sale del propio conteo: no se edita a mano."""
    return query("""SELECT c.created_at AS fecha,c.deposito,c.resultado,u.nombre AS usuario
          FROM repuestos_conteos c LEFT JOIN users u ON u.id=c.created_by
         WHERE c.repuesto_id=%s ORDER BY c.created_at DESC,c.id DESC LIMIT 1""", [repuesto_id], one=True)


def enrich_detail(row):
    row.update(get_stock_summary([row['id']]).get(row['id'], {}))
    row['stock_on_hand'] = row.get('stock_local') if row.get('tipo_articulo') == 'usado' else row.get('stock_bejerman')
    classification = query('SELECT cr.subrubro_codigo,sr.nombre AS subrubro_nombre,cr.bejerman_codigo '
                           'FROM catalogo_repuestos cr LEFT JOIN repuestos_subrubros sr '
                           'ON sr.codigo=cr.subrubro_codigo WHERE cr.id=%s', [row['id']], one=True)
    row.update(classification or {})
    row['ultimo_conteo'] = ultimo_conteo(row['id'])
    return row


class RepuestosSincronizacionView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def get(self, request):
        require_roles(request, ['jefe', 'admin', 'jefe_veedor', 'tecnico'])
        row = query("SELECT * FROM repuestos_sync_estado WHERE company_key='SEPID'", one=True) or {}
        row.update(enabled=getattr(settings, 'BEJERMAN_REPUESTOS_SYNC_ENABLED', True),
                   movements_enabled=getattr(settings, 'BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED', False),
                   conteo_emission_enabled=getattr(settings, 'BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED', False),
                   causa_conteo=getattr(settings, 'BEJERMAN_REPUESTOS_CAUSA_CONTEO', 'DS'),
                   environment=bejerman_environment(), intervals={
                       'stock': getattr(settings, 'BEJERMAN_REPUESTOS_STOCK_SECONDS', 60),
                       'purchases': getattr(settings, 'BEJERMAN_REPUESTOS_PURCHASE_SECONDS', 300),
                       'catalog': getattr(settings, 'BEJERMAN_REPUESTOS_CATALOG_SECONDS', 21600),
                       'partidas': getattr(settings, 'BEJERMAN_REPUESTOS_PARTIDAS_SECONDS', 600),
                   })
        return Response(row)

    def post(self, request):
        _require_manage(request)
        execute("UPDATE repuestos_sync_estado SET requested=TRUE,updated_at=NOW() WHERE company_key='SEPID'")
        return Response({'ok': True, 'requested': True})


class RepuestoVinculoBejermanView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, repuesto_id):
        _require_manage(request)
        code = code_key(request.data.get('codigo'))
        if not code:
            raise ValidationError('Ingrese el código oficial de Bejerman.')
        articles, subrubros = fetch_catalog()
        matches = [row for row in articles if code_key(row['codigo']) == code]
        if len(matches) != 1 or any(str(matches[0].get(field) or '').strip()
                                    for field in ('elemento1', 'elemento2', 'elemento3')):
            raise ValidationError('No se encontró un único artículo sin variantes con ese código en SEPID.')
        article = matches[0]
        sub = str(article.get('subrubro') or '').strip() or None
        if sub and not any(str(row.get('codigo') or '').strip() == sub for row in subrubros):
            raise ValidationError('El subrubro del artículo no está en el maestro; actualice el catálogo y vuelva a intentar.')
        with stock_lock(), transaction.atomic():
            current = query('SELECT * FROM catalogo_repuestos WHERE id=%s FOR UPDATE', [repuesto_id], one=True)
            if not current:
                raise ValidationError('Repuesto no encontrado.')
            if current.get('tipo_articulo') == 'usado':
                raise ValidationError('Los repuestos usados tienen el stock sólo en NEXORA y no se vinculan con Bejerman.')
            if current['bejerman_codigo'] and code_key(current['bejerman_codigo']) != code:
                raise ValidationError('La ficha ya tiene un vínculo oficial. Revise sus movimientos antes de cambiarlo.')
            conflict = query('SELECT id FROM catalogo_repuestos WHERE id<>%s AND '
                             '(UPPER(BTRIM(bejerman_codigo))=%s OR UPPER(BTRIM(codigo))=%s)',
                             [repuesto_id, code, code], one=True)
            if conflict:
                raise ValidationError('El código corresponde a otra ficha de NEXORA; se requiere revisión, sin fusionar historiales.')
            sub = str(article.get('subrubro') or '').strip() or None
            for row in subrubros:
                if str(row['codigo']).strip() == sub:
                    execute("""INSERT INTO repuestos_subrubros(codigo,nombre,fuente,sincronizado_at)
                        VALUES (%s,%s,'bejerman',NOW()) ON CONFLICT(codigo) DO UPDATE
                        SET nombre=EXCLUDED.nombre,fuente='bejerman',sincronizado_at=NOW()""", [sub, row['nombre']])
            execute('UPDATE catalogo_repuestos SET bejerman_codigo=%s,bejerman_descripcion=%s,'
                    'bejerman_controla_stock=%s,bejerman_controla_partida=%s,subrubro_codigo=%s,'
                    'bejerman_factor_conversion=%s,updated_at=NOW() WHERE id=%s',
                    [str(article['codigo']).strip(), article['nombre'], truth(article['controla_stock']),
                     truth(article['controla_partida']), sub, factor_conversion(article.get('factor_conversion')),
                     repuesto_id])
            execute("UPDATE repuestos_sync_estado SET requested=TRUE WHERE company_key='SEPID'")
            execute("INSERT INTO repuestos_conciliaciones(tipo,detalle,created_by) VALUES ('vinculo',%s::jsonb,%s)",
                    [json_value({'repuesto_id': repuesto_id, 'codigo': article['codigo']}), request.user.id])
        from .repuestos_views import _load_repuesto_detail
        return Response(_load_repuesto_detail(repuesto_id, request.user))


class RepuestoConteoView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, repuesto_id):
        """Nuevos: encola el ajuste ENT/SAL en Bejerman. Usados: fija el stock del taller."""
        from .repuestos_views import _can_manage_repuestos
        require_roles(request, ['jefe', 'jefe_veedor', 'tecnico'])
        if not _can_manage_repuestos(request.user):
            raise PermissionDenied('No tiene permiso de conteo.')
        data = request.data if isinstance(request.data, dict) else {}
        return Response(registrar_conteo(repuesto_id, data, request.user), status=201)


class RepuestosOperacionesView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def get(self, request):
        require_roles(request, ['jefe', 'admin', 'jefe_veedor', 'tecnico'])
        rows = query("SELECT * FROM repuestos_presupuesto_operaciones "
                     "WHERE estado NOT IN ('succeeded','cancelled') ORDER BY id DESC LIMIT 200")
        names = {}
        ids = sorted({int(item['repuesto_id']) for row in rows
                      for item in (row.get('request_payload') or {}).get('items', []) if item.get('repuesto_id')})
        if ids:
            names = {row['id']: row['nombre'] for row in query('SELECT id,nombre FROM catalogo_repuestos WHERE id=ANY(%s)', [ids])}
        for row in rows:
            row['items'] = [{**item, 'nombre': names.get(item.get('repuesto_id'))}
                            for item in (row.pop('request_payload') or {}).get('items', [])]
            row['origen'] = 'conteo' if row['tipo'] in ('ajuste_entrada', 'ajuste_salida') else 'presupuesto'
        return Response(rows)


class RepuestoOperacionDescartarView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, operacion_id):
        _require_manage(request)
        return Response(descartar_ajuste(operacion_id, request.user))


class RepuestoOperacionResolverView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, operacion_id):
        _require_manage(request)
        with stock_lock(), transaction.atomic():
            operation = query('SELECT * FROM repuestos_presupuesto_operaciones WHERE id=%s FOR UPDATE', [operacion_id], one=True)
            if not operation or operation['tipo'] != 'consumo' or operation['estado'] not in ('pending', 'blocked'):
                raise ValidationError('La operación no permite cambiar sus asignaciones.')
            payload = copy.deepcopy(operation['request_payload'])
            documents = (operation.get('response_payload') or {}).get('documents') or {}
            changes = request.data.get('items')
            if not isinstance(changes, list):
                raise ValidationError('Se requiere una lista de asignaciones.')
            for change in changes:
                if not isinstance(change, dict):
                    raise ValidationError('Cada asignación debe identificar un renglón.')
                try:
                    index = int(change['index']); item = payload['items'][index]
                    if index < 0:
                        raise ValueError()
                except (KeyError, TypeError, ValueError, IndexError):
                    raise ValidationError('Renglón inválido.')
                if documents.get(item['deposito'], {}).get('status') in ('sending', 'uncertain', 'confirmed'):
                    raise ValidationError('El renglón ya tiene un movimiento enviado; verifique su resultado.')
                try:
                    rid = int(change.get('repuesto_id') or item.get('repuesto_id') or 0)
                except (TypeError, ValueError):
                    raise ValidationError('El identificador del repuesto es inválido.')
                article = query('SELECT * FROM catalogo_repuestos WHERE id=%s', [rid], one=True) if rid else None
                if not article or not article['bejerman_codigo']:
                    raise ValidationError('Vincule primero el repuesto con su artículo oficial.')
                deposit = str(change.get('deposito') or item['deposito']).strip().upper()
                if deposit not in DEPOSITOS:
                    raise ValidationError('Seleccione VAL o SAR.')
                if documents.get(deposit, {}).get('status') in ('sending', 'uncertain', 'confirmed'):
                    raise ValidationError('El depósito destino ya tiene un movimiento enviado; verifique su resultado antes de reasignar.')
                item.update(repuesto_id=article['id'], codigo=article['bejerman_codigo'], vinculado=True,
                            deposito=deposit, partida=str(change.get('partida', item.get('partida')) or '').strip() or None,
                            controla_stock=article['bejerman_controla_stock'], controla_partida=article['bejerman_controla_partida'])
            execute("INSERT INTO repuestos_conciliaciones(tipo,detalle,created_by) VALUES ('asignacion_operacion',%s::jsonb,%s)",
                    [json_value({'operacion_id': operacion_id, 'antes': operation['request_payload'], 'despues': payload}), request.user.id])
            execute("UPDATE repuestos_presupuesto_operaciones SET request_payload=%s::jsonb,estado='pending',"
                    'last_error=NULL,updated_at=NOW() WHERE id=%s', [json_value(payload), operacion_id])
            execute("UPDATE repuestos_sync_estado SET requested=TRUE WHERE company_key='SEPID'")
        return Response({'ok': True})


class RepuestoOperacionVerificarView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, operacion_id):
        _require_manage(request)
        if not query('SELECT id FROM repuestos_presupuesto_operaciones WHERE id=%s', [operacion_id], one=True):
            raise ValidationError('Operación no encontrada.')
        execute("UPDATE repuestos_sync_estado SET requested=TRUE WHERE company_key='SEPID'")
        return Response({'ok': True, 'requested': True})
