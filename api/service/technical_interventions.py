"""Carga técnica única y cálculo comercial. Los DTO técnicos nunca contienen importes."""

import json
import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import connection, transaction
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from .permissions import user_has_permission
from .views.helpers import q, exec_void, exec_returning

logger = logging.getLogger(__name__)

CLOSED_STATES = {'entregado','liberado','baja','alquilado','vendido_pendiente_entrega','vendido_entregado'}
# La intervención no tiene importes: la ve quien puede abrir la hoja de servicio.
VIEW_PERMISSIONS = ("page.ingresos_history","page.work_queues","page.budget_queues","page.logistics","page.liberados",
                    "page.service_sheet_principal","action.ingreso.edit_basics","action.ingreso.edit_diagnosis",
                    "action.ingreso.edit_location","action.ingreso.edit_delivery","action.ingreso.manage_derivations",
                    "action.ingreso.repair_transitions","action.ingreso.baja_alta","action.presupuesto.manage")
# Versiones sobre las que un cambio de la carga técnica requiere un presupuesto nuevo.
NEW_VERSION_STATES = {'presupuestado','emitido','aprobado','rechazado'}
# Una ampliación vuelve a diagnosticado a la orden que ya estaba presupuestada o en reparación.
REOPENED_STATES = {'presupuestado','reparar','reparado'}
# Pendientes de presupuesto suma, además de los presupuestos pendientes, la orden
# diagnosticada con una ampliación enviada que todavía no tiene su versión nueva.
# Lo que el técnico guardó y no envió no aparece. Requiere los alias t (ingresos) y q
# (última versión) de la consulta de la cola y del contador del menú.
PENDING_QUEUE_EXTRA_SQL = """ OR (t.estado='diagnosticado' AND EXISTS (
          SELECT 1 FROM technical_interventions ti WHERE ti.ingreso_id=t.id
          AND ti.submitted_revision=ti.scope_revision
          AND ti.scope_revision IS DISTINCT FROM q.technical_revision
        ))"""


class Conflict(APIException):
    status_code = 409
    default_detail = "La información cambió. Recargá la ficha antes de continuar."


def available():
    # La carga técnica requiere PostgreSQL; las pruebas sobre SQLite siguen el circuito anterior.
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cur:
        cur.execute("SELECT to_regclass('technical_interventions') IS NOT NULL")
        return cur.fetchone()[0]


def decimal_value(value, label, *, positive=False):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or (positive and result <= 0):
            raise ValueError
        if result > Decimal('99999999.99') or result != result.quantize(Decimal('.01')):
            raise ValueError
        return result
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError(f"{label}: ingresá un número válido con hasta dos decimales.")


def minutes_value(value):
    if isinstance(value, bool):
        raise ValidationError("El tiempo debe expresarse en minutos enteros.")
    try:
        result = int(value)
        if str(result) != str(value) or not 0 <= result <= 525600:
            raise ValueError
        return result
    except (ValueError, TypeError):
        raise ValidationError("El tiempo debe expresarse en minutos enteros entre 0 y 525600.")


def catalog_identifier(value):
    if isinstance(value,bool):
        raise ValidationError("Identificador de catálogo inválido.")
    try:
        result = int(value)
        if result <= 0 or str(result) != str(value):
            raise ValueError
        return result
    except (ValueError,TypeError):
        raise ValidationError("Identificador de catálogo inválido.")


def calculate_labor(minutes, first_hour, additional_hour, seventh_hour=None):
    minutes = minutes_value(minutes)
    if minutes == 0:
        raise ValidationError("Ingresá el tiempo estimado antes de presupuestar.")
    first = decimal_value(first_hour, "Primera hora")
    additional = decimal_value(additional_hour, "Hora adicional")
    seventh = decimal_value(seventh_hour, "Hora desde la séptima") if seventh_hour is not None else additional
    return (first + Decimal(min(max(minutes - 60, 0), 300)) * additional / 60
            + Decimal(max(minutes - 360, 0)) * seventh / 60).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def can_manage(user):
    return user_has_permission(user, "action.presupuesto.manage")


def can_edit(user, ingreso):
    """Modifican la intervención el técnico asignado y quien presupuesta (jefe y jefe suplente)."""
    return can_manage(user) or (user_has_permission(user, "action.ingreso.edit_diagnosis")
                                and int(ingreso['asignado_a'] or 0) == int(user.id))


def ingreso_data(ingreso_id, user=None, *, write=False, lock=False):
    row = q("""SELECT i.id, i.asignado_a, i.estado::text, i.resolucion, i.descripcion_problema,
               COALESCE(i.trabajos_realizados,'') AS trabajos_historicos,
               COALESCE(NULLIF(d.tipo_equipo,''), m.tipo_equipo,'') AS tipo_equipo, COALESCE(b.nombre,'') AS marca,
               COALESCE(m.nombre,'') AS modelo, m.id AS modelo_id,
               COALESCE(NULLIF(i.equipo_variante,''), NULLIF(d.variante,''), m.variante,'') AS variante
          FROM ingresos i JOIN devices d ON d.id=i.device_id
          LEFT JOIN models m ON m.id=d.model_id
          LEFT JOIN marcas b ON b.id=COALESCE(d.marca_id,m.marca_id)
          WHERE i.id=%s""" + (" FOR UPDATE OF i" if lock else ""), [ingreso_id], one=True)
    if not row:
        raise NotFound("Orden de servicio inexistente.")
    if user is not None:
        if write and not can_edit(user, row):
            raise PermissionDenied("Solo el técnico asignado o quien presupuesta puede modificar la intervención.")
        if not any(user_has_permission(user, code) for code in VIEW_PERMISSIONS):
            raise PermissionDenied("No autorizado para ver la intervención técnica.")
        if write and row['estado'] in CLOSED_STATES:
            raise ValidationError("La orden está cerrada. No se puede modificar la intervención.")
    return row


def _ensure(ingreso_id):
    exec_void("INSERT INTO technical_interventions(ingreso_id) VALUES (%s) ON CONFLICT DO NOTHING", [ingreso_id])
    return q("SELECT * FROM technical_interventions WHERE ingreso_id=%s FOR UPDATE", [ingreso_id], one=True)


def _audit(user, ingreso_id):
    exec_void("SELECT set_config('app.user_id', %s, true)", [str(user.id)])
    exec_void("SELECT set_config('app.user_role', %s, true)", [str(user.rol)])
    exec_void("SELECT set_config('app.ingreso_id', %s, true)", [str(ingreso_id)])


def equipment_hints(ingreso):
    # Las mismas búsquedas con las que el presupuesto prioriza los repuestos del equipo.
    brand, model, variant = (str(ingreso.get(key) or '').strip() for key in ('marca','modelo','variante'))
    hints = []
    for parts in ([brand,model,variant],[brand,model],[model,variant],[model]):
        hint = ' | '.join(filter(None,parts))
        if hint and hint.lower() not in {value.lower() for value in hints}:
            hints.append(hint)
    return hints


def _equipment_line(ingreso, *, variant=True):
    """Equipo en el formato del catálogo de repuestos: «Marca | Modelo | Variante». Sin modelo no hay equipo."""
    if not str(ingreso.get('modelo') or '').strip():
        return ''
    keys = ('marca','modelo','variante') if variant else ('marca','modelo')
    return ' | '.join(filter(None,(str(ingreso.get(key) or '').strip() for key in keys)))


def _covers(lines, line):
    # Una línea asociada cubre al equipo si coincide desde el comienzo: la marca abarca
    # todos sus modelos y el modelo, todas sus variantes.
    from .views.repuestos_views import _normalize_equipo_token, _parse_equipo_lines, _split_equipo_parts
    target = [_normalize_equipo_token(part) for part in _split_equipo_parts(line)]
    for entry in _parse_equipo_lines(lines):
        parts = [_normalize_equipo_token(part) for part in _split_equipo_parts(entry)]
        if parts and parts == target[:len(parts)]:
            return True
    return False


def work_catalog(ingreso):
    line = _equipment_line(ingreso)
    rows = q("SELECT id,nombre,equipos FROM technical_work_catalog WHERE activo ORDER BY nombre") or []
    return [dict(id=row['id'],nombre=row['nombre'],asociado=bool(line) and _covers(row['equipos'],line)) for row in rows]


def catalog_parts(ingreso, text='', limit=50):
    """Repuestos activos sin importes: primero los asociados al equipo de la orden, como en el presupuesto."""
    from .views.repuestos_views import _equipo_hint_rank, _parse_equipo_lines
    hints = equipment_hints(ingreso)
    like = f"%{str(text or '').strip()}%"
    candidates = q("""SELECT id,codigo,nombre,estado FROM catalogo_repuestos
                      WHERE activo AND NULLIF(BTRIM(estado),'') IS NOT NULL AND (codigo ILIKE %s OR nombre ILIKE %s)
                      ORDER BY codigo DESC""",[like,like]) or []
    ranks = {row['id']:_equipo_hint_rank(hints,row['estado']) for row in candidates}
    # El orden por código se conserva entre repuestos con la misma coincidencia.
    associated = sorted((row for row in candidates if ranks[row['id']] > 0),key=lambda row: ranks[row['id']],reverse=True)
    others = q("""SELECT id,codigo,nombre,estado FROM catalogo_repuestos
                  WHERE activo AND (codigo ILIKE %s OR nombre ILIKE %s) AND NOT (id=ANY(%s::int[]))
                  ORDER BY codigo DESC LIMIT %s""",[like,like,[row['id'] for row in associated],limit]) or []
    return [dict(id=row['id'],codigo=row['codigo'],nombre=row['nombre'],
                 equipos_asociados=_parse_equipo_lines(row['estado']),asociado=ranks.get(row['id'],0) > 0)
            for row in [*associated[:limit],*others]]


def remember_equipment(ingreso):
    """Asocia los trabajos y repuestos de la orden con su equipo: cada equipo completa sus listas con el uso."""
    from .views.repuestos_views import _parse_equipo_lines
    line = _equipment_line(ingreso)
    if not line:
        return
    # Los trabajos quedan asociados al modelo; los repuestos, también a la variante, como en su catálogo.
    for table,column,key,entry,touch in (('technical_work_catalog','equipos','trabajo_id',_equipment_line(ingreso,variant=False),''),
                                         ('catalogo_repuestos','estado','repuesto_id',line,',updated_at=now()')):
        used = q(f"""SELECT id,{column} AS equipos FROM {table}
                     WHERE id IN (SELECT {key} FROM technical_intervention_items WHERE ingreso_id=%s)""",[ingreso['id']]) or []
        missing = [row['id'] for row in used if not _covers(row['equipos'],line)]
        if not missing:
            continue
        # Bloquear y releer conserva una asociación registrada en paralelo desde otra orden.
        for row in q(f"SELECT id,{column} AS equipos FROM {table} WHERE id=ANY(%s::int[]) ORDER BY id FOR UPDATE",[missing]) or []:
            if not _covers(row['equipos'],line):
                exec_void(f"UPDATE {table} SET {column}=%s{touch} WHERE id=%s",['\n'.join([*_parse_equipo_lines(row['equipos']),entry]),row['id']])


def items(ingreso_id):
    return q("""SELECT t.id, t.tipo, t.trabajo_id, t.repuesto_id,
                 COALESCE(w.nombre,r.nombre) AS descripcion, r.codigo,
                 t.cantidad_prevista, t.cantidad_realizada, t.observaciones
          FROM technical_intervention_items t
          LEFT JOIN technical_work_catalog w ON w.id=t.trabajo_id
          LEFT JOIN catalogo_repuestos r ON r.id=t.repuesto_id
          WHERE t.ingreso_id=%s ORDER BY t.id""", [ingreso_id]) or []


def detail(ingreso_id, user=None):
    ingreso = ingreso_data(ingreso_id, user)
    if ingreso['estado'] in CLOSED_STATES:
        close_orphan_requests(ingreso_id)
    intervention = q("""SELECT revision, scope_revision, submitted_revision, minutos_estimados, minutos_reales,
                     sin_falla, observaciones, submitted_at, notas_migracion FROM technical_interventions WHERE ingreso_id=%s""", [ingreso_id], one=True)
    result = intervention or dict(revision=0, scope_revision=0, submitted_revision=None, minutos_estimados=0,
                                  minutos_reales=0, sin_falla=ingreso['estado']=='controlado_sin_defecto' or ingreso['resolucion']=='no_se_encontro_falla', observaciones='', submitted_at=None,
                                  notas_migracion='')
    result.update(ingreso_id=ingreso_id, diagnostico=ingreso['descripcion_problema'] or '',
                  trabajos_historicos=ingreso['trabajos_historicos'], tipo_equipo=ingreso['tipo_equipo'], items=items(ingreso_id))
    result['solicitudes'] = q("""SELECT id,tipo,nombre,cantidad,observaciones,estado,respuesta,created_at
             FROM technical_catalog_requests WHERE ingreso_id=%s ORDER BY id""", [ingreso_id]) or []
    pending = any(r['estado'] == 'pendiente' for r in result['solicitudes'])
    latest = q("SELECT estado::text FROM quotes WHERE ingreso_id=%s ORDER BY version_num DESC,id DESC LIMIT 1", [ingreso_id], one=True)
    ready = result['submitted_revision'] is not None and result['submitted_revision'] == result['scope_revision']
    result['estado_revision'] = ('alta_pendiente' if pending else 'listo_revision' if ready else
        'ampliacion_pendiente' if latest and latest['estado'] in {'presupuestado','emitido','aprobado'} and intervention else 'en_preparacion')
    result['orden_cerrada'] = ingreso['estado'] in CLOSED_STATES
    result['puede_editar'] = user is not None and not result['orden_cerrada'] and can_edit(user, ingreso)
    return result


def close_orphan_requests(ingreso_id=None):
    """Una solicitud que quedó pendiente en una orden ya cerrada no se puede resolver:
    se cierra con una respuesta automática para que su aviso no quede abierto."""
    from .technical_catalog_notifications import notify_catalog_request_resolved
    rows = q("""UPDATE technical_catalog_requests r
                   SET estado='rechazada',respuesta='La orden se cerró antes de resolver la solicitud.',resolved_at=now()
                  FROM ingresos i
                 WHERE i.id=r.ingreso_id AND r.estado='pendiente' AND i.estado::text=ANY(%s)
                   AND (%s::int IS NULL OR r.ingreso_id=%s)
             RETURNING r.id""", [sorted(CLOSED_STATES),ingreso_id,ingreso_id]) or []
    for row in rows:
        notify_catalog_request_resolved(row['id'])
    return [row['id'] for row in rows]


def _check_revision(intervention, expected):
    try:
        matches = int(expected) == intervention['revision']
    except (TypeError, ValueError):
        matches = False
    if not matches:
        raise Conflict()


def save(ingreso_id, user, data):
    if not user_has_permission(user, 'action.ingreso.edit_diagnosis'):
        raise PermissionDenied("No autorizado para modificar la intervención técnica.")
    allowed = {'revision','diagnostico','minutos_estimados','minutos_reales','sin_falla','observaciones','items','notas_revisadas'}
    if set(data) - allowed:
        raise ValidationError("La carga técnica solo admite campos técnicos.")
    with transaction.atomic():
        ingreso = ingreso_data(ingreso_id, user, write=True, lock=True)
        previous = q("SELECT * FROM technical_interventions WHERE ingreso_id=%s", [ingreso_id], one=True)
        if previous is None and data.get('revision') != 0:
            raise Conflict()
        intervention = _ensure(ingreso_id)
        _audit(user, ingreso_id)
        if previous:
            _check_revision(intervention, data.get('revision'))
        old_items = items(ingreso_id)
        new_items = old_items
        if 'items' in data:
            if not isinstance(data['items'], list) or len(data['items']) > 200:
                raise ValidationError("La lista admite hasta 200 artículos.")
            new_items = []
            old_by_id = {i['id']:i for i in old_items}
            seen = set()
            for item in data['items']:
                if not isinstance(item,dict):
                    raise ValidationError("Cada artículo debe ser un registro de la lista.")
                kind = item.get('tipo')
                key = 'trabajo_id' if kind == 'trabajo' else 'repuesto_id' if kind == 'repuesto' else None
                if not key:
                    raise ValidationError("Tipo de artículo inválido.")
                catalog_id = catalog_identifier(item.get(key))
                table = 'technical_work_catalog' if kind == 'trabajo' else 'catalogo_repuestos'
                item_id = item.get('id')
                if item_id is not None and (item_id not in old_by_id or item_id in seen):
                    raise ValidationError("Artículo ajeno a la orden o repetido.")
                retained = old_by_id.get(item_id)
                same_article = retained and retained['tipo'] == kind and retained[key] == catalog_id
                # Desactivar un artículo impide seleccionarlo nuevamente, pero permite
                # registrar la ejecución de uno que ya estaba incluido en la reparación.
                if not same_article and not q(f"SELECT id FROM {table} WHERE id=%s AND activo", [catalog_id], one=True):
                    raise ValidationError("El artículo debe existir y estar activo. Solicitá su alta si falta.")
                seen.add(item_id)
                new_items.append(dict(id=item_id,tipo=kind,trabajo_id=catalog_id if kind=='trabajo' else None,
                    repuesto_id=catalog_id if kind=='repuesto' else None,
                    cantidad_prevista=decimal_value(item.get('cantidad_prevista',1),'Cantidad prevista',positive=True),
                    cantidad_realizada=decimal_value(item.get('cantidad_realizada',0),'Cantidad realizada'),
                    observaciones=str(item.get('observaciones','')).strip()[:2000]))
        estimated = minutes_value(data.get('minutos_estimados',intervention['minutos_estimados']))
        actual = minutes_value(data.get('minutos_reales',intervention['minutos_reales']))
        no_fault = data.get('sin_falla',intervention['sin_falla'])
        if not isinstance(no_fault,bool):
            raise ValidationError("La indicación sin falla debe ser verdadera o falsa.")
        diagnosis = str(data.get('diagnostico',ingreso['descripcion_problema'] or '')).strip()
        notes = str(data.get('observaciones',intervention['observaciones'])).strip()[:4000]
        def scope(rows):
            # La ejecución hasta la cantidad prevista es avance; un excedente cambia el alcance.
            return [(r['tipo'],r['trabajo_id'],r['repuesto_id'],max(Decimal(str(r['cantidad_prevista'])),Decimal(str(r['cantidad_realizada']))),r['observaciones']) for r in rows]
        changed = (scope(old_items) != scope(new_items) or estimated != intervention['minutos_estimados']
                   or no_fault != intervention['sin_falla'] or notes != intervention['observaciones']
                   or diagnosis != (ingreso['descripcion_problema'] or ''))
        if 'items' in data:
            retained = [r['id'] for r in new_items if r['id'] is not None]
            exec_void("DELETE FROM technical_intervention_items WHERE ingreso_id=%s AND NOT (id=ANY(%s::int[]))", [ingreso_id,retained])
            for item in new_items:
                values = [item[k] for k in ('tipo','trabajo_id','repuesto_id','cantidad_prevista','cantidad_realizada','observaciones')]
                if item['id'] is None:
                    exec_void("""INSERT INTO technical_intervention_items(ingreso_id,tipo,trabajo_id,repuesto_id,cantidad_prevista,cantidad_realizada,observaciones)
                                VALUES (%s,%s,%s,%s,%s,%s,%s)""", [ingreso_id,*values])
                else:
                    exec_void("""UPDATE technical_intervention_items SET tipo=%s,trabajo_id=%s,repuesto_id=%s,
                                cantidad_prevista=%s,cantidad_realizada=%s,observaciones=%s WHERE id=%s AND ingreso_id=%s""", [*values,item['id'],ingreso_id])
            remember_equipment(ingreso)
        exec_void("""UPDATE technical_interventions SET revision=revision+1,scope_revision=scope_revision+%s,
                   minutos_estimados=%s,minutos_reales=%s,sin_falla=%s,observaciones=%s,updated_at=now(),updated_by=%s WHERE ingreso_id=%s""",
                  [int(changed),estimated,actual,no_fault,notes,user.id,ingreso_id])
        exec_void('UPDATE ingresos SET descripcion_problema=%s WHERE id=%s',[diagnosis,ingreso_id])
        if data.get('notas_revisadas') is True:
            exec_void("UPDATE technical_interventions SET notas_migracion='' WHERE ingreso_id=%s",[ingreso_id])
    return detail(ingreso_id,user)


def technical_snapshot(ingreso_id):
    data = detail(ingreso_id)
    return {key:data[key] for key in ('diagnostico','observaciones','items','scope_revision','sin_falla','minutos_estimados')}


def work_text(snapshot, *, actual=False):
    lines = []
    for item in snapshot.get('items',[]):
        quantity = Decimal(str(item['cantidad_realizada'] if actual else max(Decimal(str(item['cantidad_prevista'])),Decimal(str(item['cantidad_realizada'])))))
        if quantity <= 0:
            continue
        label = ('Reemplazo de ' if item['tipo']=='repuesto' else '') + item['descripcion']
        quantity_text = f" (cantidad: {quantity.normalize():f})" if quantity > 1 else ''
        lines.append(f"• {label}{quantity_text}" + (f". {item['observaciones']}" if item.get('observaciones') else ''))
    if snapshot.get('observaciones'):
        lines.append(snapshot['observaciones'])
    return '\n'.join(lines)


def _json(value):
    return json.dumps(value,ensure_ascii=False,default=str)


def json_object(value):
    # Django deja los JSON de consultas SQL directas como texto para que los decodifique el campo.
    return json.loads(value) if isinstance(value,str) else (value or {})


def stored_document(quote_id):
    # El helper general normaliza bytes como texto; un PDF debe conservar sus bytes originales.
    with connection.cursor() as cursor:
        cursor.execute("SELECT filename,pdf FROM technical_quote_documents WHERE quote_id=%s",[quote_id])
        row = cursor.fetchone()
    return (row[0],bytes(row[1])) if row and row[1] else None


def _fixed_price_choice(ingreso_id):
    candidates = q("""SELECT DISTINCT w.id FROM technical_intervention_items t
        JOIN technical_work_catalog w ON w.id=t.trabajo_id
        WHERE t.ingreso_id=%s AND w.precio_final IS NOT NULL AND w.activo""",[ingreso_id])
    return candidates[0]['id'] if len(candidates)==1 else None, len(candidates)>1


RATE_SELECT = """SELECT r.id,r.tipo_equipo,r.marca,r.modelo_id,COALESCE(m.nombre,'') AS modelo,COALESCE(b.nombre,'') AS modelo_marca,
                        COALESCE(m.tipo_equipo,'') AS modelo_tipo,r.variante,r.primera_hora,r.hora_adicional,r.hora_desde_septima
                   FROM technical_labor_rates r LEFT JOIN models m ON m.id=r.modelo_id LEFT JOIN marcas b ON b.id=m.marca_id"""


def matching_rate(ingreso):
    """Tarifa más específica para el equipo: variante, modelo, marca en ese tipo, marca en
    todos sus tipos y, por último, tipo de equipo. Cada nivel pisa al anterior."""
    return q(RATE_SELECT + """
             WHERE (r.tipo_equipo IS NULL OR r.tipo_equipo=LOWER(BTRIM(%s::text)))
               AND (r.marca IS NULL OR LOWER(BTRIM(r.marca))=LOWER(BTRIM(%s::text)))
               AND (r.modelo_id IS NULL OR r.modelo_id=%s::int)
               AND (r.variante IS NULL OR LOWER(BTRIM(r.variante))=LOWER(BTRIM(%s::text)))
             ORDER BY (r.variante IS NOT NULL) DESC,(r.modelo_id IS NOT NULL) DESC,
                      (r.marca IS NOT NULL AND r.tipo_equipo IS NOT NULL) DESC,(r.marca IS NOT NULL) DESC
             LIMIT 1""",[ingreso['tipo_equipo'],ingreso['marca'],ingreso.get('modelo_id'),ingreso.get('variante') or ''],one=True)


def rate_scope_label(rate):
    if rate.get('modelo_id'):
        label = f"Modelo {' '.join(filter(None,[rate.get('modelo_marca'),rate.get('modelo')]))}"
        return label + (f" · variante {rate['variante']}" if rate.get('variante') else '')
    if rate.get('marca'):
        return f"Marca {rate['marca']} · {rate['tipo_equipo'] if rate.get('tipo_equipo') else 'todos sus tipos de equipo'}"
    return f"Tipo de equipo {rate.get('tipo_equipo') or ''}".strip()


def rate_scope(data):
    """Alcance de una tarifa cargada por el jefe: (tipo_equipo, marca, modelo_id, variante)."""
    variant = str(data.get('variante') or '').strip() or None
    if data.get('modelo_id') not in (None,''):
        model_id = catalog_identifier(data['modelo_id'])
        if not q('SELECT id FROM models WHERE id=%s',[model_id],one=True):
            raise ValidationError('El modelo no existe en el catálogo.')
        if variant and len(variant)>160:
            raise ValidationError('La variante admite hasta 160 caracteres.')
        return None,None,model_id,variant
    if variant:
        raise ValidationError('Para una tarifa por variante elegí también el modelo.')
    brand = str(data.get('marca') or '').strip() or None
    kind = str(data.get('tipo_equipo') or '').strip().lower() or None
    if brand and len(brand)>160:
        raise ValidationError('La marca admite hasta 160 caracteres.')
    if kind and len(kind)>160:
        raise ValidationError('El tipo de equipo admite hasta 160 caracteres.')
    if brand and data.get('todos_los_tipos') is True:
        kind = None
    elif brand and not kind:
        raise ValidationError('Elegí el tipo de equipo o indicá que la tarifa de la marca vale para todos sus tipos.')
    if not kind and not brand:
        raise ValidationError('Seleccioná el tipo de equipo, la marca o el modelo.')
    return kind,brand,None,None


def save_rate(scope, first, following, third, rate_id=None, *, keep_third=False):
    """Crea o actualiza la tarifa de un alcance; no puede haber dos para el mismo.
    Con keep_third, una tarifa existente conserva su tramo desde la séptima hora."""
    kind,brand,model_id,variant = scope
    existing = q("""SELECT id,hora_desde_septima FROM technical_labor_rates
                    WHERE COALESCE(tipo_equipo,'')=COALESCE(%s::text,'') AND COALESCE(LOWER(BTRIM(marca)),'')=COALESCE(LOWER(BTRIM(%s::text)),'')
                      AND COALESCE(modelo_id,0)=COALESCE(%s::int,0) AND COALESCE(LOWER(BTRIM(variante)),'')=COALESCE(LOWER(BTRIM(%s::text)),'')""",
                 [kind,brand,model_id,variant],one=True)
    if rate_id is not None and existing and existing['id'] != rate_id:
        raise ValidationError('Ya hay una tarifa para ese alcance. Editá esa tarifa.')
    target = rate_id if rate_id is not None else (existing['id'] if existing else None)
    if keep_third and target is not None:
        previous = q('SELECT hora_desde_septima FROM technical_labor_rates WHERE id=%s',[target],one=True) or {}
        third = previous.get('hora_desde_septima')
    values = [kind,brand,model_id,variant,first,following,third]
    if target is None:
        exec_void("""INSERT INTO technical_labor_rates(tipo_equipo,marca,modelo_id,variante,primera_hora,hora_adicional,hora_desde_septima)
                     VALUES (%s,%s,%s,%s,%s,%s,%s)""",values)
    else:
        exec_void("""UPDATE technical_labor_rates SET tipo_equipo=%s,marca=%s,modelo_id=%s,variante=%s,primera_hora=%s,
                     hora_adicional=%s,hora_desde_septima=%s,updated_at=now() WHERE id=%s""",[*values,target])


def _labor(ingreso_id, quote_id, overrides=None):
    data = detail(ingreso_id)
    ingreso = ingreso_data(ingreso_id)
    previous = json_object(q("SELECT labor_snapshot FROM quotes WHERE id=%s",[quote_id],one=True)['labor_snapshot'])
    overrides = overrides or {}
    minutes = minutes_value(overrides.get('minutos_presupuestados',previous.get('minutos_presupuestados',data['minutos_estimados'])))
    bonified = overrides.get('bonificado',previous.get('bonificado',False) if data['sin_falla'] else False)
    if not isinstance(bonified,bool):
        raise ValidationError("Bonificado debe ser verdadero o falso.")
    suggested, ambiguous = _fixed_price_choice(ingreso_id)
    selected = overrides.get('precio_final_trabajo_id',previous.get('precio_final_trabajo_id',suggested))
    if data['sin_falla']:
        selected = None
    result = dict(minutos_presupuestados=minutes,bonificado=bonified,sin_falla=data['sin_falla'],tipo_equipo=ingreso['tipo_equipo'],
                  modo_cobro='precio_final' if selected is not None else 'horas',precio_final_trabajo_id=selected,
                  requiere_seleccion_precio_final=(previous.get('requiere_seleccion_precio_final',ambiguous)
                      if 'precio_final_trabajo_id' not in overrides else False))
    if selected is not None:
        selected = catalog_identifier(selected)
        work = q('SELECT id,nombre,precio_final FROM technical_work_catalog WHERE id=%s AND activo',[selected],one=True)
        if not work or work['precio_final'] is None:
            raise ValidationError('Seleccioná un trabajo activo con precio final configurado.')
        default = previous.get('importe') if previous.get('precio_final_trabajo_id')==selected else work['precio_final']
        amount = decimal_value(overrides.get('importe_precio_final',default),'Precio final de la reparación')
        result.update(precio_final_trabajo_id=selected,nombre_precio_final=work['nombre'],tarifa_precio_final=str(work['precio_final']),
                      tarifa_pendiente=False,importe=str(amount))
    elif data['sin_falla']:
        value = q("SELECT diagnostico_limpieza FROM technical_billing_config WHERE id=1",one=True)['diagnostico_limpieza']
        if value is None:
            result.update(tarifa_pendiente=True,importe=None)
        else:
            result.update(tarifa_pendiente=False,tarifa_diagnostico=str(value),importe=str(Decimal('0.00') if bonified else value))
    else:
        rate = matching_rate(ingreso)
        if rate is None:
            result.update(tarifa_pendiente=True,importe=None)
        else:
            result.update(tarifa_pendiente=False,primera_hora=str(rate['primera_hora']),hora_adicional=str(rate['hora_adicional']),
                          hora_desde_septima=str(rate['hora_desde_septima'] if rate['hora_desde_septima'] is not None else rate['hora_adicional']),
                          tarifa_tipo_equipo=rate['tipo_equipo'],marca_tarifa=rate['marca'],alcance_tarifa=rate_scope_label(rate),
                          importe=str(calculate_labor(minutes,rate['primera_hora'],rate['hora_adicional'],rate['hora_desde_septima'])))
    if bonified and not data['sin_falla']:
        raise ValidationError("La bonificación prevista corresponde al diagnóstico y limpieza sin falla.")
    exec_void("UPDATE quotes SET labor_snapshot=%s::jsonb WHERE id=%s",[_json(result),quote_id])
    exec_void("DELETE FROM quote_items WHERE quote_id=%s AND tipo='mano_obra'",[quote_id])
    exec_void('DELETE FROM quote_items WHERE quote_id=%s AND technical_final_price',[quote_id])
    if selected is not None:
        # Conservar cantidades, referencias y costos para stock; el precio acordado
        # cubre toda la reparación y no debe volver a sumar sus repuestos.
        exec_void('''UPDATE quote_items SET precio_u_fuera_precio_final=COALESCE(precio_u_fuera_precio_final,precio_u),precio_u=0
                     WHERE quote_id=%s AND tipo IN ('repuesto','servicio')''',[quote_id])
        exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,technical_final_price)
                     VALUES (%s,'servicio',%s,1,%s,TRUE)""",
                  [quote_id,work['nombre']+' · Precio final de la reparación (mano de obra y repuestos incluidos)',amount])
        return result
    exec_void('''UPDATE quote_items SET precio_u=precio_u_fuera_precio_final,precio_u_fuera_precio_final=NULL
                 WHERE quote_id=%s AND precio_u_fuera_precio_final IS NOT NULL''',[quote_id])
    hours = format(Decimal(minutes)/60, '.2f').rstrip('0').rstrip('.').replace('.',',')
    label = 'Diagnóstico y limpieza' + (' (bonificado)' if bonified else '') if data['sin_falla'] else f"Mano de obra ({hours} h)"
    exec_void("INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u) VALUES (%s,'mano_obra',%s,1,%s)",[quote_id,label,result['importe'] or 0])
    return result


def sync_draft(ingreso_id, quote_id):
    from .views.quotes_views import _resolve_repuesto_data, _refresh_quote_totals
    snapshot = technical_snapshot(ingreso_id)
    current_ids = [item['id'] for item in snapshot['items']]
    exec_void("DELETE FROM quote_items WHERE quote_id=%s AND technical_item_id IS NOT NULL AND NOT (technical_item_id=ANY(%s::int[]))",[quote_id,current_ids])
    for item in snapshot['items']:
        quantity = max(Decimal(str(item['cantidad_prevista'])),Decimal(str(item['cantidad_realizada'])))
        existing = q("SELECT id,repuesto_id FROM quote_items WHERE quote_id=%s AND technical_item_id=%s",[quote_id,item['id']],one=True)
        if existing and existing['repuesto_id'] == item['repuesto_id']:
            exec_void("UPDATE quote_items SET qty=%s,descripcion=%s WHERE id=%s",[quantity,item['descripcion'],existing['id']])
            continue
        if existing:
            exec_void("DELETE FROM quote_items WHERE id=%s",[existing['id']])
        if item['tipo']=='repuesto':
            rid,code,name,cost,price,_mult = _resolve_repuesto_data(item['repuesto_id'],item['codigo'])
            if not rid or not name:
                raise ValidationError(f"El repuesto «{item['descripcion']}» fue desactivado en el catálogo. "
                                      "Quitalo de la carga técnica o pedí que lo reactiven.")
            exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,repuesto_id,repuesto_codigo,costo_u_neto,technical_item_id)
                         VALUES (%s,'repuesto',%s,%s,%s,%s,%s,%s,%s)""",[quote_id,name,quantity,price or 0,rid,code,cost,item['id']])
        else:
            exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,technical_item_id)
                         VALUES (%s,'servicio',%s,%s,0,%s)""",[quote_id,item['descripcion'],quantity,item['id']])
    # Una nueva estimación técnica reemplaza el tiempo sugerido, que el jefe vuelve a revisar.
    suggested, ambiguous = _fixed_price_choice(ingreso_id)
    result = _labor(ingreso_id,quote_id,{'minutos_presupuestados':snapshot['minutos_estimados'],
                                       'precio_final_trabajo_id':suggested})
    if ambiguous and not snapshot['sin_falla']:
        result['requiere_seleccion_precio_final'] = True
        exec_void('UPDATE quotes SET labor_snapshot=%s::jsonb WHERE id=%s',[_json(result),quote_id])
    exec_void("UPDATE quotes SET technical_revision=%s,technical_snapshot=%s::jsonb WHERE id=%s",[snapshot['scope_revision'],_json(snapshot),quote_id])
    _refresh_quote_totals(quote_id)


def submit(ingreso_id,user,expected):
    from .views.quotes_views import _ensure_current_quote, _get_current_quote_row
    from .views.ingresos_views import registrar_ingreso_event
    from .views.preventivos_sync import sync_plan_from_ingreso_fecha_servicio
    with transaction.atomic():
        ingreso = ingreso_data(ingreso_id,user,write=True,lock=True)
        intervention = _ensure(ingreso_id)
        _check_revision(intervention,expected)
        _audit(user,ingreso_id)
        data = detail(ingreso_id,user)
        if not data['diagnostico'].strip() or not data['items']:
            raise ValidationError("Completá el diagnóstico y agregá los trabajos o repuestos.")
        if data['estado_revision']=='alta_pendiente':
            raise ValidationError("Hay solicitudes de alta pendientes de resolver.")
        if not data['sin_falla'] and data['minutos_estimados']<=0:
            raise ValidationError("Ingresá el tiempo estimado de trabajo.")
        # Incluye los artículos que el jefe agregó al aprobar una solicitud de alta.
        remember_equipment(ingreso)
        _ensure_current_quote(ingreso_id)
        current = _get_current_quote_row(ingreso_id,for_update=True)
        quoted_revision = q('SELECT technical_revision FROM quotes WHERE id=%s', [current['id']], one=True)['technical_revision']
        reopened = False
        if current['estado'] == 'pendiente':
            if intervention['submitted_revision'] == intervention['scope_revision'] and quoted_revision == intervention['scope_revision']:
                return detail(ingreso_id, user)
            sync_draft(ingreso_id,current['id'])
        elif current['estado'] in NEW_VERSION_STATES:
            # Un cambio sobre lo ya presupuestado (una ampliación o una alternativa
            # después de un rechazo) necesita una versión nueva que arma el jefe.
            reopened = quoted_revision != intervention['scope_revision']
        elif current['estado'] == 'no_aplica':
            raise ValidationError("La orden está marcada sin presupuesto. Quitá esa marca antes de enviar la carga.")
        else:
            raise ValidationError("El jefe debe abrir una nueva versión del presupuesto para esta orden.")
        # Enviar confirma lo que la migración desde el texto anterior había dejado para revisar.
        exec_void("UPDATE technical_interventions SET submitted_revision=scope_revision,submitted_at=now(),notas_migracion='' WHERE ingreso_id=%s",[ingreso_id])
        # Guardar es preparar el diagnóstico: solo el envío confirmado pasa la orden a
        # diagnosticado, y así llega a Pendientes de presupuesto. Una ampliación también
        # la devuelve ahí aunque ya estuviera presupuestada o en reparación.
        previous = ingreso['estado']
        promoted = previous == 'ingresado' or (reopened and previous in REOPENED_STATES)
        if promoted:
            exec_void("UPDATE ingresos SET estado='diagnosticado',fecha_servicio=COALESCE(fecha_servicio,now()) WHERE id=%s",[ingreso_id])
    if promoted:
        registrar_ingreso_event(ingreso_id,'diagnosticado',de_estado=previous,usuario_id=user.id,
                                comentario='Ampliación enviada a presupuestar' if reopened else 'Carga técnica enviada a presupuestar')
        if previous == 'ingresado':
            result = sync_plan_from_ingreso_fecha_servicio(ingreso_id,user.id)
            if (result or {}).get('status') == 'error':
                logger.warning("preventivo sync returned error status after technical submit: ingreso_id=%s", ingreso_id)
    return detail(ingreso_id,user)


def quote_info(ingreso_id,quote_id):
    if not available():
        return None
    row = q("SELECT technical_revision,labor_snapshot,technical_snapshot,supersedes_quote_id FROM quotes WHERE id=%s",[quote_id],one=True)
    data = q("SELECT scope_revision,submitted_revision,minutos_reales FROM technical_interventions WHERE ingreso_id=%s",[ingreso_id],one=True)
    if not data:
        return None
    for key in ('labor_snapshot','technical_snapshot'):
        row[key] = json_object(row[key])
    row.update(scope_revision=data['scope_revision'],submitted_revision=data['submitted_revision'],minutos_reales=data['minutos_reales'])
    row['requiere_actualizacion'] = row['technical_revision'] != data['scope_revision']
    return row


def validate_issue(ingreso_id,quote_id,expected_revision):
    info = quote_info(ingreso_id,quote_id)
    if info is None:
        return
    ingreso = ingreso_data(ingreso_id)
    # En una orden cerrada la carga técnica ya no cambia: la versión que reemplaza a una
    # anulada se emite con lo que se había presupuestado y el jefe solo corrige importes.
    closed = ingreso['estado'] in CLOSED_STATES
    if info['technical_revision'] != expected_revision:
        raise Conflict("La carga técnica cambió o aún no fue enviada. Revisá la versión vigente antes de emitir.")
    if not closed and (info['requiere_actualizacion'] or info['submitted_revision'] != info['scope_revision']):
        raise Conflict("La carga técnica cambió o aún no fue enviada. Revisá la versión vigente antes de emitir.")
    snapshot = info.get('technical_snapshot') or {}
    if not closed and snapshot.get('diagnostico') != (ingreso['descripcion_problema'] or ''):
        raise Conflict("El diagnóstico cambió después del envío a presupuestar.")
    if not info['labor_snapshot'] or info['labor_snapshot'].get('tarifa_pendiente'):
        raise ValidationError("Falta configurar la tarifa de mano de obra. Revisala antes de emitir.")
    labor = info['labor_snapshot']
    if labor.get('requiere_seleccion_precio_final'):
        raise ValidationError('Hay varios trabajos con precio final. Seleccioná el precio que cubre toda la reparación o revisá el cobro por horas.')
    if labor.get('modo_cobro')=='precio_final':
        totals = q('''SELECT COUNT(*) FILTER (WHERE technical_final_price) AS fixed_count,
            COALESCE(SUM(qty*precio_u),0) AS total,
            COUNT(*) FILTER (WHERE tipo='mano_obra' OR (tipo='repuesto' AND precio_u<>0)) AS extras
            FROM quote_items WHERE quote_id=%s''',[quote_id],one=True)
        if totals['fixed_count']!=1 or totals['extras'] or Decimal(str(totals['total']))!=Decimal(labor['importe']):
            raise ValidationError('El precio final debe incluir todos los repuestos y la mano de obra. Actualizá el cálculo antes de emitir.')
    if q("SELECT id FROM technical_catalog_requests WHERE ingreso_id=%s AND estado='pendiente' LIMIT 1",[ingreso_id],one=True):
        raise ValidationError("Hay solicitudes de alta pendientes.")


def revise_labor(ingreso_id,user,data):
    from .views.quotes_views import _get_current_quote_row,_refresh_quote_totals
    if not can_manage(user):
        raise PermissionDenied("No autorizado para revisar importes.")
    with transaction.atomic():
        # Los importes son comerciales: se pueden corregir aunque la orden esté cerrada,
        # por ejemplo en la versión que reemplaza a un presupuesto aprobado anulado.
        ingreso_data(ingreso_id,user,lock=True)
        current = _get_current_quote_row(ingreso_id,for_update=True)
        if not current or current['estado']!='pendiente':
            raise ValidationError("La revisión de importes requiere un borrador pendiente.")
        _audit(user,ingreso_id)
        _labor(ingreso_id,current['id'],data)
        _refresh_quote_totals(current['id'])


def new_version(ingreso_id,user):
    from .views.quotes_views import _get_current_quote_row,_clone_quote_version
    if not can_manage(user):
        raise PermissionDenied("No autorizado para crear versiones.")
    with transaction.atomic():
        ingreso_data(ingreso_id,user,write=True,lock=True)
        current = _get_current_quote_row(ingreso_id,for_update=True)
        if not current or current['estado'] not in NEW_VERSION_STATES:
            raise ValidationError("La versión actual debe estar emitida, aprobada o rechazada.")
        data = detail(ingreso_id,user)
        if data['submitted_revision'] != data['scope_revision']:
            raise ValidationError("El técnico debe enviar la carga actualizada a presupuestar.")
        quoted_revision = q('SELECT technical_revision FROM quotes WHERE id=%s',[current['id']],one=True)['technical_revision']
        # Sin cambios técnicos, modificar lo emitido o aprobado requiere anularlo primero:
        # la anulación pide el motivo, devuelve el stock y avisa a Cobranzas.
        if current['estado'] != 'rechazado' and quoted_revision == data['scope_revision']:
            raise ValidationError("La carga técnica no cambió desde esta versión. Para modificar un presupuesto emitido "
                                  "o aprobado, primero anulalo.")
        baseline = q("SELECT id FROM quotes WHERE ingreso_id=%s AND estado='aprobado' ORDER BY version_num DESC,id DESC LIMIT 1",[ingreso_id],one=True)
        _audit(user,ingreso_id)
        new_id = _clone_quote_version(current['id'])
        if current['estado'] in {'presupuestado','emitido'}:
            # La versión enviada al cliente y todavía sin respuesta queda reemplazada por la nueva.
            exec_void("UPDATE quotes SET estado='sustituido' WHERE id=%s",[current['id']])
        # Evitar copiar además los mismos artículos como manuales.
        exec_void("DELETE FROM quote_items WHERE quote_id=%s",[new_id])
        exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,repuesto_id,repuesto_codigo,costo_u_neto,technical_item_id,precio_u_fuera_precio_final)
                    SELECT %s,tipo,descripcion,qty,precio_u,repuesto_id,repuesto_codigo,costo_u_neto,technical_item_id,precio_u_fuera_precio_final
                    FROM quote_items WHERE quote_id=%s AND tipo<>'mano_obra' AND NOT technical_final_price""",[new_id,current['id']])
        exec_void("UPDATE quotes SET supersedes_quote_id=%s WHERE id=%s",[baseline['id'] if baseline else None,new_id])
        sync_draft(ingreso_id,new_id)
        exec_void("UPDATE ingresos SET presupuesto_estado='pendiente', resolucion=CASE WHEN resolucion='presupuesto_rechazado' THEN NULL ELSE resolucion END WHERE id=%s",[ingreso_id])
        return new_id


def stock_quantities(quote_id):
    return {row['repuesto_id']:Decimal(str(row['qty'])) for row in (q("""SELECT repuesto_id,SUM(qty) AS qty FROM quote_items
             WHERE quote_id=%s AND tipo='repuesto' AND repuesto_id IS NOT NULL GROUP BY repuesto_id""",[quote_id]) or [])}


def mark_no_fault(ingreso_id,user):
    """Reutiliza el resultado técnico existente, sin pedir cargar dos veces el hallazgo."""
    if available():
        _audit(user,ingreso_id)
        exec_void("""UPDATE technical_interventions SET sin_falla=TRUE,revision=revision+1,
                      scope_revision=scope_revision+1,updated_at=now(),updated_by=%s
                      WHERE ingreso_id=%s AND NOT sin_falla""",[user.id,ingreso_id])


def approval_stock_delta(ingreso_id,quote_id):
    # Solo descuenta la diferencia si la versión reemplazada sigue aprobada: si el rechazo
    # de una ampliación la anuló, sus repuestos ya volvieron al stock.
    current = q("""SELECT c.stock_applied,b.id AS baseline_id FROM quotes c
                   LEFT JOIN quotes b ON b.id=c.supersedes_quote_id AND b.estado='aprobado'
                   WHERE c.id=%s""",[quote_id],one=True)
    if current['stock_applied']:
        return []
    baseline = stock_quantities(current['baseline_id']) if current['baseline_id'] else {}
    final = stock_quantities(quote_id)
    return [dict(repuesto_id=key,qty=final.get(key,Decimal(0))-baseline.get(key,Decimal(0))) for key in sorted(final.keys()|baseline.keys())]


def superseded_approval(quote_id):
    """Versión aprobada que reemplaza una ampliación, mientras siga aprobada."""
    if not available():
        return None
    row = q("""SELECT b.id,COALESCE(b.version_num,1) AS version_num FROM quotes c
               JOIN quotes b ON b.id=c.supersedes_quote_id AND b.estado='aprobado' WHERE c.id=%s""",[quote_id],one=True)
    return row


def copy_quote(source_id, target_id):
    """La versión que reemplaza a una anulada conserva lo presupuestado: horas revisadas,
    bonificación, precio final y la carga técnica de referencia. No se recalcula."""
    exec_void("DELETE FROM quote_items WHERE quote_id=%s",[target_id])
    exec_void("""INSERT INTO quote_items(quote_id,tipo,descripcion,qty,precio_u,repuesto_id,repuesto_codigo,costo_u_neto,
                                         technical_item_id,technical_final_price,precio_u_fuera_precio_final)
                 SELECT %s,tipo,descripcion,qty,precio_u,repuesto_id,repuesto_codigo,costo_u_neto,
                        technical_item_id,technical_final_price,precio_u_fuera_precio_final
                 FROM quote_items WHERE quote_id=%s ORDER BY id""",[target_id,source_id])
    exec_void("""UPDATE quotes t SET technical_revision=s.technical_revision,technical_snapshot=s.technical_snapshot,
                 labor_snapshot=s.labor_snapshot FROM quotes s WHERE s.id=%s AND t.id=%s""",[source_id,target_id])


def performed_work_texts(ingreso_ids, historical=None):
    """Trabajos realizados para documentos, avisos e informes: el texto anterior de la orden,
    si lo tenía, y lo realizado en la carga técnica."""
    historical = historical or {}
    result = {int(key):str(historical.get(key) or '').strip() for key in ingreso_ids}
    if not result or not available():
        return result
    interventions = q("SELECT ingreso_id,observaciones FROM technical_interventions WHERE ingreso_id=ANY(%s::int[])",[list(result)]) or []
    if not interventions:
        return result
    rows = q("""SELECT t.ingreso_id,t.tipo,COALESCE(w.nombre,r.nombre) AS descripcion,
                       t.cantidad_prevista,t.cantidad_realizada,t.observaciones
                  FROM technical_intervention_items t
                  LEFT JOIN technical_work_catalog w ON w.id=t.trabajo_id
                  LEFT JOIN catalogo_repuestos r ON r.id=t.repuesto_id
                 WHERE t.ingreso_id=ANY(%s::int[]) ORDER BY t.id""",[[row['ingreso_id'] for row in interventions]]) or []
    for intervention in interventions:
        key = int(intervention['ingreso_id'])
        snapshot = dict(items=[row for row in rows if int(row['ingreso_id'])==key],observaciones=intervention['observaciones'])
        result[key] = '\n'.join(filter(None,[result[key],work_text(snapshot,actual=True)]))
    return result


def performed_work_text(ingreso_id, historical=''):
    return performed_work_texts([ingreso_id],{int(ingreso_id):historical})[int(ingreso_id)]


def finish_approval(quote_id):
    exec_void("UPDATE quotes SET stock_applied=TRUE WHERE id=%s",[quote_id])
    exec_void("UPDATE quotes SET estado='sustituido' WHERE id=(SELECT supersedes_quote_id FROM quotes WHERE id=%s) AND estado='aprobado'",[quote_id])


def queue_status(ingreso_ids):
    if not ingreso_ids or not available():
        return {}
    rows = q("""SELECT i.ingreso_id,
                CASE WHEN EXISTS (SELECT 1 FROM technical_catalog_requests r WHERE r.ingreso_id=i.ingreso_id AND r.estado='pendiente') THEN 'alta_pendiente'
                     WHEN i.submitted_revision IS DISTINCT FROM i.scope_revision THEN 'en_preparacion'
                     WHEN i.scope_revision IS DISTINCT FROM (SELECT q.technical_revision FROM quotes q WHERE q.ingreso_id=i.ingreso_id ORDER BY q.version_num DESC,q.id DESC LIMIT 1) THEN 'ampliacion_pendiente'
                     ELSE 'listo_revision' END AS estado
          FROM technical_interventions i WHERE i.ingreso_id=ANY(%s::int[])""",[ingreso_ids]) or []
    return {r['ingreso_id']:r['estado'] for r in rows}
