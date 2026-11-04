import logging
import os
import unicodedata
from django.conf import settings
from django.core.mail import send_mail
from django.db import connection, transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.http import content_disposition_header

from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ..pdf import quote_document_filename, render_quote_pdf
from ..email_delivery import dispatch_email_delivery
from ..notifications import (
    emit_notification,
    filter_email_recipients_by_preference,
    notify_presupuesto_aprobado,
    notify_presupuesto_rechazado_reparado,
    resolve_notifications,
)
from ..quote_annulment_notifications import notify_quote_approved_annulled
from ..quote_mg_notifications import notify_quote_mg_approved
from ..repair_ready_notifications import notify_repair_ready_for_remito
from ..permissions import user_has_permission
from ..rejected_budget import ensure_rejected_budget_charge_schema
from ..rental_shelf import ingreso_is_ready_for_rental_shelf, move_ingreso_to_rental_shelf
from ..serializers import (
    QuoteDetailSerializer,
)
from .helpers import (
    _motivo_is_cotizacion_equipo,
    q,
    exec_void,
    exec_returning,
    money,
    require_roles,
    require_roles_strict,
    _set_audit_user,
    _frontend_url,
    _email_append_footer_text,
)
from ..repuestos import get_repuestos_config, calc_costo_ars, calc_precio_venta

from .. import technical_interventions as technical

logger = logging.getLogger(__name__)


def _can_view_costs(user) -> bool:
    return user_has_permission(user, "action.presupuesto.view_costs")


def _mask_costs(payload: dict, allow_costs: bool) -> dict:
    if allow_costs:
        return payload
    for it in payload.get("items") or []:
        it["costo_u_neto"] = None
        it["costo_total_neto"] = None
    return payload


DEFAULT_AUTORIZADO_POR = "Cliente"
DEFAULT_FORMA_PAGO = "30 F.F."
DEFAULT_PLAZO_ENTREGA_TXT = "< 5 D\u00cdAS H\u00c1BILES"
DEFAULT_GARANTIA_TXT = "90 D\u00cdAS"
DEFAULT_MANT_OFERTA_TXT = "7 D\u00cdAS"
EMITTED_QUOTE_STATES = {"presupuestado", "emitido"}
# Estado de la version que se anula: queda como historica y en su lugar nace una
# version nueva editable. Antes se pisaba la fila (estado='pendiente', fechas y
# pdf_url en NULL) y el historial perdia todo rastro de lo que se habia emitido.
ANNULLED_QUOTE_STATE = "anulado"


def _quote_estado_str(value) -> str:
    return str(value or "").strip()


def _is_emitted_quote_state(value) -> bool:
    return _quote_estado_str(value) in EMITTED_QUOTE_STATES


def _annulled_quote_state_available() -> bool:
    """El enum quote_estado tiene que conocer 'anulado' antes de usarlo.

    Con ATOMIC_REQUESTS no se puede agregar el valor y usarlo en el mismo
    request, asi que el valor lo agrega `apply_quote_anulacion_schema` (corre en
    el arranque del contenedor via `prepare_production_schema`) y aca solo se
    verifica.
    """
    if connection.vendor != "postgresql":
        return True
    try:
        columna = q(
            """
            SELECT t.typname AS typname
              FROM pg_attribute a
              JOIN pg_class c ON c.oid = a.attrelid
              JOIN pg_type t ON t.oid = a.atttypid
             WHERE c.relname = 'quotes'
               AND a.attname = 'estado'
               AND a.attnum > 0
               AND NOT a.attisdropped
               AND pg_table_is_visible(c.oid)
             LIMIT 1
            """,
            one=True,
        )
        # Bases donde quotes.estado no es el enum (tests, esquemas viejos con TEXT):
        # cualquier valor entra sin restricción.
        if (columna or {}).get("typname") != "quote_estado":
            return True
        row = q(
            """
            SELECT 1
              FROM pg_enum e
              JOIN pg_type t ON t.oid = e.enumtypid
             WHERE t.typname = 'quote_estado'
               AND e.enumlabel = %s
             LIMIT 1
            """,
            [ANNULLED_QUOTE_STATE],
            one=True,
        )
        return bool(row)
    except Exception:
        return False


# Quién anuló una versión, cuándo y por qué. Las agrega `apply_quote_anulacion_schema`.
QUOTE_ANNULMENT_COLUMNS = ("anulacion_motivo", "fecha_anulado", "anulado_por")
# Anular un presupuesto aprobado le avisa a Cobranzas con este motivo: tiene que
# explicar el error, no ser un "error" suelto.
APPROVED_ANNULMENT_REASON_MIN_LENGTH = 10


def _quote_annulment_columns_available() -> bool:
    try:
        if connection.vendor == "sqlite":
            with connection.cursor() as cur:
                cur.execute("PRAGMA table_info('quotes')")
                columns = {str(row[1]).lower() for row in cur.fetchall()}
        else:
            rows = q(
                """
                SELECT column_name
                  FROM information_schema.columns
                 WHERE table_name = 'quotes'
                   AND table_schema = ANY(current_schemas(true))
                """,
            ) or []
            columns = {str(row.get("column_name") or "").lower() for row in rows}
        return set(QUOTE_ANNULMENT_COLUMNS).issubset(columns)
    except Exception:
        return False


def _quote_annulment_sql(alias: str = "q") -> tuple[str, str, str]:
    """SELECT, JOIN y GROUP BY de los datos de anulación de una versión.

    Con un esquema que todavía no tiene las columnas, la pestaña Presupuesto tiene que
    seguir abriendo: los datos salen en NULL.
    """
    if not _quote_annulment_columns_available():
        return "NULL AS anulacion_motivo, NULL AS fecha_anulado, NULL AS anulado_por_nombre", "", ""
    return (
        f"{alias}.anulacion_motivo, {alias}.fecha_anulado, ua.nombre AS anulado_por_nombre",
        f"LEFT JOIN users ua ON ua.id = {alias}.anulado_por",
        f", {alias}.anulacion_motivo, {alias}.fecha_anulado, ua.nombre",
    )


def _quote_estado_for_response(value) -> str:
    estado = _quote_estado_str(value)
    return "presupuestado" if estado == "emitido" else estado


def _clear_transaction_rollback():
    try:
        transaction.set_rollback(False)
    except Exception:
        pass


def _clean_text_or_default(value, default: str) -> str:
    cleaned = (value or "").strip()
    return cleaned or default


def _parse_rejected_budget_charge_or_raise(raw_value, *, required: bool) -> object:
    if raw_value is None or (isinstance(raw_value, str) and raw_value.strip() == ""):
        if required:
            raise ValidationError("presupuesto_rechazado_cobro_neto requerido")
        return None
    try:
        cobro_neto = money(raw_value)
    except (TypeError, ValueError):
        raise ValidationError("presupuesto_rechazado_cobro_neto debe ser numérico")
    if cobro_neto < 0:
        raise ValidationError("presupuesto_rechazado_cobro_neto no puede ser negativo")
    return cobro_neto


def _get_stock_alert_recipients():
    rows = q(
        """
        SELECT DISTINCT LOWER(email) AS email
        FROM users
        WHERE activo
          AND LOWER(rol) IN ('jefe', 'jefe_veedor', 'jefe_suplente')
          AND COALESCE(email, '') <> ''
        """,
        [],
    ) or []
    return [r.get("email") for r in rows if r.get("email")]


def _send_stock_min_alerts(items: list[dict]):
    if not items:
        return
    recipients = _get_stock_alert_recipients()
    try:
        title = f"Stock mínimo - {len(items)} repuesto(s)"
        body_lines = ["Se alcanzó el stock mínimo en:", ""]
        for it in items:
            body_lines.append(f"- {it.get('codigo') or '-'} | {it.get('nombre') or '-'}")
            body_lines.append(f"  Stock: {it.get('stock_on_hand')} | Mínimo: {it.get('stock_min')}")
        emit_notification(
            "stock_minimo",
            emails=recipients,
            title=title,
            body="\n".join(body_lines).strip(),
            href="/catalogo/repuestos",
            severity="warning",
            entity_type="repuesto",
            entity_id=str(items[0].get("id") or items[0].get("codigo") or "stock"),
            dedupe_key=f"stock_minimo:{','.join(str(it.get('id') or it.get('codigo') or it.get('nombre') or '-') for it in items)}:{len(items)}",
            payload={"items": items},
            push=True,
        )
    except Exception:
        try:
            transaction.set_rollback(False)
        except Exception:
            pass
        logger.exception("No se pudo crear la notificación de stock mínimo")
    # El correo respeta el toggle "Mail"; la campana ya se resolvió arriba.
    recipients = filter_email_recipients_by_preference("stock_minimo", recipients)
    if not recipients:
        return
    subject = f"Alerta stock minimo - {len(items)} repuesto(s)"
    lines = ["Se alcanzo el stock minimo en:", ""]
    for it in items:
        lines.append(f"- {it.get('codigo') or '-'} | {it.get('nombre') or '-'}")
        lines.append(f"  Stock: {it.get('stock_on_hand')} | Min: {it.get('stock_min')}")
        if it.get("ubicacion_deposito"):
            lines.append(f"  Ubicación: {it.get('ubicacion_deposito')}")
        lines.append("")
    body = _email_append_footer_text("\n".join(lines).rstrip() + "\n")
    def _send_notice():
        send_mail(subject, body, getattr(settings, "DEFAULT_FROM_EMAIL", None), recipients, fail_silently=True)

    dispatch_email_delivery(_send_notice, label="stock-minimo")


def _has_catalogo_repuestos_estado_column() -> bool:
    try:
        if connection.vendor == "sqlite":
            with connection.cursor() as cur:
                cur.execute("PRAGMA table_info('catalogo_repuestos')")
                cols = {str(row[1]).lower() for row in cur.fetchall()}
            return "estado" in cols
        if connection.vendor == "postgresql":
            row = q(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_name='catalogo_repuestos'
                   AND column_name='estado'
                   AND table_schema = ANY(current_schemas(true))
                 LIMIT 1
                """,
                one=True,
            )
        else:
            row = q(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_schema = DATABASE()
                   AND table_name='catalogo_repuestos'
                   AND column_name='estado'
                 LIMIT 1
                """,
                one=True,
            )
        return bool(row)
    except Exception:
        return False


def _ingresos_has_permite_reparacion_col() -> bool:
    try:
        if connection.vendor == "postgresql":
            row = q(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_name='ingresos'
                   AND column_name='permite_reparacion'
                   AND table_schema = ANY(current_schemas(true))
                 LIMIT 1
                """,
                one=True,
            )
            return bool(row)
        row = q(
            """
            SELECT 1
              FROM information_schema.columns
             WHERE table_name='ingresos'
               AND column_name='permite_reparacion'
             LIMIT 1
            """,
            one=True,
        )
        return bool(row)
    except Exception:
        return False


def _normalize_assoc_key(value: str) -> str:
    text = str(value or "").strip().lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return " ".join(text.split())


def _build_ingreso_equipo_assoc_label(ingreso_id: int) -> str | None:
    try:
        row = q(
            """
            SELECT
              COALESCE(b.nombre,'') AS marca,
              COALESCE(m.nombre,'') AS modelo,
              COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS variante
            FROM ingresos t
            JOIN devices d ON d.id = t.device_id
            LEFT JOIN marcas b ON b.id = d.marca_id
            LEFT JOIN models m ON m.id = d.model_id
            WHERE t.id=%s
            """,
            [ingreso_id],
            one=True,
        ) or {}
    except Exception:
        return None

    marca = (row.get("marca") or "").strip()
    modelo = (row.get("modelo") or "").strip()
    variante = (row.get("variante") or "").strip()
    if not marca or not modelo:
        return None
    if variante:
        return f"{marca} | {modelo} | {variante}"
    return f"{marca} | {modelo}"


def _get_quote_repuesto_ids_for_assoc(quote_id: int) -> list[int]:
    rows = q(
        """
        SELECT DISTINCT
          COALESCE(
            qi.repuesto_id,
            (
              SELECT cr.id
              FROM catalogo_repuestos cr
              WHERE UPPER(cr.codigo)=UPPER(qi.repuesto_codigo)
                AND cr.activo
              ORDER BY cr.id
              LIMIT 1
            )
          ) AS repuesto_id
        FROM quote_items qi
        WHERE qi.quote_id=%s
          AND qi.tipo='repuesto'
        """,
        [quote_id],
    ) or []
    out: list[int] = []
    seen: set[int] = set()
    for row in rows:
        rep_id = row.get("repuesto_id")
        try:
            rep_id_i = int(rep_id)
        except (TypeError, ValueError):
            continue
        if rep_id_i <= 0 or rep_id_i in seen:
            continue
        seen.add(rep_id_i)
        out.append(rep_id_i)
    return out


def _append_equipo_assoc_to_repuesto(repuesto_id: int, equipo_label: str) -> bool:
    if not _has_catalogo_repuestos_estado_column():
        return False
    target = (equipo_label or "").strip()
    if not target:
        return False

    lock_clause = "" if connection.vendor == "sqlite" else "FOR UPDATE"
    row = q(
        f"""
        SELECT id, COALESCE(estado, '') AS estado
        FROM catalogo_repuestos
        WHERE id=%s
        {lock_clause}
        """,
        [repuesto_id],
        one=True,
    )
    if not row:
        return False

    lines = [str(line).strip() for line in str(row.get("estado") or "").splitlines() if str(line).strip()]
    target_key = _normalize_assoc_key(target)
    existing_keys = {_normalize_assoc_key(line) for line in lines}
    if target_key in existing_keys:
        return False

    lines.append(target)
    exec_void(
        "UPDATE catalogo_repuestos SET estado=%s WHERE id=%s",
        ["\n".join(lines), repuesto_id],
    )
    return True


def _sync_quote_repuestos_equipo_assoc(ingreso_id: int, quote_id: int):
    equipo_label = _build_ingreso_equipo_assoc_label(ingreso_id)
    if not equipo_label:
        return
    for repuesto_id in _get_quote_repuesto_ids_for_assoc(quote_id):
        _append_equipo_assoc_to_repuesto(repuesto_id, equipo_label)


def _resolve_repuesto_data(repuesto_id, repuesto_codigo):
    rep_id = None
    rep_codigo = None
    rep_nombre = None
    rep_costo = None
    rep_precio = None
    rep_multiplicador = None

    row = None
    if repuesto_id:
        row = q(
            """
            SELECT id, codigo, nombre, costo_neto, costo_usd, costo_moneda, multiplicador, precio_venta
            FROM catalogo_repuestos
            WHERE id=%s AND activo
            """,
            [repuesto_id],
            one=True,
        )
    if not row and repuesto_codigo:
        row = q(
            """
            SELECT id, codigo, nombre, costo_neto, costo_usd, costo_moneda, multiplicador, precio_venta
            FROM catalogo_repuestos
            WHERE UPPER(codigo)=UPPER(%s) AND activo
            """,
            [repuesto_codigo],
            one=True,
        )

    if row:
        rep_id = row.get("id")
        rep_codigo = row.get("codigo")
        rep_nombre = row.get("nombre")
        rep_multiplicador = row.get("multiplicador")
        cfg = get_repuestos_config()
        rep_costo = calc_costo_ars(
            row.get("costo_usd"),
            cfg.get("dolar_ars"),
            costo_moneda=row.get("costo_moneda"),
            costo_neto=row.get("costo_neto"),
        )
        rep_precio = calc_precio_venta(
            row.get("costo_usd"),
            cfg.get("dolar_ars"),
            cfg.get("multiplicador_general"),
            row.get("multiplicador"),
            costo_moneda=row.get("costo_moneda"),
            costo_neto=row.get("costo_neto"),
            costo_ars=rep_costo,
        )
        if rep_precio is None:
            rep_precio = row.get("precio_venta")
    else:
        rep_codigo = (repuesto_codigo or "").strip().upper() or None

    return rep_id, rep_codigo, rep_nombre, rep_costo, rep_precio, rep_multiplicador


_QUOTE_COST_MISSING = object()


def _parse_quote_item_cost_input(data, user):
    if "costo_u_neto" not in data:
        return _QUOTE_COST_MISSING
    if not _can_view_costs(user):
        raise PermissionDenied("No autorizado para editar costo")

    raw = data.get("costo_u_neto")
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return None
    try:
        costo = money(raw)
    except (TypeError, ValueError):
        raise ValidationError("costo_u_neto debe ser numérico")
    if costo < 0:
        raise ValidationError("costo_u_neto no puede ser negativo")
    return costo


def _calc_quote_item_price_from_cost(costo_u_neto, *, repuesto_id=None, repuesto_codigo=None, repuesto_multiplicador=None):
    if costo_u_neto is None:
        return None
    cfg = get_repuestos_config()
    multiplicador = repuesto_multiplicador
    if multiplicador is None and (repuesto_id or repuesto_codigo):
        row = None
        if repuesto_id:
            row = q(
                """
                SELECT multiplicador
                FROM catalogo_repuestos
                WHERE id=%s AND activo
                """,
                [repuesto_id],
                one=True,
            )
        elif repuesto_codigo:
            row = q(
                """
                SELECT multiplicador
                FROM catalogo_repuestos
                WHERE UPPER(codigo)=UPPER(%s) AND activo
                """,
                [repuesto_codigo],
                one=True,
            )
        if row:
            multiplicador = row.get("multiplicador")
    return calc_precio_venta(
        None,
        None,
        cfg.get("multiplicador_general"),
        multiplicador,
        costo_ars=costo_u_neto,
    )


def _quote_order_sql(alias: str = "q") -> str:
    return f"COALESCE({alias}.version_num, 1) DESC, {alias}.id DESC"


def _quote_lock_clause(for_update: bool = False) -> str:
    return " FOR UPDATE" if for_update and connection.vendor != "sqlite" else ""


def _parse_quote_id(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError("quote_id inválido")


def _refresh_quote_totals(quote_id: int):
    row = q(
        """
        SELECT COALESCE(ROUND(SUM(qi.qty * qi.precio_u), 2), 0) AS subtotal
        FROM quote_items qi
        WHERE qi.quote_id=%s
        """,
        [quote_id],
        one=True,
    ) or {"subtotal": 0}
    subtotal = money(row.get("subtotal") or 0)
    iva_21 = money(subtotal * money("0.21"))
    total = money(subtotal + iva_21)
    values_by_column = {
        "subtotal": subtotal,
        "iva_21": iva_21,
        "total": total,
    }
    update_columns = _get_quote_total_update_columns()
    assignments = ",\n                   ".join(f"{col}=%s" for col in update_columns)
    params = [values_by_column[col] for col in update_columns] + [quote_id]
    exec_void(
        f"""
        UPDATE quotes
           SET {assignments}
         WHERE id=%s
        """,
        params,
    )
    return subtotal, iva_21, total


def _get_quote_total_update_columns():
    columns = ["subtotal", "iva_21", "total"]
    if connection.vendor != "postgresql":
        return columns

    try:
        rows = q(
            """
            SELECT column_name, COALESCE(is_generated, 'NEVER') AS is_generated
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'quotes'
              AND column_name IN ('subtotal', 'iva_21', 'total')
            """,
        )
    except Exception:
        return columns

    if not rows:
        return columns

    generated_by_column = {
        str(row.get("column_name") or ""): str(row.get("is_generated") or "NEVER").upper()
        for row in rows
    }
    return [
        column
        for column in columns
        if column == "subtotal" or generated_by_column.get(column, "NEVER") != "ALWAYS"
    ]


def _get_current_quote_row(ingreso_id: int, *, for_update: bool = False):
    if for_update:
        q("SELECT id FROM ingresos WHERE id=%s FOR UPDATE", [ingreso_id], one=True)
    return q(
        f"""
        SELECT
          q.id,
          COALESCE(q.version_num, 1) AS version_num,
          q.origen_quote_id,
          q.estado,
          q.moneda,
          q.fecha_emitido,
          q.fecha_aprobado,
          q.fecha_rechazado,
          q.rechazo_comentario,
          q.pdf_url
        FROM quotes q
        WHERE q.ingreso_id=%s
        ORDER BY {_quote_order_sql('q')}
        LIMIT 1{_quote_lock_clause(for_update)}
        """,
        [ingreso_id],
        one=True,
    )


def _get_quote_row(ingreso_id: int, quote_id: int, *, for_update: bool = False):
    return q(
        f"""
        SELECT
          q.id,
          COALESCE(q.version_num, 1) AS version_num,
          q.origen_quote_id,
          q.estado,
          q.moneda,
          q.fecha_emitido,
          q.fecha_aprobado,
          q.fecha_rechazado,
          q.rechazo_comentario,
          q.pdf_url
        FROM quotes q
        WHERE q.ingreso_id=%s
          AND q.id=%s
        LIMIT 1{_quote_lock_clause(for_update)}
        """,
        [ingreso_id, quote_id],
        one=True,
    )


def _quote_seed_estado(ingreso_id: int) -> str:
    """Estado con el que nace la versión 1 cuando la quote se crea al vuelo.

    `ingresos.presupuesto_estado` no es la fuente de verdad: el trigger
    `sync_quote_with_ingreso` lo reescribe con el estado de la versión vigente cada
    vez que se toca `quotes`. Naciendo siempre en 'pendiente', abrir la pestaña
    Presupuesto -que es lo que crea la quote faltante- le reabría el presupuesto a una
    OS ya cerrada sin falla: el trigger le pisaba el 'no_aplica' al ingreso y quedaba
    registrado a nombre de quien miró. La versión nueva tiene que nacer diciendo lo
    mismo que el ingreso ya dice.
    """
    row = q("SELECT presupuesto_estado FROM ingresos WHERE id=%s", [ingreso_id], one=True) or {}
    estado = str(row.get("presupuesto_estado") or "").strip()
    return "no_aplica" if estado == "no_aplica" else "pendiente"


def _ensure_current_quote(ingreso_id: int):
    row = _get_current_quote_row(ingreso_id)
    if row:
        return row["id"]

    seed_estado = _quote_seed_estado(ingreso_id)
    try:
        with transaction.atomic():
            row = _get_current_quote_row(ingreso_id, for_update=True)
            if row:
                return row["id"]
            return exec_returning(
                "INSERT INTO quotes(ingreso_id, version_num, estado) VALUES (%s, %s, %s) RETURNING id",
                [ingreso_id, 1, seed_estado],
            )
    except Exception:
        row = _get_current_quote_row(ingreso_id)
        if row:
            return row["id"]
        if connection.vendor == "postgresql":
            try:
                with transaction.atomic():
                    with connection.cursor() as cur:
                        cur.execute(
                            "SELECT setval(pg_get_serial_sequence('quotes','id'), COALESCE((SELECT MAX(id) FROM quotes), 1))"
                        )
                    row = _get_current_quote_row(ingreso_id, for_update=True)
                    if row:
                        return row["id"]
                    return exec_returning(
                        "INSERT INTO quotes(ingreso_id, version_num, estado) VALUES (%s, %s, %s) RETURNING id",
                        [ingreso_id, 1, seed_estado],
                    )
            except Exception:
                pass
        row = _get_current_quote_row(ingreso_id)
        if row:
            return row["id"]
        raise


def _ensure_current_quote_editable(ingreso_id: int):
    _ensure_current_quote(ingreso_id)
    current = _get_current_quote_row(ingreso_id, for_update=True)
    if not current:
        raise ValidationError("Ingreso no encontrado o sin presupuesto")
    if (current.get("estado") or "").strip() != "pendiente":
        raise ValidationError("La versión vigente del presupuesto no es editable.")
    return current


def marcar_quote_no_aplica(ingreso_id: int) -> bool:
    """Deja en 'no_aplica' la versión vigente del presupuesto. Devuelve si aplicó.

    La usan los cierres que no llevan presupuesto ("controlado sin defecto" y "no se
    repara"). Marcar sólo `ingresos.presupuesto_estado` no alcanzaba: el trigger
    `sync_quote_with_ingreso` reescribe esa columna con el estado de la quote vigente,
    así que el 'no_aplica' duraba hasta el primer toque a `quotes` -incluida la
    creación al vuelo que dispara abrir la pestaña Presupuesto- y la OS cerrada volvía
    a tener presupuesto pendiente.

    Sólo pisa una versión pendiente: si el presupuesto se emitió, se aprobó o lo
    rechazó el cliente, esa historia manda. Es la misma regla del botón "No aplica",
    y evita que un cierre le tape a facturación un presupuesto rechazado.
    """
    current = q(
        """
        SELECT id, estado
          FROM quotes
         WHERE ingreso_id=%s
         ORDER BY COALESCE(version_num, 1) DESC, id DESC
         LIMIT 1
        """,
        [ingreso_id],
        one=True,
    )
    if not current:
        exec_void(
            "INSERT INTO quotes(ingreso_id, version_num, estado) VALUES (%s, %s, %s)",
            [ingreso_id, 1, "no_aplica"],
        )
        return True
    if str(current.get("estado") or "").strip() not in {"", "pendiente"}:
        return False
    exec_void("UPDATE quotes SET estado='no_aplica' WHERE id=%s", [current["id"]])
    return True


def _build_quote_versions_summary(ingreso_id: int, current_quote_id: int):
    annulment_select, annulment_join, annulment_group_by = _quote_annulment_sql("q")
    return q(
        f"""
        SELECT
          q.id AS quote_id,
          COALESCE(q.version_num, 1) AS version_num,
          q.estado,
          q.fecha_emitido,
          q.fecha_aprobado,
          q.fecha_rechazado,
          q.rechazo_comentario,
          {annulment_select},
          COALESCE(q.pdf_url, '') AS pdf_url,
          COALESCE(ROUND(SUM(qi.qty * qi.precio_u), 2), 0) AS subtotal,
          ROUND(COALESCE(SUM(qi.qty * qi.precio_u), 0) * 0.21, 2) AS iva_21,
          ROUND(COALESCE(SUM(qi.qty * qi.precio_u), 0) * 1.21, 2) AS total
        FROM quotes q
        LEFT JOIN quote_items qi ON qi.quote_id = q.id
        {annulment_join}
        WHERE q.ingreso_id=%s
        GROUP BY q.id, q.version_num, q.estado, q.fecha_emitido, q.fecha_aprobado, q.fecha_rechazado, q.rechazo_comentario, q.pdf_url{annulment_group_by}
        ORDER BY COALESCE(q.version_num, 1) DESC, q.id DESC
        """,
        [ingreso_id],
    ) or []


def _load_quote_payload(ingreso_id: int, quote_id: int | None = None):
    if quote_id is None:
        _ensure_current_quote(ingreso_id)
    current = _get_current_quote_row(ingreso_id)
    if not current:
        raise ValidationError("Ingreso no encontrado o sin presupuesto")

    selected = current if quote_id is None else _get_quote_row(ingreso_id, quote_id)
    if not selected:
        raise ValidationError("Versión de presupuesto no encontrada")

    annulment_select, annulment_join, _ = _quote_annulment_sql("q")
    head = q(
        f"""
        SELECT
          q.id AS quote_id,
          COALESCE(q.version_num, 1) AS version_num,
          q.origen_quote_id,
          q.estado,
          q.moneda,
          q.subtotal,
          q.iva_21,
          q.total,
          q.fecha_emitido,
          q.fecha_aprobado,
          q.fecha_rechazado,
          q.rechazo_comentario,
          {annulment_select},
          COALESCE(q.pdf_url, '') AS pdf_url,
          COALESCE(NULLIF(q.autorizado_por, ''), %s) AS autorizado_por,
          COALESCE(NULLIF(q.forma_pago, ''), %s) AS forma_pago,
          COALESCE(NULLIF(q.plazo_entrega_txt, ''), %s) AS plazo_entrega_txt,
          COALESCE(NULLIF(q.garantia_txt, ''), %s) AS garantia_txt,
          COALESCE(NULLIF(q.mant_oferta_txt, ''), %s) AS mant_oferta_txt
        FROM quotes q
        {annulment_join}
        WHERE q.id=%s
        """,
        [
            DEFAULT_AUTORIZADO_POR,
            DEFAULT_FORMA_PAGO,
            DEFAULT_PLAZO_ENTREGA_TXT,
            DEFAULT_GARANTIA_TXT,
            DEFAULT_MANT_OFERTA_TXT,
            selected["id"],
        ],
        one=True,
    )

    items = q(
        """
        SELECT
          qi.id, qi.tipo, qi.repuesto_id, qi.repuesto_codigo, qi.descripcion, qi.qty, qi.precio_u,
          (qi.precio_u_fuera_precio_final IS NOT NULL) AS incluido_precio_final,
          ROUND(qi.qty * qi.precio_u, 2) AS subtotal,
          qi.costo_u_neto,
          ROUND(qi.qty * COALESCE(qi.costo_u_neto,0), 2) AS costo_total_neto
        FROM quote_items qi
        WHERE qi.quote_id=%s
        ORDER BY qi.id ASC
        """,
        [selected["id"]],
    ) or []

    tot_rep = (
        q(
            """
            SELECT COALESCE(SUM(qi.qty*qi.precio_u),0) AS x
            FROM quote_items qi
            WHERE qi.quote_id=%s
              AND qi.tipo='repuesto'
            """,
            [selected["id"]],
            one=True,
        )
        or {"x": 0}
    )["x"]

    mano_obra = (
        q(
            """
            SELECT COALESCE(SUM(qi.qty*qi.precio_u),0) AS x
            FROM quote_items qi
            WHERE qi.quote_id=%s
              AND qi.tipo='mano_obra'
            """,
            [selected["id"]],
            one=True,
        )
        or {"x": 0}
    )["x"]

    subtotal_calc = money(sum((it.get("subtotal") or money(0)) for it in items))
    iva21_calc = money(subtotal_calc * money("0.21"))
    total_calc = money(subtotal_calc + iva21_calc)
    versions = _build_quote_versions_summary(ingreso_id, current["id"])
    for version in versions:
        version["is_current"] = int(version.get("quote_id") or 0) == int(current["id"])
        version["estado"] = _quote_estado_for_response(version.get("estado"))

    is_current = int(selected["id"]) == int(current["id"])
    selected_estado = _quote_estado_str(selected.get("estado"))
    head_estado = _quote_estado_str(head.get("estado"))
    is_editable = is_current and _quote_estado_for_response(selected_estado) == "pendiente"
    technical_info = technical.quote_info(ingreso_id, head["quote_id"])
    ingreso_estado = q("SELECT CAST(estado AS TEXT) AS estado FROM ingresos WHERE id=%s", [ingreso_id], one=True) or {}
    ingreso_closed = ingreso_estado.get("estado") in technical.CLOSED_STATES

    return {
        "ingreso_id": ingreso_id,
        "quote_id": head["quote_id"],
        "current_quote_id": current["id"],
        "version_num": head["version_num"],
        "current_version_num": current["version_num"],
        "origen_quote_id": head.get("origen_quote_id"),
        "estado": _quote_estado_for_response(head_estado),
        "moneda": head["moneda"],
        "autorizado_por": head["autorizado_por"],
        "forma_pago": head["forma_pago"],
        "plazo_entrega_txt": head["plazo_entrega_txt"],
        "garantia_txt": head["garantia_txt"],
        "mant_oferta_txt": head["mant_oferta_txt"],
        "fecha_emitido": head.get("fecha_emitido"),
        "fecha_aprobado": head.get("fecha_aprobado"),
        "fecha_rechazado": head.get("fecha_rechazado"),
        "rechazo_comentario": head.get("rechazo_comentario"),
        "anulacion_motivo": head.get("anulacion_motivo"),
        "fecha_anulado": head.get("fecha_anulado"),
        "anulado_por_nombre": head.get("anulado_por_nombre"),
        "is_current": is_current,
        "is_editable": is_editable,
        "can_reject": is_current and _is_emitted_quote_state(head_estado),
        # Después de un rechazo siempre se puede armar otra versión. Sobre lo emitido o
        # aprobado, solo cuando el técnico envió una ampliación; si no, primero se anula.
        "can_create_new_version": is_current and (
            head_estado == "rechazado"
            or (
                head_estado in {"presupuestado", "emitido", "aprobado"}
                and bool(technical_info)
                and technical_info["requiere_actualizacion"]
                and technical_info["submitted_revision"] == technical_info["scope_revision"]
            )
        ),
        "can_revert_rejection": is_current and head_estado == "rechazado" and not ingreso_closed,
        "items": items,
        "technical": technical_info,
        "versions": versions,
        "pdf_url": head.get("pdf_url") or "",
        "tot_repuestos": tot_rep,
        "mano_obra": mano_obra,
        "subtotal": subtotal_calc,
        "iva_21": iva21_calc,
        "total": total_calc,
    }


def _clone_current_quote_version(ingreso_id: int) -> int:
    with transaction.atomic():
        current = _get_current_quote_row(ingreso_id, for_update=True)
        if not current:
            raise ValidationError("Ingreso no encontrado o sin presupuesto")
        if (current.get("estado") or "").strip() != "rechazado":
            raise ValidationError(
                "Solo se puede crear una nueva versión cuando la vigente está rechazada. "
                "Para modificar un presupuesto emitido o aprobado, primero anulalo."
            )

        new_id = _clone_quote_version(current["id"])
        if technical.available():
            baseline = q("SELECT id FROM quotes WHERE ingreso_id=%s AND estado='aprobado' ORDER BY version_num DESC,id DESC LIMIT 1", [ingreso_id], one=True)
            exec_void("UPDATE quotes SET supersedes_quote_id=%s WHERE id=%s", [baseline['id'] if baseline else None,new_id])
        # La nueva versión deja sin efecto el rechazo, así que también se va la resolución
        # que el rechazo había dejado: si no, la OS seguiría saliendo como "Presupuesto
        # rechazado" después de aprobar y reparar la versión nueva.
        exec_void(
            """
            UPDATE ingresos
               SET presupuesto_estado='pendiente',
                   resolucion = CASE
                       WHEN LOWER(COALESCE(resolucion,'')) = 'presupuesto_rechazado'
                           THEN NULL
                       ELSE resolucion
                   END
             WHERE id=%s
            """,
            [ingreso_id],
        )
        return new_id


def _clone_quote_version(source_quote_id: int) -> int:
    """Copia una versión de presupuesto en una nueva versión pendiente.

    La versión de origen queda intacta (con su estado, sus fechas, su PDF y sus
    ítems): lo que se edita de ahí en más es la copia.
    """
    new_id = exec_returning(
        """
        INSERT INTO quotes(
          ingreso_id,
          version_num,
          origen_quote_id,
          estado,
          moneda,
          subtotal,
          autorizado_por,
          forma_pago,
          plazo_entrega_txt,
          garantia_txt,
          mant_oferta_txt,
          fecha_emitido,
          fecha_aprobado,
          fecha_rechazado,
          rechazo_comentario,
          pdf_url
        )
        SELECT
          ingreso_id,
          COALESCE(version_num, 1) + 1,
          id,
          'pendiente',
          COALESCE(moneda, 'ARS'),
          0,
          autorizado_por,
          forma_pago,
          plazo_entrega_txt,
          garantia_txt,
          mant_oferta_txt,
          NULL,
          NULL,
          NULL,
          NULL,
          NULL
        FROM quotes
        WHERE id=%s
        RETURNING id
        """,
        [source_quote_id],
    )
    exec_void(
        """
        INSERT INTO quote_items(
          quote_id,
          tipo,
          descripcion,
          qty,
          precio_u,
          repuesto_id,
          repuesto_codigo,
          costo_u_neto
        )
        SELECT
          %s,
          tipo,
          descripcion,
          qty,
          precio_u,
          repuesto_id,
          repuesto_codigo,
          costo_u_neto
        FROM quote_items
        WHERE quote_id=%s
        ORDER BY id
        """,
        [new_id, source_quote_id],
    )
    _refresh_quote_totals(new_id)
    return new_id


def _quote_response(request, ingreso_id: int, *, quote_id: int | None = None, status_code: int = 200):
    data = _load_quote_payload(ingreso_id, quote_id=quote_id)
    data = _mask_costs(data, _can_view_costs(request.user))
    return Response(QuoteDetailSerializer(data).data, status=status_code)


def _clean_optional_note(value, *, max_len: int = 1000):
    text = (value or "").strip()
    if not text:
        return None
    if len(text) > max_len:
        raise ValidationError(f"La nota no puede superar los {max_len} caracteres.")
    return text


class QuoteDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, ingreso_id: int):
        require_roles(request, ["jefe", "admin", "jefe_veedor", "tecnico", "recepcion"])
        if not any(user_has_permission(request.user, code) for code in ("action.presupuesto.manage", "action.presupuesto.view_costs", "page.budget_queues")):
            raise PermissionDenied("No autorizado para consultar información comercial.")
        quote_id = _parse_quote_id(request.query_params.get("quote_id"))
        _ensure_current_quote(ingreso_id)
        return _quote_response(request, ingreso_id, quote_id=quote_id)


class QuoteItemsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        require_roles(request, ["jefe", "admin", "jefe_veedor", "tecnico"])
        if technical.available() and q("SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s", [ingreso_id], one=True):
            raise ValidationError("Agregá el artículo desde la intervención técnica y volvé a enviar la carga.")
        d = request.data or {}
        tipo = (d.get("tipo") or "").strip()
        if tipo not in ("repuesto", "mano_obra", "servicio"):
            raise ValidationError("tipo inválido")
        desc = (d.get("descripcion") or "").strip()

        try:
            qty = money(d.get("qty"))
        except (TypeError, ValueError):
            raise ValidationError("qty y precio_u deben ser numéricos")
        #if qty < 0 or precio < 0:
            #raise ValidationError("qty y precio_u no pueden ser negativos")
        repuesto_id = None
        if d.get("repuesto_id") not in (None, ""):
            try:
                repuesto_id = int(d.get("repuesto_id"))
            except (TypeError, ValueError):
                repuesto_id = None
        repuesto_codigo = (d.get("repuesto_codigo") or "").strip()
        custom_cost = _parse_quote_item_cost_input(d, request.user)

        rep_id = rep_codigo = rep_nombre = rep_costo = rep_precio = rep_multiplicador = None
        if tipo == "repuesto":
            rep_id, rep_codigo, rep_nombre, rep_costo, rep_precio, rep_multiplicador = _resolve_repuesto_data(
                repuesto_id,
                repuesto_codigo,
            )
            if rep_nombre:
                desc = rep_nombre
        else:
            repuesto_id = None
            repuesto_codigo = ""

        costo_to_save = rep_costo
        precio_auto = rep_precio
        if custom_cost is not _QUOTE_COST_MISSING:
            if tipo == "repuesto" and custom_cost is None:
                costo_to_save = rep_costo
                precio_auto = rep_precio
            else:
                costo_to_save = custom_cost
                if tipo == "repuesto" and custom_cost is not None:
                    precio_auto = _calc_quote_item_price_from_cost(
                        custom_cost,
                        repuesto_id=rep_id,
                        repuesto_codigo=rep_codigo or repuesto_codigo,
                        repuesto_multiplicador=rep_multiplicador,
                    )
                else:
                    precio_auto = None

        precio_raw = d.get("precio_u")
        try:
            if precio_raw is None or (isinstance(precio_raw, str) and precio_raw.strip() == ""):
                precio = money(precio_auto) if precio_auto is not None else money(precio_raw)
            else:
                precio = money(precio_raw)
        except (TypeError, ValueError):
            raise ValidationError("qty y precio_u deben ser numéricos")

        if not desc:
            raise ValidationError("descripcion requerida")

        current = _ensure_current_quote_editable(ingreso_id)
        qid = current["id"]
        _set_audit_user(request)
        exec_void(
            """
            INSERT INTO quote_items(quote_id, tipo, descripcion, qty, precio_u, repuesto_id, repuesto_codigo, costo_u_neto)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            [qid, tipo, desc, qty, precio, rep_id, rep_codigo, costo_to_save],
        )
        _refresh_quote_totals(qid)
        return _quote_response(request, ingreso_id, status_code=201)


class QuoteItemDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, ingreso_id: int, item_id: int):
        require_roles(request, ["jefe", "admin", "jefe_veedor", "tecnico"])
        current = _ensure_current_quote_editable(ingreso_id)
        current_quote_id = current["id"]
        d = request.data or {}
        structured = technical.available() and q("SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s", [ingreso_id], one=True)
        if structured and set(d) - {'precio_u','costo_u_neto'}:
            raise ValidationError("Revisá las cantidades y los artículos desde la intervención técnica.")
        sets, params = [], []
        desc_from_rep = None
        auto_precio = _QUOTE_COST_MISSING
        current_item = q(
            """
            SELECT qi.tipo, qi.repuesto_id, qi.repuesto_codigo,qi.precio_u_fuera_precio_final
            FROM quote_items qi
            WHERE qi.quote_id=%s AND qi.id=%s
            """,
            [current_quote_id, item_id],
            one=True,
        )
        if not current_item:
            raise ValidationError("\u00cdtem no encontrado")
        if structured and current_item['precio_u_fuera_precio_final'] is not None:
            raise ValidationError('El repuesto está incluido en el precio final de la reparación. Revisá ese precio completo.')

        final_tipo = (current_item.get("tipo") or "").strip()
        if structured and final_tipo != 'repuesto':
            raise ValidationError("La mano de obra se calcula desde las horas presupuestadas.")
        target_repuesto_id = current_item.get("repuesto_id")
        target_repuesto_codigo = current_item.get("repuesto_codigo")
        custom_cost = _parse_quote_item_cost_input(d, request.user)
        if "tipo" in d:
            t = (d.get("tipo") or "").strip()
            if t not in ("repuesto", "mano_obra", "servicio"):
                raise ValidationError("tipo inválido")
            final_tipo = t
            sets.append("tipo=%s"); params.append(t)
            if t != "repuesto":
                target_repuesto_id = None
                target_repuesto_codigo = None
                sets.append("repuesto_id=%s"); params.append(None)
                sets.append("repuesto_codigo=%s"); params.append(None)
                sets.append("costo_u_neto=%s"); params.append(None)
        if final_tipo == "repuesto" and ("repuesto_id" in d or "repuesto_codigo" in d):
            repuesto_id = None
            if d.get("repuesto_id") not in (None, ""):
                try:
                    repuesto_id = int(d.get("repuesto_id"))
                except (TypeError, ValueError):
                    repuesto_id = None
            repuesto_codigo = (d.get("repuesto_codigo") or "").strip() if "repuesto_codigo" in d else None

            rep_id, rep_code, rep_nombre, rep_costo, rep_precio, _ = _resolve_repuesto_data(repuesto_id, repuesto_codigo)
            if rep_nombre:
                target_repuesto_id = rep_id
                target_repuesto_codigo = rep_code
                sets.append("repuesto_id=%s"); params.append(rep_id)
                sets.append("repuesto_codigo=%s"); params.append(rep_code)
                if custom_cost is _QUOTE_COST_MISSING:
                    sets.append("costo_u_neto=%s"); params.append(rep_costo)
                    auto_precio = rep_precio
                desc_from_rep = rep_nombre
            else:
                if repuesto_id is None and (repuesto_codigo is None or repuesto_codigo == ""):
                    target_repuesto_id = None
                    target_repuesto_codigo = None
                    sets.append("repuesto_id=%s"); params.append(None)
                    sets.append("repuesto_codigo=%s"); params.append(None)
                    if custom_cost is _QUOTE_COST_MISSING:
                        sets.append("costo_u_neto=%s"); params.append(None)
                else:
                    target_repuesto_id = None
                    sets.append("repuesto_id=%s"); params.append(None)
                    if repuesto_codigo is not None:
                        target_repuesto_codigo = repuesto_codigo.strip().upper() or None
                        sets.append("repuesto_codigo=%s"); params.append(target_repuesto_codigo)
                    if custom_cost is _QUOTE_COST_MISSING:
                        sets.append("costo_u_neto=%s"); params.append(None)
        if custom_cost is not _QUOTE_COST_MISSING:
            resolved_rep_id, resolved_rep_code, _, resolved_rep_costo, resolved_rep_precio, resolved_rep_mult = _resolve_repuesto_data(
                target_repuesto_id,
                target_repuesto_codigo,
            )
            if final_tipo == "repuesto" and custom_cost is None:
                sets.append("costo_u_neto=%s"); params.append(resolved_rep_costo)
                auto_precio = resolved_rep_precio
            else:
                sets.append("costo_u_neto=%s"); params.append(custom_cost)
                if final_tipo == "repuesto" and custom_cost is not None:
                    auto_precio = _calc_quote_item_price_from_cost(
                        custom_cost,
                        repuesto_id=resolved_rep_id or target_repuesto_id,
                        repuesto_codigo=resolved_rep_code or target_repuesto_codigo,
                        repuesto_multiplicador=resolved_rep_mult,
                    )
        if "descripcion" in d and desc_from_rep is None:
            sets.append("descripcion=%s"); params.append((d.get("descripcion") or "").strip())
        if desc_from_rep is not None:
            sets.append("descripcion=%s"); params.append(desc_from_rep)
        if "qty" in d:
            try:
                qv = float(d.get("qty"))
            except (TypeError, ValueError):
                raise ValidationError("qty debe ser numérico")
            #if qv < 0:
                #raise ValidationError("qty no puede ser negativo")
            sets.append("qty=%s"); params.append(qv)
        if "precio_u" in d:
            try:
                pv = float(d.get("precio_u"))
            except (TypeError, ValueError):
                raise ValidationError("precio_u debe ser numérico")
            if pv < 0:
                raise ValidationError("precio_u no puede ser negativo")
            sets.append("precio_u=%s"); params.append(pv)
        elif auto_precio is not _QUOTE_COST_MISSING and auto_precio is not None:
            sets.append("precio_u=%s"); params.append(auto_precio)

        if sets:
            _set_audit_user(request)
            params += [current_quote_id, item_id]
            exec_void(
                f"""
                UPDATE quote_items
                   SET {', '.join(sets)}
                 WHERE quote_id=%s AND id=%s
                """,
                params,
            )
            _refresh_quote_totals(current_quote_id)
        return _quote_response(request, ingreso_id)

    def delete(self, request, ingreso_id: int, item_id: int):
        if technical.available() and q("SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s", [ingreso_id], one=True):
            raise ValidationError("Quitá el artículo desde la intervención técnica y volvé a enviar la carga.")
        require_roles(request, ["jefe", "admin", "jefe_veedor", "tecnico"])
        current = _ensure_current_quote_editable(ingreso_id)
        _set_audit_user(request)
        exec_void(
            """
            DELETE FROM quote_items
             WHERE quote_id=%s AND id=%s
            """,
            [current["id"], item_id],
        )
        _refresh_quote_totals(current["id"])
        return _quote_response(request, ingreso_id)


class QuoteResumenView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, ingreso_id: int):
        require_roles(request, ["jefe", "admin", "jefe_veedor", "tecnico"])
        if technical.available() and q("SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s", [ingreso_id], one=True):
            raise ValidationError("Revisá las horas y la tarifa desde Mano de obra por tiempo.")
        mo = request.data.get("mano_obra")
        if mo is None:
            raise ValidationError("mano_obra requerido")
        try:
            mo = float(mo)
        except (TypeError, ValueError):
            raise ValidationError("mano_obra debe ser numérico")
        if mo < 0:
            raise ValidationError("mano_obra no puede ser negativo")

        current = _ensure_current_quote_editable(ingreso_id)
        qid = current["id"]
        _set_audit_user(request)
        row = q(
            "SELECT id FROM quote_items WHERE quote_id=%s AND tipo='mano_obra' ORDER BY id LIMIT 1",
            [qid],
            one=True,
        )
        if row:
            exec_void(
                "UPDATE quote_items SET qty=1, precio_u=%s, descripcion='Mano de obra' WHERE id=%s",
                [mo, row["id"]],
            )
        else:
            exec_void(
                "INSERT INTO quote_items(quote_id, tipo, descripcion, qty, precio_u) VALUES (%s,'mano_obra','Mano de obra',1,%s)",
                [qid, mo],
            )
        _refresh_quote_totals(qid)
        return _quote_response(request, ingreso_id)


class RechazarPresupuestoView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        if not ensure_rejected_budget_charge_schema():
            raise ValidationError(
                "No se pudo preparar el esquema de cobro para presupuesto rechazado. "
                "Ejecutá 'python manage.py apply_rejected_budget_charge_schema'."
            )
        rechazo_comentario = _clean_optional_note((request.data or {}).get("rechazo_comentario"))
        cobro_neto = _parse_rejected_budget_charge_or_raise(
            (request.data or {}).get("presupuesto_rechazado_cobro_neto"),
            required=True,
        )
        tecnico_a_avisar = None
        with transaction.atomic():
            current = _get_current_quote_row(ingreso_id, for_update=True)
            if not current:
                raise ValidationError("Ingreso no encontrado o sin presupuesto")
            if not _is_emitted_quote_state(current.get("estado")):
                raise ValidationError("Solo se puede rechazar un presupuesto emitido.")
            _set_audit_user(request)
            # Rechazar con la reparación ya hecha deja al técnico con trabajo
            # que hay que desandar, y nadie se lo estaba avisando: el equipo se
            # quedaba en 'reparado' con el presupuesto rechazado.
            ingreso_row = q(
                "SELECT estado, asignado_a FROM ingresos WHERE id=%s",
                [ingreso_id],
                one=True,
            ) or {}
            if _quote_estado_str(ingreso_row.get("estado")).lower() == "reparado":
                tecnico_a_avisar = ingreso_row.get("asignado_a")
            exec_void(
                """
                UPDATE quotes
                   SET estado='rechazado',
                       fecha_rechazado=now(),
                       rechazo_comentario=%s
                 WHERE id=%s
                """,
                [rechazo_comentario, current["id"]],
            )
            # Rechazar también resuelve la OS: sale con "Presupuesto rechazado" y se cobra
            # la revisión, no el presupuesto. Antes el rechazo no tocaba `resolucion`, así
            # que una OS que ya venía marcada 'reparado' se liberaba con esa etiqueta (el
            # modal de salida no vuelve a preguntar si ya hay resolución cargada).
            #
            # No se pisan las otras resoluciones: 'cambio' es un hecho patrimonial que
            # corta el stock al cliente y la emisión del RSS, y 'no_reparado' /
            # 'no_se_encontro_falla' son cierres explícitos por su propio camino, que
            # conviven con un presupuesto rechazado.
            exec_void(
                """
                UPDATE ingresos
                   SET presupuesto_estado='rechazado',
                       presupuesto_rechazado_cobro_neto=%s,
                       presupuesto_rechazado_quote_id=%s,
                       resolucion = CASE
                           WHEN LOWER(COALESCE(resolucion,'')) IN ('', 'reparado')
                               THEN 'presupuesto_rechazado'
                           ELSE resolucion
                       END
                 WHERE id=%s
                """,
                [cobro_neto, current["id"], ingreso_id],
            )

            superseded, ampliacion_motivo = _void_approval_replaced_by(
                current["id"], current.get("version_num"), getattr(request.user, "id", None)
            )
            if superseded:
                # El técnico pudo haber avanzado con lo aprobado: tiene que deshacerlo.
                tecnico_a_avisar = ingreso_row.get("asignado_a")

        if superseded:
            try:
                with transaction.atomic():
                    notify_quote_approved_annulled(
                        ingreso_id,
                        superseded["id"],
                        motivo=ampliacion_motivo,
                        request=request,
                        actor_name=getattr(request.user, "nombre", ""),
                    )
            except Exception:
                logger.exception(
                    "No se pudo avisar a Cobranzas de la aprobación anulada por el rechazo de la ampliación",
                    extra={"ingreso_id": ingreso_id, "quote_id": superseded["id"]},
                )

        if tecnico_a_avisar:
            actor_id = getattr(getattr(request, "user", None), "id", None)
            # Si el que rechaza es el propio técnico asignado ya sabe lo que hizo.
            if int(tecnico_a_avisar) != int(actor_id or 0):
                try:
                    notify_presupuesto_rechazado_reparado(ingreso_id, tecnico_a_avisar)
                except Exception:
                    _clear_transaction_rollback()
                    logger.exception(
                        "No se pudo avisar al técnico que hay que deshacer la reparación",
                        extra={"ingreso_id": ingreso_id, "tecnico_id": tecnico_a_avisar},
                    )
        return _quote_response(request, ingreso_id)


class RevertirRechazoPresupuestoView(APIView):
    """Deja sin efecto un rechazo: el cliente se arrepintió o se cargó por error."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        with transaction.atomic():
            ingreso_row = q(
                "SELECT CAST(estado AS TEXT) AS estado FROM ingresos WHERE id=%s FOR UPDATE",
                [ingreso_id],
                one=True,
            )
            if not ingreso_row:
                raise ValidationError("Ingreso no encontrado")
            current = _get_current_quote_row(ingreso_id, for_update=True)
            if not current or _quote_estado_str(current.get("estado")) != "rechazado":
                raise ValidationError("Solo se puede revertir el rechazo de la versión vigente.")
            if ingreso_row.get("estado") in technical.CLOSED_STATES:
                raise ValidationError("La orden ya está cerrada: no se puede revertir el rechazo.")
            _set_audit_user(request)
            # La versión vuelve a quedar emitida tal como se le envió al cliente, para
            # aprobarla o armar otra. El rechazo queda registrado en la auditoría.
            exec_void(
                "UPDATE quotes SET estado='presupuestado', fecha_rechazado=NULL, rechazo_comentario=NULL WHERE id=%s",
                [current["id"]],
            )
            exec_void(
                """
                UPDATE ingresos
                   SET presupuesto_estado='presupuestado',
                       presupuesto_rechazado_cobro_neto=NULL,
                       presupuesto_rechazado_quote_id=NULL,
                       resolucion = CASE
                           WHEN LOWER(COALESCE(resolucion,'')) = 'presupuesto_rechazado'
                               THEN NULL
                           ELSE resolucion
                       END
                 WHERE id=%s
                """,
                [ingreso_id],
            )
        # Si se le había pedido al técnico deshacer la reparación, ese aviso ya no corresponde.
        try:
            with transaction.atomic():
                resolve_notifications(
                    "presupuesto_rechazado_reparado", entity_type="ingreso", entity_id=ingreso_id
                )
        except Exception:
            logger.exception(
                "No se pudo cerrar el aviso de deshacer la reparación",
                extra={"ingreso_id": ingreso_id},
            )
        return _quote_response(request, ingreso_id)


class QuoteVersionesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        _set_audit_user(request)
        if technical.available() and q("SELECT ingreso_id FROM technical_interventions WHERE ingreso_id=%s", [ingreso_id], one=True):
            technical.new_version(ingreso_id, request.user)
        else:
            _clone_current_quote_version(ingreso_id)
        return _quote_response(request, ingreso_id)


class EmitirPresupuestoView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        q("SELECT id FROM ingresos WHERE id=%s FOR UPDATE", [ingreso_id], one=True)
        autorizado_por = _clean_text_or_default(request.data.get("autorizado_por"), DEFAULT_AUTORIZADO_POR)
        forma_pago = _clean_text_or_default(request.data.get("forma_pago"), "A definir")
        plazo_entrega_txt = _clean_text_or_default(request.data.get("plazo_entrega_txt"), DEFAULT_PLAZO_ENTREGA_TXT)
        garantia_txt = _clean_text_or_default(request.data.get("garantia_txt"), DEFAULT_GARANTIA_TXT)
        mant_oferta_txt = _clean_text_or_default(request.data.get("mant_oferta_txt"), DEFAULT_MANT_OFERTA_TXT)
        existing = _get_current_quote_row(ingreso_id, for_update=True)
        if existing and _is_emitted_quote_state(existing['estado']):
            saved_terms = q("SELECT autorizado_por,forma_pago,plazo_entrega_txt,garantia_txt,mant_oferta_txt FROM quotes WHERE id=%s", [existing['id']], one=True)
            requested_terms = dict(autorizado_por=autorizado_por,forma_pago=forma_pago,plazo_entrega_txt=plazo_entrega_txt,garantia_txt=garantia_txt,mant_oferta_txt=mant_oferta_txt)
            if saved_terms == requested_terms:
                return _quote_response(request, ingreso_id)
            raise ValidationError("La versión ya fue emitida. Creá una nueva versión para cambiar sus condiciones.")
        current = _ensure_current_quote_editable(ingreso_id)
        qid = current["id"]
        technical.validate_issue(ingreso_id, qid, request.data.get("technical_revision"))
        estado_actual = _quote_estado_str(current.get("estado"))
        if estado_actual not in {"pendiente", *EMITTED_QUOTE_STATES}:
            raise ValidationError("Solo se puede emitir la versión vigente cuando está pendiente.")
        _refresh_quote_totals(qid)
        with transaction.atomic():
            _set_audit_user(request)
            exec_void(
                """
                UPDATE quotes
                   SET estado='presupuestado',
                       autorizado_por=%s,
                       forma_pago=%s,
                       plazo_entrega_txt=%s,
                       garantia_txt=%s,
                       mant_oferta_txt=%s,
                       fecha_emitido=now()
                 WHERE id=%s
                """,
                [autorizado_por, forma_pago, plazo_entrega_txt, garantia_txt, mant_oferta_txt, qid],
            )
            exec_void("UPDATE ingresos SET presupuesto_estado='presupuestado' WHERE id=%s", [ingreso_id])
            _sync_quote_repuestos_equipo_assoc(ingreso_id, qid)

        fname, pdf = render_quote_pdf(ingreso_id, quote_id=qid)
        try:
            save_dir = getattr(settings, "QUOTES_SAVE_DIR", None)
            if save_dir and pdf:
                os.makedirs(save_dir, exist_ok=True)
                dest = os.path.join(save_dir, fname)
                with open(dest, "wb") as f:
                    f.write(pdf)
        except Exception:
            pass
        if technical.available() and pdf:
            exec_void("INSERT INTO technical_quote_documents(quote_id,filename,pdf) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", [qid, fname, pdf])
        pdf_url = f"/api/quotes/{ingreso_id}/pdf/?quote_id={qid}"
        exec_void("UPDATE quotes SET pdf_url=%s WHERE id=%s", [pdf_url, qid])
        return _quote_response(request, ingreso_id)


class QuotePdfView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, ingreso_id: int, filename=None, metadata=False):
        require_roles(request, ["jefe", "admin", "jefe_veedor", "tecnico", "recepcion"])
        if not any(user_has_permission(request.user, code) for code in ("action.presupuesto.manage", "action.presupuesto.view_costs", "page.budget_queues")):
            raise PermissionDenied("No autorizado para consultar información comercial.")
        quote_id = _parse_quote_id(request.query_params.get("quote_id"))
        _ensure_current_quote(ingreso_id)
        selected = _get_current_quote_row(ingreso_id) if quote_id is None else _get_quote_row(ingreso_id, quote_id)
        if quote_id is not None and not selected:
            raise ValidationError("La versión solicitada no pertenece a este ingreso.")
        if not selected:
            raise ValidationError("Ingreso no encontrado o sin presupuesto")
        # Un presupuesto emitido desde la carga técnica conserva el PDF que recibió el cliente.
        stored = technical.stored_document(selected['id']) if technical.available() else None
        fname, pdf = stored or render_quote_pdf(ingreso_id, quote_id=selected['id'])
        if not pdf:
            raise ValidationError("Ingreso no encontrado o sin presupuesto")
        canonical_name = quote_document_filename(pdf, fname)
        canonical_url = reverse('quote-pdf-named',kwargs={'ingreso_id':ingreso_id,'filename':canonical_name})
        canonical_url += f"?quote_id={selected['id']}"
        if metadata:
            return Response({'filename':canonical_name,'url':canonical_url})
        if filename is not None and filename != canonical_name:
            return HttpResponseRedirect(canonical_url)
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = content_disposition_header(False, canonical_name)
        resp['Content-Location'] = canonical_url
        return resp


class AprobarPresupuestoView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        qid = None
        was_approved = False
        should_notify_repair_ready = False
        alert_items = []
        with transaction.atomic():
            q("SELECT id FROM ingresos WHERE id=%s FOR UPDATE", [ingreso_id], one=True)
            current = _get_current_quote_row(ingreso_id, for_update=True)
            if not current:
                raise ValidationError("Ingreso no encontrado o sin presupuesto")
            qid = current["id"]
            current_estado = _quote_estado_str(current.get("estado"))
            was_approved = current_estado == "aprobado"
            if current_estado not in {*EMITTED_QUOTE_STATES, "aprobado"}:
                raise ValidationError("Solo se puede aprobar la versión vigente cuando está emitida.")
            _set_audit_user(request)
            if not was_approved:
                exec_void(
                    """
                    UPDATE quotes
                       SET estado='aprobado',
                           fecha_aprobado=now()
                     WHERE id=%s
                    """,
                    [qid],
                )
            has_permite_reparacion = _ingresos_has_permite_reparacion_col()
            permite_reparacion_sql = (
                "COALESCE(permite_reparacion, TRUE) AS permite_reparacion"
                if has_permite_reparacion
                else "TRUE AS permite_reparacion"
            )
            ingreso_row = q(
                f"""
                SELECT estado, motivo, {permite_reparacion_sql}
                  FROM ingresos
                 WHERE id=%s
                 FOR UPDATE
                """,
                [ingreso_id],
                one=True,
            ) or {}
            should_notify_repair_ready = (
                not was_approved
                and _quote_estado_str(ingreso_row.get("estado")).lower() == "reparado"
            )
            bloqueada_por_cotizacion = _motivo_is_cotizacion_equipo(ingreso_row.get("motivo")) and not bool(
                ingreso_row.get("permite_reparacion")
            )
            if bloqueada_por_cotizacion:
                exec_void(
                    """
                    UPDATE ingresos
                       SET presupuesto_estado='aprobado'
                     WHERE id=%s
                    """,
                    [ingreso_id],
                )
            else:
                exec_void(
                    """
                    UPDATE ingresos
                       SET presupuesto_estado='aprobado',
                           estado = CASE
                                      WHEN estado IN ('ingresado','diagnosticado','presupuestado')
                                      THEN 'reparar'
                                      ELSE estado
                                    END
                     WHERE id=%s
                    """,
                    [ingreso_id],
                )

            if not was_approved:
                items = q(
                    """
                    SELECT repuesto_id, SUM(qty) AS qty
                    FROM quote_items
                    WHERE quote_id=%s
                      AND tipo='repuesto'
                      AND repuesto_id IS NOT NULL
                    GROUP BY repuesto_id
                    """,
                    [qid],
                ) or []
                if technical.available():
                    items = technical.approval_stock_delta(ingreso_id, qid)
                for it in items:
                    rep_id = it.get("repuesto_id")
                    if not rep_id:
                        continue
                    qty = money(it.get("qty") or 0)
                    if qty == 0:
                        continue
                    rep_row = q(
                        """
                        SELECT id, codigo, nombre, stock_on_hand, stock_min, ubicacion_deposito
                        FROM catalogo_repuestos
                        WHERE id=%s
                        FOR UPDATE
                        """,
                        [rep_id],
                        one=True,
                    )
                    if not rep_row:
                        continue
                    stock_prev = money(rep_row.get("stock_on_hand") or 0)
                    stock_min = money(rep_row.get("stock_min") or 0)
                    delta = money(-qty)
                    stock_new = money(stock_prev + delta)
                    exec_void(
                        "UPDATE catalogo_repuestos SET stock_on_hand=%s, updated_at=NOW() WHERE id=%s",
                        [stock_new, rep_id],
                    )
                    exec_void(
                        """
                        INSERT INTO repuestos_movimientos
                          (repuesto_id, tipo, qty, stock_prev, stock_new, ref_tipo, ref_id, created_by)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                        """,
                        [rep_id, "egreso_aprobado", delta, stock_prev, stock_new, "quote", qid, request.user.id],
                    )
                    if stock_prev > stock_min and stock_new <= stock_min:
                        alert_items.append({
                            "codigo": rep_row.get("codigo"),
                            "nombre": rep_row.get("nombre"),
                            "stock_on_hand": stock_new,
                            "stock_min": stock_min,
                            "ubicacion_deposito": rep_row.get("ubicacion_deposito"),
                        })

            if not was_approved and technical.available():
                technical.finish_approval(qid)

        if was_approved:
            return _quote_response(request, ingreso_id)

        try:
            row = q(
                """
                SELECT
                  u.id AS tecnico_id,
                  u.email, COALESCE(u.nombre,'') AS tecnico_nombre,
                  c.razon_social AS cliente,
                  COALESCE(b.nombre,'') AS marca,
                  COALESCE(m.nombre,'') AS modelo,
                  COALESCE(m.tipo_equipo,'') AS tipo_equipo,
                  COALESCE(d.numero_serie,'') AS numero_serie,
                  COALESCE(d.numero_interno,'') AS numero_interno
                FROM ingresos t
                LEFT JOIN users   u ON u.id = t.asignado_a
                JOIN devices      d ON d.id = t.device_id
                JOIN customers    c ON c.id = d.customer_id
                LEFT JOIN marcas  b ON b.id = d.marca_id
                LEFT JOIN models  m ON m.id = d.model_id
                WHERE t.id=%s
                """,
                [ingreso_id],
                one=True,
            ) or {}
            if row.get("tecnico_id"):
                try:
                    notify_presupuesto_aprobado(ingreso_id, row.get("tecnico_id"))
                except Exception:
                    _clear_transaction_rollback()
                    logger.exception(
                        "No se pudo crear la notificación de presupuesto aprobado",
                        extra={"ingreso_id": ingreso_id, "tecnico_id": row.get("tecnico_id")},
                    )
            # El aviso al técnico también pasa por su toggle "Mail".
            to_email = next(
                iter(
                    filter_email_recipients_by_preference(
                        "presupuesto_aprobado",
                        [(row.get("email") or "").strip()],
                    )
                ),
                "",
            )
            if to_email:
                os_label = f"OS {str(ingreso_id).zfill(6)}"
                link = _frontend_url(request, f"/ingresos/{ingreso_id}")
                subject = f"{os_label} - Presupuesto aprobado"
                body_lines = [
                    f"Hola {row.get('tecnico_nombre') or ''},",
                    "",
                    f"El presupuesto de la {os_label} fue Aprobado.",
                    "",
                    "Detalle del equipo:",
                    f"- Cliente: {row.get('cliente') or '-'}",
                    f"- Marca/Modelo: {row.get('marca') or '-'} / {row.get('modelo') or '-'}",
                    f"- Tipo: {row.get('tipo_equipo') or '-'}",
                    f"- N° de serie: {row.get('numero_interno') or row.get('numero_serie') or '-'}",
                    "",
                    f"Abrir hoja de servicio: {link}",
                    "",
                    "Aviso automático - no responder a este correo.",
                ]
                body = "\n".join(body_lines)

                def _send_technician_notice():
                    send_mail(
                        subject,
                        body,
                        getattr(settings, "DEFAULT_FROM_EMAIL", None),
                        [to_email],
                        fail_silently=True,
                    )

                dispatch_email_delivery(_send_technician_notice, label=f"presupuesto-aprobado-{ingreso_id}")
        except Exception:
            _clear_transaction_rollback()
            pass

        if should_notify_repair_ready:
            try:
                notify_repair_ready_for_remito(
                    ingreso_id,
                    request=request,
                    actor_name=getattr(request.user, "nombre", ""),
                )
            except Exception:
                _clear_transaction_rollback()
                logger.exception(
                    "No se pudo avisar que la reparación quedó lista para remito",
                    extra={"ingreso_id": ingreso_id},
                )

        if alert_items:
            try:
                _send_stock_min_alerts(alert_items)
            except Exception:
                _clear_transaction_rollback()
                pass

        try:
            fname, pdf = render_quote_pdf(ingreso_id, quote_id=qid)
            save_dir = getattr(settings, "QUOTES_SAVE_DIR", None)
            if save_dir and pdf:
                import os
                os.makedirs(save_dir, exist_ok=True)
                dest = os.path.join(save_dir, fname)
                with open(dest, "wb") as f:
                    f.write(pdf)
        except Exception:
            _clear_transaction_rollback()
            pass

        # Si el equipo es un MG propio, Cobranzas recibe el PDF del presupuesto.
        try:
            notify_quote_mg_approved(
                ingreso_id,
                qid,
                request=request,
                actor_name=getattr(request.user, "nombre", ""),
            )
        except Exception:
            _clear_transaction_rollback()
            logger.exception(
                "No se pudo avisar a Cobranzas del presupuesto de MG aprobado",
                extra={"ingreso_id": ingreso_id, "quote_id": qid},
            )

        _clear_transaction_rollback()
        return _quote_response(request, ingreso_id)


def _return_approved_quote_stock(qid: int, user_id) -> None:
    """Devuelve al stock los repuestos que descontó la aprobación de una versión."""
    items = q(
        """
        SELECT repuesto_id, SUM(qty) AS qty
        FROM quote_items
        WHERE quote_id=%s
          AND tipo='repuesto'
          AND repuesto_id IS NOT NULL
        GROUP BY repuesto_id
        """,
        [qid],
    ) or []
    for it in items:
        rep_id = it.get("repuesto_id")
        if not rep_id:
            continue
        qty = money(it.get("qty") or 0)
        if qty == 0:
            continue

        rep_row = q(
            """
            SELECT id, stock_on_hand
            FROM catalogo_repuestos
            WHERE id=%s
            FOR UPDATE
            """,
            [rep_id],
            one=True,
        )
        if not rep_row:
            continue

        stock_prev = money(rep_row.get("stock_on_hand") or 0)
        delta = money(qty)
        stock_new = money(stock_prev + delta)

        exec_void(
            "UPDATE catalogo_repuestos SET stock_on_hand=%s, updated_at=NOW() WHERE id=%s",
            [stock_new, rep_id],
        )
        exec_void(
            """
            INSERT INTO repuestos_movimientos
              (repuesto_id, tipo, qty, stock_prev, stock_new, ref_tipo, ref_id, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            [rep_id, "ingreso_anulacion_aprobado", delta, stock_prev, stock_new, "quote", qid, user_id],
        )


def _void_approval_replaced_by(rejected_quote_id: int, version_num, user_id):
    """Rechazar una ampliación rechaza todo el presupuesto.

    La versión aprobada que la ampliación reemplazaba deja de valer y sus repuestos
    vuelven al stock. Si el cliente acepta solo una parte, se arma un presupuesto nuevo
    con lo que aprueba. Devuelve la versión anulada y el motivo, o (None, None).
    """
    superseded = technical.superseded_approval(rejected_quote_id)
    if not superseded:
        return None, None
    motivo = (
        f"El cliente rechazó la ampliación (versión {version_num or 1}): "
        "se rechazó todo el presupuesto."
    )
    _return_approved_quote_stock(superseded["id"], user_id)
    if _quote_annulment_columns_available():
        exec_void(
            """
            UPDATE quotes
               SET estado='anulado', stock_applied=FALSE, anulacion_motivo=%s,
                   fecha_anulado=now(), anulado_por=%s
             WHERE id=%s
            """,
            [motivo, user_id, superseded["id"]],
        )
    else:
        exec_void("UPDATE quotes SET estado='anulado', stock_applied=FALSE WHERE id=%s", [superseded["id"]])
    return superseded, motivo


class AnularPresupuestoView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        require_roles_strict(request, ["jefe", "admin", "jefe_suplente"])
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        if not (_annulled_quote_state_available() and _quote_annulment_columns_available()):
            raise ValidationError(
                "La base todavía no tiene el esquema de anulación de presupuestos. Reiniciá "
                "el contenedor (prepare_production_schema lo aplica solo) o corré "
                "'python manage.py apply_quote_anulacion_schema'."
            )
        motivo = _clean_optional_note((request.data or {}).get("motivo"))
        with transaction.atomic():
            row = q(
                """
                SELECT estado, presupuesto_estado
                FROM ingresos
                WHERE id=%s
                FOR UPDATE
                """,
                [ingreso_id],
                one=True,
            )
            if not row:
                raise ValidationError("Ingreso no encontrado")

            current = _get_current_quote_row(ingreso_id, for_update=True)
            if not current:
                raise ValidationError("Ingreso no encontrado o sin presupuesto")
            qid = current["id"]
            current_estado = _quote_estado_str(current.get("estado"))
            if current_estado not in {*EMITTED_QUOTE_STATES, "aprobado"}:
                raise ValidationError("Solo se puede anular cuando la versión vigente está emitida o aprobada.")
            # Un presupuesto aprobado se puede anular aunque la OS ya esté entregada,
            # alquilada, dada de baja o vendida: el error comercial no cambia lo que
            # pasó con el equipo, que conserva su estado. Lo que sí hace falta es el
            # motivo, porque si Cobranzas ya podía facturarlo se le avisa con ese texto.
            if current_estado == "aprobado" and len(motivo or "") < APPROVED_ANNULMENT_REASON_MIN_LENGTH:
                raise ValidationError(
                    "Para anular un presupuesto aprobado describí el error "
                    f"(al menos {APPROVED_ANNULMENT_REASON_MIN_LENGTH} caracteres): "
                    "es lo que se le avisa a Cobranzas."
                )

            _set_audit_user(request)

            if current_estado == "aprobado":
                _return_approved_quote_stock(qid, getattr(request.user, "id", None))

            # La versión anulada se conserva como histórica -con su fecha de
            # emisión, la de aprobación, su PDF y sus ítems- y lo que se edita a
            # partir de acá es una copia nueva. Antes se pisaba esta misma fila y
            # el historial se quedaba sin rastro de lo que se le había mandado al
            # cliente.
            exec_void(
                """
                UPDATE quotes
                   SET estado='anulado',
                       anulacion_motivo=%s,
                       fecha_anulado=now(),
                       anulado_por=%s
                 WHERE id=%s
                """,
                [motivo, getattr(request.user, "id", None), qid],
            )
            replacement_id = _clone_quote_version(qid)
            if technical.available():
                exec_void("UPDATE quotes SET stock_applied=FALSE WHERE id=%s", [qid])
                if current_estado != 'aprobado':
                    previous_approval = q("SELECT id FROM quotes WHERE ingreso_id=%s AND estado='aprobado' ORDER BY version_num DESC,id DESC LIMIT 1", [ingreso_id], one=True)
                    exec_void("UPDATE quotes SET supersedes_quote_id=%s WHERE id=%s", [previous_approval['id'] if previous_approval else None,replacement_id])
                # El reemplazo conserva lo presupuestado (horas revisadas, bonificación y
                # precio final): recalcularlo desde la carga técnica podía fallar o perder
                # lo acordado, y en una OS cerrada ya no se puede volver a enviar.
                technical.copy_quote(qid, replacement_id)
                _refresh_quote_totals(replacement_id)
            if current_estado == "aprobado":
                exec_void(
                    """
                    UPDATE ingresos
                       SET presupuesto_estado='pendiente',
                           estado=CASE
                                    WHEN estado='reparar' THEN 'diagnosticado'
                                    ELSE estado
                                  END
                     WHERE id=%s
                    """,
                    [ingreso_id],
                )
            else:
                exec_void("UPDATE ingresos SET presupuesto_estado='pendiente' WHERE id=%s", [ingreso_id])

        aviso_cobranzas = None
        if current_estado == "aprobado":
            # En su propio savepoint: si el aviso falla, la anulación ya escrita no se
            # pierde y la transacción del request sigue usable para la respuesta.
            try:
                with transaction.atomic():
                    aviso_cobranzas = notify_quote_approved_annulled(
                        ingreso_id,
                        qid,
                        motivo=motivo,
                        request=request,
                        actor_name=getattr(request.user, "nombre", ""),
                    )
            except Exception:
                logger.exception(
                    "No se pudo avisar a Cobranzas de la anulación del presupuesto aprobado",
                    extra={"ingreso_id": ingreso_id, "quote_id": qid},
                )
                aviso_cobranzas = {"notified": False, "skipped": "error"}

        response = _quote_response(request, ingreso_id)
        if aviso_cobranzas is not None:
            response.data["aviso_cobranzas"] = aviso_cobranzas
        return response

class NoAplicaPresupuestoView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        if not user_has_permission(request.user, "action.presupuesto.manage"):
            raise PermissionDenied("Se requiere permiso para administrar presupuestos.")
        ingreso = q("SELECT id FROM ingresos WHERE id=%s", [ingreso_id], one=True)
        if not ingreso:
            raise ValidationError("Ingreso no encontrado")
        with transaction.atomic():
            _ensure_current_quote(ingreso_id)
            current = _get_current_quote_row(ingreso_id, for_update=True)
            if not current:
                raise ValidationError("Ingreso no encontrado o sin presupuesto")
            if (current.get("estado") or "").strip() != "pendiente":
                raise ValidationError("Solo se puede marcar 'No aplica' sobre una versión vigente pendiente.")
            _set_audit_user(request)
            exec_void(
                """
                UPDATE quotes
                   SET estado='no_aplica',
                       fecha_emitido=NULL,
                       fecha_aprobado=NULL,
                       fecha_rechazado=NULL,
                       rechazo_comentario=NULL,
                       pdf_url=NULL
                 WHERE id=%s
                """,
                [current["id"]],
            )
            exec_void("UPDATE ingresos SET presupuesto_estado='no_aplica' WHERE id=%s", [ingreso_id])

        # Con el taller terminado y el presupuesto resuelto, un equipo propio ya no espera
        # nada: su lugar es la estantería de alquiler, que es lo que "Listos para liberar"
        # es para los equipos de clientes. El pase va fuera de la transacción porque toca
        # Bejerman y no debe poder tumbar el 'No aplica' que ya quedó escrito.
        if ingreso_is_ready_for_rental_shelf(ingreso_id):
            move_ingreso_to_rental_shelf(
                ingreso_id,
                actor_user_id=getattr(getattr(request, "user", None), "id", None)
                or getattr(request, "user_id", None),
            )
        return _quote_response(request, ingreso_id)


class QuitarNoAplicaPresupuestoView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, ingreso_id: int):
        require_roles_strict(request, ["jefe", "admin", "jefe_suplente"])
        ingreso = q("SELECT id FROM ingresos WHERE id=%s", [ingreso_id], one=True)
        if not ingreso:
            raise ValidationError("Ingreso no encontrado")
        with transaction.atomic():
            _ensure_current_quote(ingreso_id)
            current = _get_current_quote_row(ingreso_id, for_update=True)
            if not current:
                raise ValidationError("Ingreso no encontrado o sin presupuesto")
            if (current.get("estado") or "").strip() != "no_aplica":
                raise ValidationError("Solo se puede quitar cuando la versión vigente está en 'no_aplica'.")
            _set_audit_user(request)
            exec_void(
                """
                UPDATE quotes
                   SET estado='pendiente',
                       fecha_emitido=NULL,
                       fecha_aprobado=NULL,
                       fecha_rechazado=NULL,
                       rechazo_comentario=NULL,
                       pdf_url=NULL
                 WHERE id=%s
                """,
                [current["id"]],
            )
            exec_void("UPDATE ingresos SET presupuesto_estado='pendiente' WHERE id=%s", [ingreso_id])
        return _quote_response(request, ingreso_id)


__all__ = [
    'marcar_quote_no_aplica',
    'QuoteDetailView',
    'QuoteItemsView',
    'QuoteItemDetailView',
    'QuoteResumenView',
    'RechazarPresupuestoView',
    'QuoteVersionesView',
    'EmitirPresupuestoView',
    'QuotePdfView',
    'AprobarPresupuestoView',
    'AnularPresupuestoView',
    'NoAplicaPresupuestoView',
    'QuitarNoAplicaPresupuestoView',
]

