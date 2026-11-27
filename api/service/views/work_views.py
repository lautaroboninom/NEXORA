import datetime as dt
import hashlib
import json
import re
from decimal import Decimal

from django.db import connection, transaction
from django.utils import timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .helpers import (
    _rol,
    _set_audit_user,
    exec_void,
    q,
    require_roles,
    os_label,
)
from ..delivery_orders import BILLABLE_REMITO_TYPES, delivery_source_reference, load_items_by_order
from ..derivations import attach_active_derivations, sql_derivacion_activa


VIEW_ROLES = ["jefe", "admin", "supervisor", "ventas", "jefe_veedor", "jefe_suplente", "tecnico", "recepcion", "cobranzas"]
MANAGE_ROLES = ["jefe", "admin", "supervisor", "jefe_veedor", "jefe_suplente"]
TERMINAL_STATES = ("entregado", "alquilado", "baja", "vendido_pendiente_entrega", "vendido_entregado")
TALLER_LOCATION = "taller"

RULE_UNITS = {"horas", "dias", "dias_habiles", "cantidad", "porcentaje"}
RULE_SEVERITIES = {"info", "warning", "critical"}
OBJECTIVE_SCOPES = {"global", "technician"}
OBJECTIVE_PERIODS = {"daily", "weekly"}
OBJECTIVE_DIRECTIONS = {"gte", "lte"}


def _has_table_column(table_name: str, column_name: str) -> bool:
    try:
        if connection.vendor == "postgresql":
            row = q(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_name=%s
                   AND column_name=%s
                   AND table_schema = ANY(current_schemas(true))
                 LIMIT 1
                """,
                [table_name, column_name],
                one=True,
            )
            return bool(row)
        row = q(
            """
            SELECT 1
              FROM information_schema.columns
             WHERE table_name=%s
               AND column_name=%s
             LIMIT 1
            """,
            [table_name, column_name],
            one=True,
        )
        return bool(row)
    except Exception:
        return False


def _mg_list_select_sql(alias: str = "d") -> str:
    if _has_table_column("devices", "mg_estado"):
        return f"""
                   COALESCE({alias}.mg_estado,'activo') AS mg_estado,
                   (COALESCE({alias}.mg_estado,'activo') = 'inactivo_venta') AS mg_inactivo_venta,
        """
    return """
                   'activo' AS mg_estado,
                   FALSE AS mg_inactivo_venta,
    """

DASHBOARD_ALERTS = {
    "jefe": {
        "wip_critico",
        "sin_tecnico",
        "presupuesto_sin_aprobar",
        "liberado_sin_entregar",
        "derivado_sin_devolucion",
        "preventivo_vencido",
        "preventivo_proximo",
    },
    "tecnico": {"wip_critico", "derivado_sin_devolucion"},
    "recepcion": set(),
    "cobranzas": set(),
    "admin": {
        "liberado_sin_entregar",
        "derivado_sin_devolucion",
        "preventivo_vencido",
        "preventivo_proximo",
    },
}

DASHBOARD_KPIS = {
    "jefe": (
        "en_taller",
        "wip_critico",
        "sin_tecnico",
        "presupuestos_demorados",
        "liberados_en_espera",
        "derivados_en_espera",
        "pedidos_abiertos",
    ),
    "tecnico": ("en_taller", "wip_critico", "derivados_en_espera"),
    "recepcion": (
        "pedidos_pendientes_stock",
        "pedidos_pendientes_armado",
        "pedidos_listos_entrega",
        "remitos_pendientes_facturacion",
    ),
    "admin": (
        "liberados_en_espera",
        "derivados_en_espera",
        "preventivos_vencidos",
        "preventivos_proximos",
        "pedidos_pendientes_stock",
        "pedidos_pendientes_armado",
        "pedidos_listos_entrega",
    ),
    "cobranzas": (
        "remitos_pendientes_facturacion",
        "clientes_pendientes_facturacion",
    ),
}

DEFAULT_ALERT_RULES = {
    "presupuesto_sin_aprobar": {
        "rule_key": "presupuesto_sin_aprobar",
        "label": "Presupuesto emitido sin aprobar",
        "description": "Presupuestos emitidos que llevan demasiados días sin aprobación.",
        "threshold_value": Decimal("7"),
        "threshold_unit": "dias",
        "severity": "critical",
        "enabled": True,
        "email_enabled": True,
    },
    "liberado_sin_entregar": {
        "rule_key": "liberado_sin_entregar",
        "label": "Liberado sin entregar",
        "description": "Equipos liberados que siguen en taller.",
        "threshold_value": Decimal("3"),
        "threshold_unit": "dias",
        "severity": "warning",
        "enabled": True,
        "email_enabled": True,
    },
    "derivado_sin_devolucion": {
        "rule_key": "derivado_sin_devolucion",
        "label": "Derivado con espera",
        "description": "Equipos derivados a proveedor externo sin devolución.",
        "threshold_value": Decimal("7"),
        "threshold_unit": "dias",
        "severity": "warning",
        "enabled": True,
        "email_enabled": True,
    },
    "wip_critico": {
        "rule_key": "wip_critico",
        "label": "Trabajo con espera crítica",
        "description": "Equipos en taller con demasiados días desde el ingreso.",
        "threshold_value": Decimal("16"),
        "threshold_unit": "dias",
        "severity": "critical",
        "enabled": True,
        "email_enabled": True,
    },
    "sin_tecnico": {
        "rule_key": "sin_tecnico",
        "label": "Sin técnico asignado",
        "description": "Equipos en taller que todavía no tienen técnico responsable.",
        "threshold_value": Decimal("1"),
        "threshold_unit": "dias",
        "severity": "warning",
        "enabled": True,
        "email_enabled": False,
    },
    "preventivo_vencido": {
        "rule_key": "preventivo_vencido",
        "label": "Preventivo vencido",
        "description": "Planes de mantenimiento preventivo con fecha vencida.",
        "threshold_value": Decimal("0"),
        "threshold_unit": "dias",
        "severity": "critical",
        "enabled": True,
        "email_enabled": True,
    },
    "preventivo_proximo": {
        "rule_key": "preventivo_proximo",
        "label": "Preventivo próximo",
        "description": "Planes de mantenimiento preventivo próximos a vencer.",
        "threshold_value": Decimal("30"),
        "threshold_unit": "dias",
        "severity": "warning",
        "enabled": True,
        "email_enabled": True,
    },
}

METRIC_LABELS = {
    "entregados": "Entregas",
    "reparados": "Reparaciones terminadas",
    "diagnosticados": "Diagnósticos",
    "presupuestos_emitidos": "Presupuestos emitidos",
    "presupuestos_aprobados": "Presupuestos aprobados",
    "wip_max": "WIP máximo",
}


def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _as_decimal(value, default=0):
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal(str(default))


def _current_user_id(request):
    return (
        getattr(getattr(request, "user", None), "id", None)
        or getattr(request, "user_id", None)
    )


def _normalize_role_value(value):
    return (value or "").strip().lower()


def _dashboard_variant(request):
    role = _normalize_role_value(_rol(request))
    if role in {"jefe", "jefe_veedor"}:
        return "jefe"
    if role in {"supervisor", "ventas"}:
        return "admin"
    if role in {"tecnico", "recepcion", "admin", "cobranzas"}:
        return role
    return "jefe"


def _table_exists(table_name):
    try:
        row = q(
            """
            SELECT 1
              FROM information_schema.tables
             WHERE table_name=%s
               AND table_schema = ANY(current_schemas(true))
             LIMIT 1
            """,
            [table_name],
            one=True,
        )
        return bool(row)
    except Exception:
        return False


def _safe_rows(sql, params=None):
    try:
        return q(sql, params or []) or []
    except Exception:
        try:
            transaction.set_rollback(False)
        except Exception:
            pass
        return []


def _safe_one(sql, params=None):
    try:
        return q(sql, params or [], one=True) or {}
    except Exception:
        try:
            transaction.set_rollback(False)
        except Exception:
            pass
        return {}


def _serialize_rule(row):
    out = dict(row or {})
    out["threshold_value"] = float(_as_decimal(out.get("threshold_value"), 0))
    out["enabled"] = _as_bool(out.get("enabled"), True)
    out["email_enabled"] = _as_bool(out.get("email_enabled"), False)
    return out


def load_alert_rules():
    rules = {key: dict(value) for key, value in DEFAULT_ALERT_RULES.items()}
    if _table_exists("work_alert_rules"):
        rows = _safe_rows(
            """
            SELECT rule_key, label, description, threshold_value, threshold_unit,
                   severity, enabled, email_enabled
              FROM work_alert_rules
             ORDER BY rule_key
            """
        )
        for row in rows:
            key = row.get("rule_key")
            if not key:
                continue
            base = rules.get(key, {"rule_key": key})
            base.update(row)
            rules[key] = base
    ordered = []
    for key in DEFAULT_ALERT_RULES:
        ordered.append(_serialize_rule(rules[key]))
    for key in sorted(k for k in rules if k not in DEFAULT_ALERT_RULES):
        ordered.append(_serialize_rule(rules[key]))
    return ordered


def _rule_map():
    return {row["rule_key"]: row for row in load_alert_rules()}


def _rule_days(rule):
    return int(_as_decimal((rule or {}).get("threshold_value"), 0))


def _scope_filter(request, alias="t", include_unassigned=False):
    role = _rol(request)
    user_id = _current_user_id(request)
    if role == "tecnico" and user_id and not include_unassigned:
        return f" AND {alias}.asignado_a = %s", [user_id]
    return "", []


def _period_bounds(periodo):
    now = timezone.localtime()
    today = now.date()
    if (periodo or "").strip().lower() in {"semana", "weekly", "week"}:
        start_date = today - dt.timedelta(days=today.weekday())
        start = timezone.make_aware(dt.datetime.combine(start_date, dt.time.min))
        end = start + dt.timedelta(days=7)
        return "weekly", start, end
    start = timezone.make_aware(dt.datetime.combine(today, dt.time.min))
    end = start + dt.timedelta(days=1)
    return "daily", start, end


def _percent_for_objective(progress, target, direction):
    progress = float(progress or 0)
    target = float(target or 0)
    if target <= 0:
        return 100 if (progress <= 0 if direction == "lte" else progress > 0) else 0
    if direction == "lte":
        if progress <= target:
            return 100
        return max(0, min(100, round((target / max(progress, 1)) * 100)))
    return max(0, min(100, round((progress / target) * 100)))


def _objective_status(progress, target, direction):
    progress = float(progress or 0)
    target = float(target or 0)
    if direction == "lte":
        return "cumplido" if progress <= target else "en_riesgo"
    return "cumplido" if progress >= target else "en_progreso"


def _objective_scope_sql(obj, alias="t"):
    if (obj.get("scope_type") or "") == "technician" and obj.get("technician_id"):
        return f" AND {alias}.asignado_a = %s", [obj.get("technician_id")]
    return "", []


def _metric_progress(metric_key, start, end, obj):
    scope_sql, scope_params = _objective_scope_sql(obj, "t")
    if metric_key == "entregados":
        row = _safe_one(
            f"""
            SELECT COUNT(*) AS total
              FROM ingresos t
             WHERE t.fecha_entrega >= %s
               AND t.fecha_entrega < %s
               {scope_sql}
            """,
            [start, end, *scope_params],
        )
        return int(row.get("total") or 0)

    if metric_key == "reparados":
        row = _safe_one(
            f"""
            SELECT COUNT(DISTINCT ev.ingreso_id) AS total
              FROM ingreso_events ev
              JOIN ingresos t ON t.id = ev.ingreso_id
             WHERE ev.ts >= %s
               AND ev.ts < %s
               AND ev.a_estado IN ('reparado','controlado_sin_defecto','no_se_repara','liberado')
               {scope_sql}
            """,
            [start, end, *scope_params],
        )
        return int(row.get("total") or 0)

    if metric_key == "diagnosticados":
        row = _safe_one(
            f"""
            SELECT COUNT(DISTINCT t.id) AS total
              FROM ingresos t
              LEFT JOIN ingreso_events ev
                ON ev.ingreso_id = t.id
               AND ev.a_estado = 'diagnosticado'
             WHERE (
                    (t.fecha_servicio >= %s AND t.fecha_servicio < %s)
                    OR (ev.ts >= %s AND ev.ts < %s)
                   )
               {scope_sql}
            """,
            [start, end, start, end, *scope_params],
        )
        return int(row.get("total") or 0)

    if metric_key == "presupuestos_emitidos":
        row = _safe_one(
            f"""
            SELECT COUNT(*) AS total
              FROM quotes qu
              JOIN ingresos t ON t.id = qu.ingreso_id
             WHERE qu.fecha_emitido >= %s
               AND qu.fecha_emitido < %s
               {scope_sql}
            """,
            [start, end, *scope_params],
        )
        return int(row.get("total") or 0)

    if metric_key == "presupuestos_aprobados":
        row = _safe_one(
            f"""
            SELECT COUNT(*) AS total
              FROM quotes qu
              JOIN ingresos t ON t.id = qu.ingreso_id
             WHERE qu.fecha_aprobado >= %s
               AND qu.fecha_aprobado < %s
               {scope_sql}
            """,
            [start, end, *scope_params],
        )
        return int(row.get("total") or 0)

    if metric_key == "wip_max":
        row = _safe_one(
            f"""
            SELECT COUNT(*) AS total
              FROM ingresos t
              LEFT JOIN locations loc ON loc.id = t.ubicacion_id
             WHERE LOWER(COALESCE(loc.nombre,'')) = LOWER(%s)
               AND t.estado NOT IN ('liberado','entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
               {scope_sql}
            """,
            [TALLER_LOCATION, *scope_params],
        )
        return int(row.get("total") or 0)

    return 0


def _fetch_objectives(period_type, request=None):
    if not _table_exists("work_objectives"):
        return []
    role = _normalize_role_value(_rol(request)) if request is not None else "jefe"
    user_id = _current_user_id(request) if request is not None else None
    if role in {"admin", "supervisor", "ventas", "recepcion", "cobranzas"}:
        return []
    where = [
        "wo.active = TRUE",
        "wo.period_type = %s",
        "wo.valid_from <= CURRENT_DATE",
        "(wo.valid_to IS NULL OR wo.valid_to >= CURRENT_DATE)",
    ]
    params = [period_type]
    if role == "tecnico" and user_id:
        where.append("wo.scope_type = 'technician'")
        where.append("wo.technician_id = %s")
        params.append(user_id)
    rows = _safe_rows(
        f"""
        SELECT wo.id, wo.scope_type, wo.technician_id, COALESCE(u.nombre,'') AS technician_name,
               wo.period_type, wo.metric_key, wo.label, wo.target_value, wo.direction,
               wo.valid_from, wo.valid_to, wo.active
          FROM work_objectives wo
          LEFT JOIN users u ON u.id = wo.technician_id
         WHERE {" AND ".join(where)}
         ORDER BY wo.scope_type, COALESCE(u.nombre,''), wo.metric_key, wo.id
        """,
        params,
    )
    return rows


def build_objectives(periodo="hoy", request=None):
    period_type, start, end = _period_bounds(periodo)
    items = []
    for obj in _fetch_objectives(period_type, request=request):
        progress = _metric_progress(obj.get("metric_key"), start, end, obj)
        target = _as_decimal(obj.get("target_value"), 0)
        direction = obj.get("direction") or "gte"
        items.append(
            {
                "id": obj.get("id"),
                "scope_type": obj.get("scope_type"),
                "technician_id": obj.get("technician_id"),
                "technician_name": obj.get("technician_name") or "",
                "period_type": obj.get("period_type"),
                "metric_key": obj.get("metric_key"),
                "label": obj.get("label") or METRIC_LABELS.get(obj.get("metric_key"), obj.get("metric_key")),
                "target_value": float(target),
                "direction": direction,
                "valid_from": obj.get("valid_from"),
                "valid_to": obj.get("valid_to"),
                "active": _as_bool(obj.get("active"), True),
                "progress": progress,
                "percent": _percent_for_objective(progress, target, direction),
                "status": _objective_status(progress, target, direction),
            }
        )
    return {
        "periodo": "semana" if period_type == "weekly" else "hoy",
        "period_type": period_type,
        "start": start,
        "end": end,
        "items": items,
    }


COMMON_INGRESO_SELECT = """
    t.id AS ingreso_id,
    t.id,
    t.estado::text AS estado,
    t.presupuesto_estado::text AS presupuesto_estado,
    t.motivo::text AS motivo,
    c.razon_social,
    c.razon_social AS cliente,
    d.numero_serie,
    COALESCE(d.numero_interno,'') AS numero_interno,
    COALESCE(b.nombre,'') AS marca,
    COALESCE(m.nombre,'') AS modelo,
    COALESCE(m.tipo_equipo,'') AS tipo_equipo,
    COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante,
    t.fecha_ingreso,
    t.fecha_creacion,
    t.asignado_a,
    COALESCE(u.nombre,'') AS tecnico,
    COALESCE(loc.nombre,'') AS ubicacion_nombre,
    GREATEST(0, (CURRENT_DATE - CAST(COALESCE(t.fecha_ingreso, t.fecha_creacion) AS DATE)))::int AS dias_espera
"""


COMMON_INGRESO_JOINS = """
    FROM ingresos t
    JOIN devices d ON d.id = t.device_id
    JOIN customers c ON c.id = d.customer_id
    LEFT JOIN marcas b ON b.id = d.marca_id
    LEFT JOIN models m ON m.id = d.model_id
    LEFT JOIN users u ON u.id = t.asignado_a
    LEFT JOIN locations loc ON loc.id = t.ubicacion_id
"""


def _common_ingreso_select():
    """Columnas de las filas de ingreso del tablero, con el dueño real.

    Sin `propietario_nombre` la columna Cliente de Prioridades decía "Particular" y no de
    quién era el equipo; sin `cliente_original_nombre`, mostraba MG BIO en vez del cliente
    con el que entró. Es el mismo helper de los listados de ingresos.
    """
    from .ingresos_views import _owner_list_select_sql

    return f"{_owner_list_select_sql()}{COMMON_INGRESO_SELECT}"


def _format_ingreso_item(row, alert_key=None, next_action=None):
    item = dict(row or {})
    ingreso_id = item.get("ingreso_id") or item.get("id")
    item["id"] = ingreso_id
    item["ingreso_id"] = ingreso_id
    item["os"] = os_label(ingreso_id)
    item["href"] = f"/ingresos/{ingreso_id}" if ingreso_id else ""
    item["alert_key"] = alert_key or ""
    item["next_action"] = next_action or item.get("next_action") or ""
    return item


def _alert_payload(key, title, description, severity, rows, href, next_action):
    items = [_format_ingreso_item(row, key, next_action) for row in rows[:8]]
    return {
        "key": key,
        "title": title,
        "description": description,
        "severity": severity,
        "count": len(rows),
        "href": href,
        "items": items,
    }


def _filter_snoozed(request, key, rows, ref_field="ingreso_id"):
    user_id = _current_user_id(request)
    if not user_id or not _table_exists("work_alert_snoozes"):
        return rows
    refs = [
        str(row.get(ref_field) or row.get("id") or "")
        for row in rows
        if row.get(ref_field) or row.get("id")
    ]
    if not refs:
        return rows
    hidden = _safe_rows(
        """
        SELECT alert_ref
          FROM work_alert_snoozes
         WHERE user_id = %s
           AND alert_key = %s
           AND snoozed_until > CURRENT_TIMESTAMP
           AND alert_ref = ANY(%s)
        """,
        [user_id, key, refs],
    )
    hidden_refs = {str(row.get("alert_ref")) for row in hidden}
    if not hidden_refs:
        return rows
    return [
        row for row in rows
        if str(row.get(ref_field) or row.get("id") or "") not in hidden_refs
    ]


def _alert_rows_sin_tecnico(request, rule):
    days = _rule_days(rule)
    return _safe_rows(
        f"""
        SELECT {_common_ingreso_select()}
        {COMMON_INGRESO_JOINS}
         WHERE LOWER(COALESCE(loc.nombre,'')) = LOWER(%s)
           AND t.estado NOT IN ('liberado','entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
           AND t.asignado_a IS NULL
           AND CAST(COALESCE(t.fecha_ingreso, t.fecha_creacion) AS DATE) <= CURRENT_DATE - %s::int
         ORDER BY dias_espera DESC, t.id ASC
        """,
        [TALLER_LOCATION, days],
    )


def _alert_rows_wip_critico(request, rule):
    scope_sql, scope_params = _scope_filter(request, "t")
    days = _rule_days(rule)
    return _safe_rows(
        f"""
        SELECT {_common_ingreso_select()}
        {COMMON_INGRESO_JOINS}
         WHERE LOWER(COALESCE(loc.nombre,'')) = LOWER(%s)
           AND t.estado NOT IN ('liberado','entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
           AND NOT EXISTS (
                 SELECT 1
                   FROM equipos_derivados active_ed
                  WHERE active_ed.ingreso_id = t.id
                    AND active_ed.fecha_entrega IS NULL
                    AND active_ed.estado IN ('derivado','en_servicio')
               )
           AND CAST(COALESCE(t.fecha_ingreso, t.fecha_creacion) AS DATE) <= CURRENT_DATE - %s::int
           {scope_sql}
         ORDER BY dias_espera DESC, t.id ASC
        """,
        [TALLER_LOCATION, days, *scope_params],
    )


def _alert_rows_presupuesto(request, rule):
    scope_sql, scope_params = _scope_filter(request, "t")
    days = _rule_days(rule)
    return _safe_rows(
        f"""
        SELECT {_common_ingreso_select()},
               q.fecha_emitido AS presupuesto_fecha_emision,
               COALESCE(q.total, 0) AS presupuesto_total,
               COALESCE(q.moneda, 'ARS') AS presupuesto_moneda,
               GREATEST(0, (CURRENT_DATE - CAST(COALESCE(q.fecha_emitido, t.fecha_servicio, t.fecha_ingreso, t.fecha_creacion) AS DATE)))::int AS dias_presupuesto
        {COMMON_INGRESO_JOINS}
        JOIN quotes q ON q.id = (
          SELECT q2.id FROM quotes q2
           WHERE q2.ingreso_id = t.id
           ORDER BY COALESCE(q2.version_num, 1) DESC, q2.id DESC
           LIMIT 1
        )
         -- Taller o derivado: derivar no cambia la ubicación, pero si al equipo derivado lo
         -- movieron a otra, el presupuesto demorado igual tiene que avisar.
         WHERE (LOWER(COALESCE(loc.nombre,'')) = LOWER(%s) OR {sql_derivacion_activa('t')})
           AND t.estado NOT IN ('liberado','entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
           AND (
                q.estado::text IN ('emitido','enviado','presupuestado')
                OR t.presupuesto_estado = 'presupuestado'
               )
           AND CAST(COALESCE(q.fecha_emitido, t.fecha_servicio, t.fecha_ingreso, t.fecha_creacion) AS DATE) <= CURRENT_DATE - %s::int
           {scope_sql}
         ORDER BY dias_presupuesto DESC, t.id ASC
        """,
        [TALLER_LOCATION, days, *scope_params],
    )


def _alert_rows_liberado(request, rule):
    scope_sql, scope_params = _scope_filter(request, "t")
    days = _rule_days(rule)
    return _safe_rows(
        f"""
        SELECT {_common_ingreso_select()},
               ev.fecha_liberacion,
               GREATEST(0, (CURRENT_DATE - CAST(COALESCE(ev.fecha_liberacion, t.fecha_ingreso, t.fecha_creacion) AS DATE)))::int AS dias_liberado
        {COMMON_INGRESO_JOINS}
        LEFT JOIN (
          SELECT ingreso_id, MAX(ts) AS fecha_liberacion
            FROM ingreso_events
           WHERE a_estado = 'liberado'
           GROUP BY ingreso_id
        ) ev ON ev.ingreso_id = t.id
         WHERE LOWER(COALESCE(loc.nombre,'')) = LOWER(%s)
           AND t.estado IN ('liberado','vendido_pendiente_entrega')
           AND CAST(COALESCE(ev.fecha_liberacion, t.fecha_ingreso, t.fecha_creacion) AS DATE) <= CURRENT_DATE - %s::int
           {scope_sql}
         ORDER BY dias_liberado DESC, t.id ASC
        """,
        [TALLER_LOCATION, days, *scope_params],
    )


def _alert_rows_derivado(request, rule):
    scope_sql, scope_params = _scope_filter(request, "t")
    days = _rule_days(rule)
    return _safe_rows(
        f"""
        SELECT {_common_ingreso_select()},
               ed.id AS derivacion_id,
               pe.nombre AS proveedor,
               ed.fecha_deriv,
               GREATEST(0, (CURRENT_DATE - ed.fecha_deriv))::int AS dias_derivado
        {COMMON_INGRESO_JOINS}
        JOIN equipos_derivados ed ON ed.ingreso_id = t.id
        LEFT JOIN proveedores_externos pe ON pe.id = ed.proveedor_id
         WHERE ed.estado IN ('derivado','en_servicio')
           AND ed.fecha_entrega IS NULL
           AND ed.fecha_deriv <= CURRENT_DATE - %s::int
           {scope_sql}
         ORDER BY dias_derivado DESC, ed.fecha_deriv ASC, ed.id ASC
        """,
        [days, *scope_params],
    )


def _preventivo_rows(rule, vencidos=True):
    if not _table_exists("preventivo_planes"):
        return []
    return _safe_rows(
        """
        SELECT p.id AS preventivo_plan_id,
               p.scope_type::text AS scope_type,
               p.device_id,
               p.customer_id,
               obligation.proxima_revision_fecha,
               obligation.nombre AS obligacion,
               obligation.repuesto_id AS preventivo_repuesto_id,
               GREATEST(0, (CURRENT_DATE - obligation.proxima_revision_fecha))::int AS dias_vencido,
               GREATEST(0, (obligation.proxima_revision_fecha - CURRENT_DATE))::int AS dias_restantes,
               COALESCE(c.razon_social, cd.razon_social, '') AS cliente,
               COALESCE(d.numero_serie,'') AS numero_serie,
               COALESCE(d.numero_interno,'') AS numero_interno,
               COALESCE(b.nombre,'') AS marca,
               COALESCE(m.nombre,'') AS modelo,
               COALESCE(m.tipo_equipo,'') AS tipo_equipo,
               COALESCE(NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante
          FROM preventivo_planes p
          LEFT JOIN devices d ON d.id = p.device_id
          LEFT JOIN customers cd ON cd.id = d.customer_id
          LEFT JOIN customers c ON c.id = p.customer_id
          LEFT JOIN marcas b ON b.id = d.marca_id
          LEFT JOIN models m ON m.id = d.model_id
          JOIN LATERAL (
            SELECT candidates.proxima_revision_fecha, candidates.nombre, candidates.repuesto_id
              FROM (
                SELECT p.proxima_revision_fecha, 'Control general'::text AS nombre, NULL::integer AS repuesto_id
                 WHERE p.proxima_revision_fecha IS NOT NULL
                UNION ALL
                SELECT pr.proxima_revision_fecha, COALESCE(pr.nombre_repuesto, 'Repuesto'), pr.id
                  FROM preventivo_plan_repuestos pr
                 WHERE pr.plan_id = p.id AND pr.activa = TRUE
                   AND pr.proxima_revision_fecha IS NOT NULL
              ) candidates
             ORDER BY candidates.proxima_revision_fecha, candidates.repuesto_id NULLS FIRST
             LIMIT 1
          ) obligation ON TRUE
         WHERE p.activa = TRUE
           AND (
             (CAST(%s AS boolean) AND obligation.proxima_revision_fecha < CURRENT_DATE)
             OR
             (NOT CAST(%s AS boolean)
              AND obligation.proxima_revision_fecha >= CURRENT_DATE
              AND obligation.proxima_revision_fecha <= CURRENT_DATE +
                GREATEST(0, COALESCE((
                  SELECT pr.aviso_anticipacion_dias
                    FROM preventivo_plan_repuestos pr
                   WHERE pr.id = obligation.repuesto_id
                ), p.aviso_anticipacion_dias))::int)
           )
         ORDER BY obligation.proxima_revision_fecha ASC, p.id ASC
        """,
        [bool(vencidos), bool(vencidos)],
    )


def _preventivo_alert_payload(key, rule, rows, vencidos=True):
    items = []
    for row in rows[:8]:
        plan_id = row.get("preventivo_plan_id")
        items.append(
            {
                **row,
                "id": plan_id,
                "alert_key": key,
                "href": (
                    f"/equipos?tab=preventivos&device_id={row['device_id']}"
                    if row.get("device_id")
                    else f"/equipos?tab=instituciones&institucion_id={row['customer_id']}"
                    if row.get("customer_id")
                    else "/equipos?tab=preventivos"
                ),
                "next_action": "Programar revisión preventiva" if vencidos else "Planificar revisión preventiva",
            }
        )
    return {
        "key": key,
        "title": rule.get("label"),
        "description": rule.get("description"),
        "severity": rule.get("severity"),
        "count": len(rows),
        "href": items[0]["href"] if items else "/equipos?tab=preventivos",
        "items": items,
    }


def _active_work_count(request):
    scope_sql, scope_params = _scope_filter(request, "t")
    row = _safe_one(
        f"""
        SELECT COUNT(*) AS total
          FROM ingresos t
          LEFT JOIN locations loc ON loc.id = t.ubicacion_id
         WHERE LOWER(COALESCE(loc.nombre,'')) = LOWER(%s)
           AND t.estado NOT IN ('liberado','entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
           AND NOT EXISTS (
                 SELECT 1
                   FROM equipos_derivados active_ed
                  WHERE active_ed.ingreso_id = t.id
                    AND active_ed.fecha_entrega IS NULL
                    AND active_ed.estado IN ('derivado','en_servicio')
               )
           {scope_sql}
        """,
        [TALLER_LOCATION, *scope_params],
    )
    return int(row.get("total") or 0)


DELIVERY_OPEN_STATUSES = (
    "pendiente_stock",
    "pendiente_armado",
    "armado_pendiente_entrega",
)


def _delivery_pending_billing_sql(alias=""):
    prefix = f"{alias}." if alias else "delivery_orders."
    event_order_id = f"{prefix}id"
    billable_types = ", ".join("'" + tipo.replace("'", "''") + "'" for tipo in sorted(BILLABLE_REMITO_TYPES))
    if not billable_types:
        billable_types = "''"
    remito_set_complete = ""
    link_columns = ("id", "order_id", "remito_group_id", "batch_id", "sequence", "expected_count", "created_at")
    if (
        _table_exists("delivery_order_remito_links")
        and all(_has_table_column("delivery_order_remito_links", column) for column in link_columns)
        and _table_exists("bejerman_remito_groups")
        and _has_table_column("bejerman_remito_groups", "status")
    ):
        remito_set_complete = f"""
        AND (
          NOT EXISTS (
            SELECT 1
              FROM delivery_order_remito_links any_link
             WHERE any_link.order_id = {event_order_id}
          )
          OR EXISTS (
            SELECT 1
              FROM delivery_order_remito_links active_link
              JOIN bejerman_remito_groups active_group
                ON active_group.id = active_link.remito_group_id
             WHERE active_link.order_id = {event_order_id}
               AND active_link.batch_id = (
                 SELECT latest_link.batch_id
                   FROM delivery_order_remito_links latest_link
                  WHERE latest_link.order_id = {event_order_id}
                  ORDER BY latest_link.created_at DESC,
                           latest_link.batch_id DESC,
                           latest_link.sequence DESC,
                           latest_link.id DESC
                  LIMIT 1
               )
             GROUP BY active_link.batch_id
            HAVING COUNT(DISTINCT active_link.sequence) FILTER (
                     WHERE active_group.status IN ('generated', 'reconciled')
                   ) >= MAX(active_link.expected_count)
               AND BOOL_AND(active_group.status IN ('generated', 'reconciled'))
          )
        )
        """
    return f"""
        NULLIF(BTRIM(COALESCE({prefix}remito_number, '')), '') IS NOT NULL
        {remito_set_complete}
        AND NULLIF(BTRIM(COALESCE({prefix}invoice_number, '')), '') IS NULL
        AND {prefix}status NOT IN ('facturado', 'cancelado', 'entregado_no_facturable')
        AND NOT EXISTS (
          SELECT 1
            FROM delivery_order_events e
           WHERE e.order_id = {event_order_id}
             AND e.event_type = 'delivery_order_not_billable'
        )
        AND (
          EXISTS (
            SELECT 1
              FROM bejerman_remito_groups g
             WHERE g.id = {prefix}bejerman_remito_group_id
               AND COALESCE(g.response_summary ->> 'billingRequired', '') = 'true'
          )
          OR UPPER(SPLIT_PART(BTRIM(COALESCE({prefix}remito_number, '')), ' ', 1)) IN ({billable_types})
        )
    """


def _empty_delivery_counts():
    return {
        "pendiente_stock": 0,
        "pendiente_armado": 0,
        "armado_pendiente_entrega": 0,
        "entregado_pendiente_facturacion": 0,
        "entregado_no_facturable": 0,
        "facturado": 0,
        "cancelado": 0,
        "active": 0,
    }


def _delivery_order_counts():
    counts = _empty_delivery_counts()
    if not _table_exists("delivery_orders"):
        return counts
    rows = _safe_rows(
        """
        SELECT status, COUNT(*) AS total
          FROM delivery_orders
         GROUP BY status
        """
    )
    for row in rows:
        status = row.get("status")
        if status:
            counts[status] = int(row.get("total") or 0)
    open_condition = _delivery_not_imported_delivered_sql()
    for status in DELIVERY_OPEN_STATUSES:
        row = _safe_one(
            f"""
            SELECT COUNT(*) AS total
              FROM delivery_orders
             WHERE status = %s
               AND {open_condition}
            """,
            [status],
        )
        counts[status] = int(row.get("total") or 0)
    row = _safe_one(
        f"""
        SELECT COUNT(*) AS total
          FROM delivery_orders
         WHERE {_delivery_pending_billing_sql()}
        """
    )
    counts["entregado_pendiente_facturacion"] = int(row.get("total") or 0)
    counts["active"] = sum(int(counts.get(status) or 0) for status in DELIVERY_OPEN_STATUSES)
    return counts


def _delivery_not_imported_delivered_sql(alias=""):
    if not _has_table_column("delivery_orders", "imported_delivered_flag"):
        return "1 = 1"
    column = f"{alias}.imported_delivered_flag" if alias else "imported_delivered_flag"
    if connection.vendor == "postgresql":
        return f"COALESCE({column}, FALSE) = FALSE"
    return f"COALESCE({column}, 0) = 0"


def _pending_billing_customer_count():
    if not _table_exists("delivery_orders"):
        return 0
    # Los particulares no tienen código Bejerman y comparten la misma fila de `customers`, asi que
    # agrupar por customer_id los contaba a todos como un unico cliente. El documento del propietario
    # es lo que distingue a una persona de otra.
    has_owner = (
        _has_table_column("delivery_orders", "ingreso_id")
        and _has_table_column("ingresos", "propietario_doc")
        and connection.vendor == "postgresql"
    )
    owner_join = "LEFT JOIN ingresos i ON i.id = o.ingreso_id" if has_owner else ""
    owner_ref = (
        "NULLIF(regexp_replace(COALESCE(i.propietario_doc, ''), '[^0-9]', '', 'g'), ''),"
        if has_owner
        else ""
    )
    customer_ref = f"""COALESCE(
                         NULLIF(o.bejerman_customer_code, ''),
                         {owner_ref}
                         CAST(o.customer_id AS TEXT),
                         NULLIF(o.customer_name, ''),
                         o.id
                       )"""
    row = _safe_one(
        f"""
        SELECT COUNT(*) AS total
          FROM (
                SELECT {customer_ref} AS customer_ref
                  FROM delivery_orders o
                  {owner_join}
                 WHERE {_delivery_pending_billing_sql("o")}
                 GROUP BY {customer_ref}
               ) pending_customers
        """
    )
    return int(row.get("total") or 0)


def _format_delivery_order(row):
    return {
        "id": row.get("id"),
        "orderNumber": row.get("order_number") or "",
        "customerName": row.get("customer_name") or "",
        "bejermanCustomerCode": row.get("bejerman_customer_code") or "",
        "deliveryType": row.get("delivery_type") or "",
        "status": row.get("status") or "",
        "priority": row.get("priority") or "",
        "orderDate": row.get("order_date"),
        "sellerName": row.get("seller_name") or "",
        "sellerCode": row.get("seller_code") or "",
        "operationCompanyLabel": row.get("operation_company_label") or "",
        "rawPedido": row.get("raw_pedido") or "",
        "commercialTerms": row.get("commercial_terms") or "",
        "commercialPrice": row.get("commercial_price") or "",
        "commercialExchangeRate": row.get("commercial_exchange_rate") or "",
        "commercialCondition": row.get("commercial_condition") or "",
        "commercialDeadline": row.get("commercial_deadline") or "",
        "equipmentModel": row.get("equipment_model") or "",
        "equipmentSerial": row.get("equipment_serial") or "",
        "equipmentInternalNumber": row.get("equipment_internal_number") or "",
        "sourceSystem": row.get("source_system") or "",
        "sourceExternalId": row.get("source_external_id") or "",
        "sourceReference": delivery_source_reference(row.get("source_reference"), row.get("delivery_type"), row.get("ingreso_id")),
        "sourceSheet": row.get("source_sheet") or "",
        "sourceRow": row.get("source_row"),
        "sourceColor": row.get("source_color") or "",
        "remitoNumber": row.get("remito_number") or "",
        "remitoLocation": row.get("remito_location") or "",
        "invoiceNumber": row.get("invoice_number") or "",
        "items": row.get("items") or [],
        "href": "/administracion/ordenes-entrega",
    }


def _delivery_statuses_for_variant(variant):
    if variant == "cobranzas":
        return ()
    if variant == "admin":
        return DELIVERY_OPEN_STATUSES
    if variant in {"jefe", "recepcion"}:
        return DELIVERY_OPEN_STATUSES
    return ()


def _delivery_order_items(variant, limit=8):
    if not _table_exists("delivery_orders"):
        return []
    pending_billing_only = variant == "cobranzas"
    statuses = _delivery_statuses_for_variant(variant)
    if not statuses and not pending_billing_only:
        return []
    placeholders = ",".join(["%s"] * len(statuses)) if statuses else ""
    open_only_condition = ""
    if set(statuses).issubset(set(DELIVERY_OPEN_STATUSES)):
        open_only_condition = f"AND {_delivery_not_imported_delivered_sql()}"
    where_sql = (
        _delivery_pending_billing_sql("o")
        if pending_billing_only
        else f"o.status IN ({placeholders}) {open_only_condition}"
    )
    params = [] if pending_billing_only else [*statuses]

    def order_column(name, default="''"):
        return name if _has_table_column("delivery_orders", name) else f"{default} AS {name}"

    rows = _safe_rows(
        f"""
        SELECT id, order_number, customer_name, bejerman_customer_code, delivery_type, status, priority,
               {order_column("ingreso_id", "NULL")},
               order_date, {order_column("seller_name")}, {order_column("seller_code")},
               {order_column("operation_company_label")}, {order_column("raw_pedido")},
               {order_column("commercial_terms")}, {order_column("commercial_price")},
               {order_column("commercial_exchange_rate")}, {order_column("commercial_condition")},
               {order_column("commercial_deadline")},
               equipment_model, equipment_serial, equipment_internal_number,
               {order_column("source_system")}, {order_column("source_external_id")},
               {order_column("source_reference")}, {order_column("source_sheet")},
               {order_column("source_row", "NULL")}, {order_column("source_color")},
               remito_number, remito_location, invoice_number, created_at
          FROM delivery_orders o
         WHERE {where_sql}
         ORDER BY
           CASE priority WHEN 'urgente' THEN 0 ELSE 1 END,
           order_date DESC,
           created_at DESC
         LIMIT %s
        """,
        [*params, limit],
    )
    items_by_order = load_items_by_order([row["id"] for row in rows]) if _table_exists("delivery_order_items") else {}
    for row in rows:
        row["items"] = items_by_order.get(row["id"], [])
    return [_format_delivery_order(row) for row in rows]


def _build_delivery_summary(variant):
    return {
        "counts": _delivery_order_counts(),
        "items": _delivery_order_items(variant),
    }


def _build_kpis(request, raw):
    delivery_counts = raw.get("delivery_counts") or {}
    all_kpis = {
        "en_taller": {"key": "en_taller", "label": "En taller", "value": _active_work_count(request), "severity": "info"},
        "wip_critico": {"key": "wip_critico", "label": "WIP crítico", "value": len(raw.get("wip_critico") or []), "severity": "critical"},
        "sin_tecnico": {"key": "sin_tecnico", "label": "Sin técnico", "value": len(raw.get("sin_tecnico") or []), "severity": "warning"},
        "presupuestos_demorados": {"key": "presupuestos_demorados", "label": "Presupuestos demorados", "value": len(raw.get("presupuesto_sin_aprobar") or []), "severity": "critical"},
        "liberados_en_espera": {"key": "liberados_en_espera", "label": "Liberados en espera", "value": len(raw.get("liberado_sin_entregar") or []), "severity": "warning"},
        "derivados_en_espera": {"key": "derivados_en_espera", "label": "Derivados en espera", "value": len(raw.get("derivado_sin_devolucion") or []), "severity": "warning"},
        "preventivos_vencidos": {"key": "preventivos_vencidos", "label": "Preventivos vencidos", "value": len(raw.get("preventivo_vencido") or []), "severity": "critical"},
        "preventivos_proximos": {"key": "preventivos_proximos", "label": "Preventivos próximos", "value": len(raw.get("preventivo_proximo") or []), "severity": "warning"},
        "pedidos_abiertos": {"key": "pedidos_abiertos", "label": "Pedidos sin entregar", "value": int(delivery_counts.get("active") or 0), "severity": "info"},
        "pedidos_pendientes_stock": {"key": "pedidos_pendientes_stock", "label": "Pendientes de stock", "value": int(delivery_counts.get("pendiente_stock") or 0), "severity": "warning"},
        "pedidos_pendientes_armado": {"key": "pedidos_pendientes_armado", "label": "Pedidos a armar", "value": int(delivery_counts.get("pendiente_armado") or 0), "severity": "warning"},
        "pedidos_listos_entrega": {"key": "pedidos_listos_entrega", "label": "Listos para entrega", "value": int(delivery_counts.get("armado_pendiente_entrega") or 0), "severity": "info"},
        "remitos_pendientes_facturacion": {"key": "remitos_pendientes_facturacion", "label": "Remitos a facturar", "value": int(delivery_counts.get("entregado_pendiente_facturacion") or 0), "severity": "warning"},
        "clientes_pendientes_facturacion": {"key": "clientes_pendientes_facturacion", "label": "Clientes a facturar", "value": _pending_billing_customer_count(), "severity": "info"},
        "pedidos_facturados": {"key": "pedidos_facturados", "label": "Pedidos facturados", "value": int(delivery_counts.get("facturado") or 0), "severity": "info"},
    }
    variant = _dashboard_variant(request)
    return [all_kpis[key] for key in DASHBOARD_KPIS.get(variant, DASHBOARD_KPIS["jefe"]) if key in all_kpis]


def _build_alerts(request):
    rules = _rule_map()
    variant = _dashboard_variant(request)
    allowed = DASHBOARD_ALERTS.get(variant, DASHBOARD_ALERTS["jefe"])
    alerts = []
    raw = {}

    rule = rules.get("wip_critico")
    if "wip_critico" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "wip_critico", _alert_rows_wip_critico(request, rule))
        raw["wip_critico"] = rows
        if rows:
            alerts.append(_alert_payload("wip_critico", rule["label"], rule["description"], rule["severity"], rows, "/pendientes", "Revisar avance y próxima acción"))

    rule = rules.get("sin_tecnico")
    if "sin_tecnico" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "sin_tecnico", _alert_rows_sin_tecnico(request, rule))
        raw["sin_tecnico"] = rows
        if rows:
            alerts.append(_alert_payload("sin_tecnico", rule["label"], rule["description"], rule["severity"], rows, "/pendientes-por-tecnico?tecnico_id=sin_asignar", "Asignar técnico"))

    rule = rules.get("presupuesto_sin_aprobar")
    if "presupuesto_sin_aprobar" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "presupuesto_sin_aprobar", _alert_rows_presupuesto(request, rule))
        raw["presupuesto_sin_aprobar"] = rows
        if rows:
            alerts.append(_alert_payload("presupuesto_sin_aprobar", rule["label"], rule["description"], rule["severity"], rows, "/presupuestados", "Llamar al cliente o cerrar decisión"))

    rule = rules.get("liberado_sin_entregar")
    if "liberado_sin_entregar" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "liberado_sin_entregar", _alert_rows_liberado(request, rule))
        raw["liberado_sin_entregar"] = rows
        if rows:
            alerts.append(_alert_payload("liberado_sin_entregar", rule["label"], rule["description"], rule["severity"], rows, "/listos", "Coordinar entrega"))

    rule = rules.get("derivado_sin_devolucion")
    if "derivado_sin_devolucion" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "derivado_sin_devolucion", _alert_rows_derivado(request, rule))
        raw["derivado_sin_devolucion"] = rows
        if rows:
            alerts.append(_alert_payload("derivado_sin_devolucion", rule["label"], rule["description"], rule["severity"], rows, "/derivados", "Consultar proveedor"))

    rule = rules.get("preventivo_vencido")
    if "preventivo_vencido" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "preventivo_vencido", _preventivo_rows(rule, vencidos=True), "preventivo_plan_id")
        raw["preventivo_vencido"] = rows
        if rows:
            alerts.append(_preventivo_alert_payload("preventivo_vencido", rule, rows, vencidos=True))

    rule = rules.get("preventivo_proximo")
    if "preventivo_proximo" in allowed and rule and rule.get("enabled"):
        rows = _filter_snoozed(request, "preventivo_proximo", _preventivo_rows(rule, vencidos=False), "preventivo_plan_id")
        raw["preventivo_proximo"] = rows
        if rows:
            alerts.append(_preventivo_alert_payload("preventivo_proximo", rule, rows, vencidos=False))

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: (severity_order.get(a.get("severity"), 9), -int(a.get("count") or 0), a.get("title") or ""))
    return alerts, raw


def _priority_identity(item):
    if item.get("ingreso_id"):
        return ("ingreso", int(item.get("ingreso_id")))
    if item.get("preventivo_plan_id"):
        return ("preventivo", int(item.get("preventivo_plan_id")))
    if item.get("id"):
        return ("item", int(item.get("id")))
    return None


def _priority_wait_days(item):
    return -int(
        item.get("dias_espera")
        or item.get("dias_presupuesto")
        or item.get("dias_derivado")
        or item.get("dias_liberado")
        or item.get("dias_vencido")
        or 0
    )


def _priority_alert_rank(item):
    return {
        "sin_tecnico": 0,
        "presupuesto_sin_aprobar": 1,
        "liberado_sin_entregar": 2,
        "derivado_sin_devolucion": 3,
        "wip_critico": 4,
        "preventivo_vencido": 5,
        "preventivo_proximo": 6,
    }.get(item.get("alert_key"), 99)


def _dedupe_priorities(items):
    seen = set()
    unique = []
    for item in items:
        identity = _priority_identity(item)
        if identity and identity in seen:
            continue
        if identity:
            seen.add(identity)
        unique.append(item)
    return unique


def _attach_derivations_safe(items):
    """La marca de derivado no puede tumbar el tablero si falta el esquema."""
    try:
        attach_active_derivations(items, ingreso_key="ingreso_id")
    except Exception:
        # Mismo cuidado que _safe_rows: un error acá no puede dejar la
        # transacción marcada para rollback y tumbar las consultas que siguen.
        try:
            transaction.set_rollback(False)
        except Exception:
            pass
    return items


def build_work_summary(request, periodo="hoy"):
    alerts, raw = _build_alerts(request)
    variant = _dashboard_variant(request)
    delivery_orders = _build_delivery_summary(variant)
    raw["delivery_counts"] = delivery_orders.get("counts") or {}
    priorities = []
    for alert in alerts:
        priorities.extend(alert.get("items") or [])
    # Prioridades y alertas comparten los mismos dicts: con una sola consulta
    # las dos vistas quedan con la marca de derivado.
    _attach_derivations_safe(priorities)
    severity_by_key = {alert.get("key"): alert.get("severity") or "info" for alert in alerts}
    priorities.sort(
        key=lambda item: (
            {"critical": 0, "warning": 1, "info": 2}.get(severity_by_key.get(item.get("alert_key"), "info"), 9),
            _priority_alert_rank(item),
            _priority_wait_days(item),
        )
    )
    priorities = _dedupe_priorities(priorities)
    objectives = build_objectives(periodo, request=request)
    return {
        "generated_at": timezone.now(),
        "scope": {
            "role": _normalize_role_value(_rol(request)),
            "user_id": _current_user_id(request),
            "technician_only": variant == "tecnico",
            "dashboard_variant": variant,
        },
        "kpis": _build_kpis(request, raw),
        "alerts": alerts,
        "prioridades": priorities[:16],
        "objetivos": objectives.get("items", []),
        "delivery_orders": delivery_orders,
        "periodo": objectives.get("periodo"),
    }


class WorkResumenView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_roles(request, VIEW_ROLES)
        _set_audit_user(request)
        periodo = (request.GET.get("periodo") or "hoy").strip().lower()
        return Response(build_work_summary(request, periodo=periodo))


class WorkAlertRulesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_roles(request, MANAGE_ROLES)
        return Response({"items": load_alert_rules()})

    def patch(self, request):
        require_roles(request, MANAGE_ROLES)
        if not _table_exists("work_alert_rules"):
            return Response({"detail": "El esquema de reglas de alerta no está aplicado."}, status=503)

        payload = request.data or {}
        rows = payload.get("rules") if isinstance(payload, dict) else None
        if rows is None:
            rows = [payload]
        if not isinstance(rows, list):
            return Response({"detail": "Formato inválido: se esperaba una lista de reglas."}, status=400)

        defaults = _rule_map()
        for raw in rows:
            if not isinstance(raw, dict):
                return Response({"detail": "Cada regla debe ser un objeto."}, status=400)
            key = (raw.get("rule_key") or "").strip()
            if not key:
                return Response({"detail": "rule_key es obligatorio."}, status=400)
            base = defaults.get(key, DEFAULT_ALERT_RULES.get(key, {"rule_key": key}))
            unit = (raw.get("threshold_unit") or base.get("threshold_unit") or "dias").strip()
            severity = (raw.get("severity") or base.get("severity") or "warning").strip()
            if unit not in RULE_UNITS:
                return Response({"detail": f"Unidad inválida para {key}."}, status=400)
            if severity not in RULE_SEVERITIES:
                return Response({"detail": f"Severidad inválida para {key}."}, status=400)
            threshold = _as_decimal(raw.get("threshold_value", base.get("threshold_value", 0)), 0)
            if threshold < 0:
                return Response({"detail": f"El umbral de {key} no puede ser negativo."}, status=400)
            exec_void(
                """
                INSERT INTO work_alert_rules(
                  rule_key, label, description, threshold_value, threshold_unit,
                  severity, enabled, email_enabled
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (rule_key) DO UPDATE SET
                  label = EXCLUDED.label,
                  description = EXCLUDED.description,
                  threshold_value = EXCLUDED.threshold_value,
                  threshold_unit = EXCLUDED.threshold_unit,
                  severity = EXCLUDED.severity,
                  enabled = EXCLUDED.enabled,
                  email_enabled = EXCLUDED.email_enabled,
                  updated_at = CURRENT_TIMESTAMP
                """,
                [
                    key,
                    (raw.get("label") or base.get("label") or key).strip(),
                    raw.get("description", base.get("description") or ""),
                    threshold,
                    unit,
                    severity,
                    _as_bool(raw.get("enabled"), _as_bool(base.get("enabled"), True)),
                    _as_bool(raw.get("email_enabled"), _as_bool(base.get("email_enabled"), False)),
                ],
            )
        return Response({"items": load_alert_rules()})


class WorkObjectivesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_roles(request, VIEW_ROLES)
        periodo = (request.GET.get("periodo") or "hoy").strip().lower()
        return Response(build_objectives(periodo, request=request))

    def put(self, request):
        require_roles(request, MANAGE_ROLES)
        if not _table_exists("work_objectives"):
            return Response({"detail": "El esquema de objetivos no está aplicado."}, status=503)

        payload = request.data or {}
        rows = payload.get("objectives") if isinstance(payload, dict) else None
        if rows is None:
            rows = [payload]
        if not isinstance(rows, list):
            return Response({"detail": "Formato inválido: se esperaba una lista de objetivos."}, status=400)

        uid = _current_user_id(request)
        for raw in rows:
            if not isinstance(raw, dict):
                return Response({"detail": "Cada objetivo debe ser un objeto."}, status=400)
            scope = (raw.get("scope_type") or "global").strip()
            period = (raw.get("period_type") or "daily").strip()
            metric = (raw.get("metric_key") or "").strip()
            direction = (raw.get("direction") or "gte").strip()
            if scope not in OBJECTIVE_SCOPES:
                return Response({"detail": "scope_type inválido."}, status=400)
            if period not in OBJECTIVE_PERIODS:
                return Response({"detail": "period_type inválido."}, status=400)
            if direction not in OBJECTIVE_DIRECTIONS:
                return Response({"detail": "direction inválido."}, status=400)
            if not metric:
                return Response({"detail": "metric_key es obligatorio."}, status=400)
            technician_id = raw.get("technician_id")
            if scope == "technician" and not technician_id:
                return Response({"detail": "technician_id es obligatorio para objetivos por técnico."}, status=400)
            if scope == "global":
                technician_id = None
            target = _as_decimal(raw.get("target_value"), 0)
            if target < 0:
                return Response({"detail": "target_value no puede ser negativo."}, status=400)
            label = (raw.get("label") or METRIC_LABELS.get(metric) or metric).strip()
            valid_from = raw.get("valid_from") or timezone.localdate()
            valid_to = raw.get("valid_to") or None
            active = _as_bool(raw.get("active"), True)
            obj_id = raw.get("id")
            if obj_id:
                exec_void(
                    """
                    UPDATE work_objectives
                       SET scope_type=%s, technician_id=%s, period_type=%s, metric_key=%s,
                           label=%s, target_value=%s, direction=%s, active=%s,
                           valid_from=%s, valid_to=%s, updated_by=%s, updated_at=CURRENT_TIMESTAMP
                     WHERE id=%s
                    """,
                    [scope, technician_id, period, metric, label, target, direction, active, valid_from, valid_to, uid, obj_id],
                )
            else:
                exec_void(
                    """
                    INSERT INTO work_objectives(
                      scope_type, technician_id, period_type, metric_key, label,
                      target_value, direction, active, valid_from, valid_to,
                      created_by, updated_by
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    [scope, technician_id, period, metric, label, target, direction, active, valid_from, valid_to, uid, uid],
                )

        periodo = "semana" if any((r.get("period_type") == "weekly") for r in rows if isinstance(r, dict)) else "hoy"
        return Response(build_objectives(periodo, request=request))


def _remito_match_sql(term: str, include_manual: bool = False) -> tuple[str, list]:
    """WHERE fragment matching a Bejerman remito against table aliased as `r`.

    Comprobante numbers are usually typed/copied with their full zero padding
    (e.g. punto de venta "00004"), but users searching from memory often drop
    leading zeros ("RDA r 0004"). Besides the plain/compact ILIKE checks, this
    also compares the punto de venta and numero with leading zeros stripped so
    that kind of shorthand still finds the right comprobante.
    """
    like = f"%{term}%"
    compact_term = re.sub(r"[\s\-./]+", "", term)
    letters = re.findall(r"[A-Za-z]+", term)
    digits = re.findall(r"\d+", term)
    tipo_token = max(letters, key=len) if letters else ""
    digit_first_stripped = (digits[0].lstrip("0") or "0") if digits else ""
    digit_last = digits[-1] if digits else ""
    digit_last_stripped = (digit_last.lstrip("0") or "0") if digit_last else ""

    clauses = ["COALESCE(r.remito_number,'') ILIKE %s"]
    params: list = [like]
    if include_manual:
        clauses.append("COALESCE(r.manual_remito_number,'') ILIKE %s")
        params.append(like)
    if compact_term:
        clauses.append("regexp_replace(COALESCE(r.remito_number,''), '[\\s\\-./]+', '', 'g') ILIKE %s")
        params.append(f"%{compact_term}%")
    if tipo_token:
        sub_clauses = ["r.comprobante_tipo ILIKE %s"]
        sub_params = [f"%{tipo_token}%"]
        if digits:
            sub_clauses.append(
                "(ltrim(COALESCE(r.comprobante_pto_venta,''), '0') = %s"
                " OR COALESCE(r.comprobante_numero,'') ILIKE %s"
                " OR ltrim(COALESCE(r.comprobante_numero,''), '0') = %s)"
            )
            sub_params.extend([digit_first_stripped, f"%{digit_last}%", digit_last_stripped])
        clauses.append("(" + " AND ".join(sub_clauses) + ")")
        params.extend(sub_params)
    return "(" + " OR ".join(clauses) + ")", params


def _remito_label(row: dict) -> str:
    remito_number = (row.get("remito_number") or "").strip()
    if remito_number:
        return remito_number
    parts = [row.get("comprobante_tipo") or "", row.get("comprobante_letra") or ""]
    pto_venta = row.get("comprobante_pto_venta") or ""
    numero = row.get("comprobante_numero") or ""
    if pto_venta or numero:
        parts.append(f"{pto_venta}-{numero}" if pto_venta and numero else (pto_venta or numero))
    return " ".join(part for part in parts if part).strip()


class GlobalSearchView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_roles(request, VIEW_ROLES)
        term = (request.GET.get("q") or "").strip()
        if len(term) < 2:
            return Response({"q": term, "groups": [], "total": 0})
        like = f"%{term}%"
        mg_select_sql = _mg_list_select_sql("d")
        has_customer_alias = _has_table_column("customers", "alias_interno")
        customer_alias_select = "COALESCE(c.alias_interno,'') AS alias_interno," if has_customer_alias else "'' AS alias_interno,"
        customer_alias_where = "OR COALESCE(c.alias_interno,'') ILIKE %s" if has_customer_alias else ""
        ingreso_rows = _safe_rows(
            f"""
            SELECT t.id AS ingreso_id,
                   t.estado::text AS estado,
                   t.presupuesto_estado::text AS presupuesto_estado,
                   t.fecha_ingreso,
                   t.fecha_creacion,
                   c.razon_social AS cliente,
                   d.numero_serie,
                   COALESCE(d.numero_interno,'') AS numero_interno,
                   {mg_select_sql}
                   COALESCE(b.nombre,'') AS marca,
                   COALESCE(m.nombre,'') AS modelo,
                   COALESCE(m.tipo_equipo,'') AS tipo_equipo,
                   COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante
              FROM ingresos t
              JOIN devices d ON d.id = t.device_id
              JOIN customers c ON c.id = d.customer_id
              LEFT JOIN marcas b ON b.id = d.marca_id
              LEFT JOIN models m ON m.id = d.model_id
             WHERE CAST(t.id AS TEXT) ILIKE %s
                OR COALESCE(c.razon_social,'') ILIKE %s
                OR COALESCE(c.cod_empresa,'') ILIKE %s
                {customer_alias_where}
                OR COALESCE(d.numero_serie,'') ILIKE %s
                OR COALESCE(d.numero_interno,'') ILIKE %s
                OR COALESCE(b.nombre,'') ILIKE %s
                OR COALESCE(m.nombre,'') ILIKE %s
                OR COALESCE(m.tipo_equipo,'') ILIKE %s
             ORDER BY t.id DESC
            LIMIT 12
            """,
            [like, like, like] + ([like] if has_customer_alias else []) + [like, like, like, like, like],
        )
        ingresos = [
            {
                **row,
                "id": row.get("ingreso_id"),
                "os": os_label(row.get("ingreso_id")),
                "href": f"/ingresos/{row.get('ingreso_id')}",
            }
            for row in ingreso_rows
        ]
        _attach_derivations_safe(ingresos)

        devices = _safe_rows(
            f"""
            SELECT d.id AS device_id,
                   c.razon_social AS cliente,
                   d.numero_serie,
                   COALESCE(d.numero_interno,'') AS numero_interno,
                   {mg_select_sql}
                   COALESCE(b.nombre,'') AS marca,
                   COALESCE(m.nombre,'') AS modelo,
                   COALESCE(m.tipo_equipo,'') AS tipo_equipo,
                   COALESCE(NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante,
                   last_ingreso.id AS ultimo_ingreso_id
              FROM devices d
              JOIN customers c ON c.id = d.customer_id
              LEFT JOIN marcas b ON b.id = d.marca_id
              LEFT JOIN models m ON m.id = d.model_id
              LEFT JOIN LATERAL (
                SELECT t.id
                  FROM ingresos t
                 WHERE t.device_id = d.id
                 ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
                 LIMIT 1
             ) last_ingreso ON TRUE
             WHERE COALESCE(c.razon_social,'') ILIKE %s
                {customer_alias_where}
                OR COALESCE(d.numero_serie,'') ILIKE %s
                OR COALESCE(d.numero_interno,'') ILIKE %s
                OR COALESCE(b.nombre,'') ILIKE %s
                OR COALESCE(m.nombre,'') ILIKE %s
                OR COALESCE(m.tipo_equipo,'') ILIKE %s
             ORDER BY d.id DESC
            LIMIT 8
            """,
            [like] + ([like] if has_customer_alias else []) + [like, like, like, like, like],
        )
        equipos = [
            {
                **row,
                "id": row.get("device_id"),
                "href": f"/ingresos/{row.get('ultimo_ingreso_id')}" if row.get("ultimo_ingreso_id") else "/equipos",
            }
            for row in devices
        ]

        clientes = _safe_rows(
            f"""
            SELECT c.id AS customer_id,
                   c.razon_social,
                   COALESCE(c.cod_empresa,'') AS cod_empresa,
                   {customer_alias_select}
                   COALESCE(c.telefono,'') AS telefono,
                   COALESCE(c.email,'') AS email
              FROM customers c
             WHERE COALESCE(c.razon_social,'') ILIKE %s
                OR COALESCE(c.cod_empresa,'') ILIKE %s
                {customer_alias_where}
                OR COALESCE(c.cuit,'') ILIKE %s
             ORDER BY c.razon_social ASC
            LIMIT 8
            """,
            [like, like] + ([like] if has_customer_alias else []) + [like],
        )
        clientes = [
            {
                **row,
                "id": row.get("customer_id"),
                "href": f"/clientes?customer_id={row.get('customer_id')}",
            }
            for row in clientes
        ]

        remito_ingreso_where, remito_ingreso_params = _remito_match_sql(term, include_manual=True)
        remitos_individuales = _safe_rows(
            f"""
            SELECT r.ingreso_id AS ingreso_id,
                   t.estado::text AS estado,
                   c.razon_social AS cliente,
                   d.numero_serie,
                   COALESCE(d.numero_interno,'') AS numero_interno,
                   {mg_select_sql}
                   COALESCE(b.nombre,'') AS marca,
                   COALESCE(m.nombre,'') AS modelo,
                   COALESCE(m.tipo_equipo,'') AS tipo_equipo,
                   COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante,
                   r.status AS remito_status,
                   r.comprobante_tipo, r.comprobante_letra, r.comprobante_pto_venta, r.comprobante_numero,
                   r.remito_number
              FROM bejerman_ingreso_remitos r
              JOIN ingresos t ON t.id = r.ingreso_id
              JOIN devices d ON d.id = t.device_id
              JOIN customers c ON c.id = d.customer_id
              LEFT JOIN marcas b ON b.id = d.marca_id
              LEFT JOIN models m ON m.id = d.model_id
             WHERE {remito_ingreso_where}
             ORDER BY COALESCE(r.generated_at, r.created_at) DESC
            LIMIT 8
            """,
            remito_ingreso_params,
        )

        remito_group_where, remito_group_params = _remito_match_sql(term, include_manual=False)
        has_delivery_remito_links = _table_exists("delivery_order_remito_links") and all(
            _has_table_column("delivery_order_remito_links", column)
            for column in ("order_id", "remito_group_id")
        )
        remito_group_order_join = (
            """
                JOIN delivery_order_remito_links remito_link ON remito_link.remito_group_id = r.id
                JOIN delivery_orders o ON o.id = remito_link.order_id
            """
            if has_delivery_remito_links
            else "JOIN delivery_orders o ON o.bejerman_remito_group_id = r.id"
        )
        remito_ingreso_sources = ["SELECT o.ingreso_id AS ingreso_id"]
        has_delivery_order_item_ingreso = _table_exists("delivery_order_items") and all(
            _has_table_column("delivery_order_items", column)
            for column in ("id", "order_id", "ingreso_id")
        )
        if has_delivery_order_item_ingreso:
            remito_ingreso_sources.append(
                """
                SELECT item.ingreso_id
                  FROM delivery_order_items item
                 WHERE item.order_id = o.id
                """
            )
        has_delivery_order_partida_ingreso = (
            has_delivery_order_item_ingreso
            and _table_exists("delivery_order_item_partidas")
            and all(
                _has_table_column("delivery_order_item_partidas", column)
                for column in ("order_item_id", "ingreso_id")
            )
        )
        if has_delivery_order_partida_ingreso:
            remito_ingreso_sources.append(
                """
                SELECT partida.ingreso_id
                  FROM delivery_order_item_partidas partida
                  JOIN delivery_order_items item ON item.id = partida.order_item_id
                 WHERE item.order_id = o.id
                """
            )
        remito_group_ingreso_join = f"""
                JOIN LATERAL (
                  {' UNION '.join(remito_ingreso_sources)}
                ) linked_ingreso ON linked_ingreso.ingreso_id IS NOT NULL
                JOIN ingresos t ON t.id = linked_ingreso.ingreso_id
        """
        remitos_de_grupo = _safe_rows(
            f"""
            SELECT sub.* FROM (
              SELECT DISTINCT ON (linked_ingreso.ingreso_id)
                     linked_ingreso.ingreso_id AS ingreso_id,
                     t.estado::text AS estado,
                     c.razon_social AS cliente,
                     d.numero_serie,
                     COALESCE(d.numero_interno,'') AS numero_interno,
                     {mg_select_sql}
                     COALESCE(b.nombre,'') AS marca,
                     COALESCE(m.nombre,'') AS modelo,
                     COALESCE(m.tipo_equipo,'') AS tipo_equipo,
                     COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante,
                     r.status AS remito_status,
                     r.comprobante_tipo, r.comprobante_letra, r.comprobante_pto_venta, r.comprobante_numero,
                     r.remito_number,
                     COALESCE(r.generated_at, r.created_at) AS remito_sort_at
                FROM bejerman_remito_groups r
                {remito_group_order_join}
                {remito_group_ingreso_join}
                JOIN devices d ON d.id = t.device_id
                JOIN customers c ON c.id = d.customer_id
                LEFT JOIN marcas b ON b.id = d.marca_id
                LEFT JOIN models m ON m.id = d.model_id
               WHERE {remito_group_where}
               ORDER BY linked_ingreso.ingreso_id, COALESCE(r.generated_at, r.created_at) DESC, r.id DESC
            ) sub
             ORDER BY sub.remito_sort_at DESC NULLS LAST
            LIMIT 8
            """,
            remito_group_params,
        )

        remitos_by_ingreso: dict = {}
        for row in remitos_individuales + remitos_de_grupo:
            ingreso_id = row.get("ingreso_id")
            if ingreso_id is None or ingreso_id in remitos_by_ingreso:
                continue
            remitos_by_ingreso[ingreso_id] = row
        remitos = [
            {
                **row,
                "id": row.get("ingreso_id"),
                "os": os_label(row.get("ingreso_id")),
                "remito_label": _remito_label(row),
                "href": f"/ingresos/{row.get('ingreso_id')}",
            }
            for row in list(remitos_by_ingreso.values())[:8]
        ]

        groups = [
            {"key": "ingresos", "label": "Hojas de servicio", "items": ingresos},
            {"key": "equipos", "label": "Equipos", "items": equipos},
            {"key": "clientes", "label": "Clientes", "items": clientes},
            {"key": "remitos", "label": "Remitos", "items": remitos},
        ]
        return Response({"q": term, "groups": groups, "total": sum(len(g["items"]) for g in groups)})


def work_summary_email_fingerprint(summary):
    payload = {
        "alerts": [
            {"key": item.get("key"), "count": item.get("count"), "severity": item.get("severity")}
            for item in (summary or {}).get("alerts", [])
        ],
        "objetivos": [
            {"id": item.get("id"), "progress": item.get("progress"), "status": item.get("status")}
            for item in (summary or {}).get("objetivos", [])
        ],
    }
    raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


__all__ = [
    "WorkResumenView",
    "WorkObjectivesView",
    "WorkAlertRulesView",
    "GlobalSearchView",
    "build_work_summary",
    "build_objectives",
    "load_alert_rules",
    "work_summary_email_fingerprint",
]
