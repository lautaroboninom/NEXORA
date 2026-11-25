"""Consulta del inventario, vínculo ERP y observaciones de conteo."""
import copy
import re

from django.conf import settings
from django.db import transaction
from django.utils.decorators import method_decorator
from rest_framework import permissions
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .helpers import require_roles
from ..permissions import MappedPermissionGuard
from .. import repuestos_alta_bejerman as alta_bejerman
from .. import repuestos_vinculo as vinculo
from .. import repuestos_busqueda as busqueda
from ..repuestos_bejerman_reader import bejerman_environment
from ..repuestos_bejerman_sync import code_key, factor_conversion, fetch_catalog, truth  # noqa: F401  (los tests las parchean acá)
from ..repuestos_conteos import descartar_ajuste, registrar_conteo
from ..repuestos_stock import (
    DEPOSITO_TALLER, DEPOSITOS, TIPOS_ARTICULO, decimal, execute, get_stock_summary, json_value, query, stock_lock,
)


def _sql_compacto(columna):
    """La columna sin acentos, en minúsculas y sin espacios, guiones ni guiones bajos (para comparar «JAY-10» con «JAY 10»)."""
    return "regexp_replace(" + busqueda.sql_plano(f"COALESCE({columna},'')") + ", '[ _-]+', '', 'g')"


def _require_manage(request):
    from .repuestos_views import _can_manage_repuestos
    require_roles(request, ['jefe', 'jefe_veedor', 'tecnico'])
    if not _can_manage_repuestos(request.user):
        raise PermissionDenied('No autorizado')


def inventory_rows(request):
    from .repuestos_views import _can_view_costs, _serialize_repuesto_cost
    from ..repuestos import get_repuestos_config

    estado = str(request.GET.get('estado_ficha') or 'activo').strip().lower()
    if estado not in ('activo', 'inactivo'):
        raise ValidationError('Estado de ficha inválido.')
    where, params = [('cr.activo' if estado == 'activo' else 'NOT cr.activo')], []
    text = str(request.GET.get('q') or '').strip()
    for word in text.split()[:10]:
        # Cada palabra se busca por separado y sin importar guiones, espacios, mayúsculas ni acentos:
        # «JAY-10» encuentra «JAY 10» y «Compresor JAY-10» encuentra «Compresor LONGFIAN JAY-10».
        compact = re.sub(r'[\s\-_]+', '', busqueda.plano(word))
        like = '%' + word + '%'
        clauses = ['cr.codigo ILIKE %s', 'cr.nombre ILIKE %s', 'cr.nro_parte ILIKE %s', 'cr.bejerman_codigo ILIKE %s']
        params.extend([like] * 4)
        if compact:
            for column in ('cr.codigo', 'cr.nombre', 'cr.nro_parte', 'cr.bejerman_codigo'):
                clauses.append(f"{_sql_compacto(column)} LIKE %s")
                params.append('%' + compact + '%')
        where.append('(' + ' OR '.join(clauses) + ')')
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
                   alta_enabled=alta_bejerman.alta_habilitada(),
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


class RepuestosBejermanArticulosView(APIView):
    """Busca en el maestro de Bejerman el artículo con que se vincula una ficha, nueva o existente."""
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def get(self, request):
        _require_manage(request)
        return Response(vinculo.buscar(request.GET.get('q')))


class RepuestoVinculoBejermanView(APIView):
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, repuesto_id):
        _require_manage(request)
        code, article, subrubros = vinculo.articulo_para_vincular(request.data.get('codigo'))
        with stock_lock(), transaction.atomic():
            current = query('SELECT * FROM catalogo_repuestos WHERE id=%s FOR UPDATE', [repuesto_id], one=True)
            if not current:
                raise ValidationError('Repuesto no encontrado.')
            if current.get('tipo_articulo') == 'usado':
                raise ValidationError('Los repuestos usados tienen el stock sólo en NEXORA y no se vinculan con Bejerman.')
            if current['bejerman_codigo'] and code_key(current['bejerman_codigo']) != code:
                raise ValidationError('La ficha ya tiene un vínculo oficial. Revise sus movimientos antes de cambiarlo.')
            if vinculo.ficha_con_codigo(code, excluir_id=repuesto_id):
                raise ValidationError('El código corresponde a otra ficha de NEXORA; se requiere revisión, sin fusionar historiales.')
            vinculo.aplicar_vinculo(repuesto_id, article, subrubros, request.user.id)
            # Un alta dudosa de este mismo código queda resuelta con el vínculo manual.
            execute("UPDATE repuestos_altas_bejerman SET estado='confirmado',"
                    "error='Vinculado desde «Ya existe en Bejerman».',updated_at=NOW() "
                    "WHERE repuesto_id=%s AND estado IN ('enviando','incierto') AND UPPER(BTRIM(codigo))=%s",
                    [repuesto_id, code])
        from .repuestos_views import _load_repuesto_detail
        return Response(_load_repuesto_detail(repuesto_id, request.user))


def _respuesta_alta(request, repuesto_id, estado, mensaje):
    from .repuestos_views import _load_repuesto_detail
    status = 201 if estado == 'confirmado' else 202 if estado == 'incierto' else 200
    return Response({'estado': estado, 'mensaje': mensaje, 'alta': alta_bejerman.ultima_alta(repuesto_id),
                     'repuesto': _load_repuesto_detail(repuesto_id, request.user)}, status=status)


# El intento de alta tiene que quedar guardado antes de llamar a Bejerman: estas vistas no
# corren dentro de la transacción del pedido.
@method_decorator(transaction.non_atomic_requests, name='dispatch')
class RepuestoAltaBejermanView(APIView):
    """Crea en Bejerman el artículo de una ficha provisoria tomando otro como modelo."""
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def get(self, request, repuesto_id):
        _require_manage(request)
        return Response(alta_bejerman.previsualizar(repuesto_id, request.GET.get('modelo'), request.user.id))

    def post(self, request, repuesto_id):
        _require_manage(request)
        estado, mensaje = alta_bejerman.crear(repuesto_id, request.data, request.user.id)
        return _respuesta_alta(request, repuesto_id, estado, mensaje)


@method_decorator(transaction.non_atomic_requests, name='dispatch')
class RepuestoAltaBejermanVerificarView(APIView):
    """Resuelve un alta cuya respuesta no llegó leyendo el maestro de Bejerman."""
    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def post(self, request, repuesto_id):
        _require_manage(request)
        estado, mensaje = alta_bejerman.verificar(repuesto_id, request.user.id)
        return _respuesta_alta(request, repuesto_id, estado, mensaje)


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
