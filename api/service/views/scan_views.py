import logging
import re

from django.db import connection
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .helpers import q, require_roles, _set_audit_user, os_label
from .mg_state import resolve_mg_flags
from ..mg_codes import normalize_mg_code, sql_mg_key
from ..bejerman_companies import company_for_key
from ..ingreso_duplicados import (
    INGRESO_ESTADOS_NO_BLOQUEAN_ALTA,
    bloqueo_por_os_abierta,
    ingreso_es_de_hoy,
    ingreso_esta_abierto,
)
from ..bejerman_sales import (
    bejerman_sale_response,
    find_latest_sale_by_serial_any_company,
    lookup_and_cache_sale_by_serial,
)
from ..bejerman_sdk import BejermanSDKClient, is_bejerman_sales_query_schema_message


logger = logging.getLogger(__name__)


def _ingreso_en_curso(row: dict | None) -> bool:
    return ingreso_esta_abierto(row)


def _normalize_ingreso_summary(
    row: dict | None,
    ingreso_en_curso: bool | None = None,
    fecha_ingreso_nueva=None,
):
    if not row:
        return row
    if row.get("fecha_ingreso") is None and row.get("fecha_creacion") is not None:
        row["fecha_ingreso"] = row.get("fecha_creacion")
    row["ingreso_en_curso"] = _ingreso_en_curso(row) if ingreso_en_curso is None else bool(ingreso_en_curso)
    row["ingreso_hoy"] = ingreso_es_de_hoy(row)
    # Con esto el autocompletado frena al operador antes de que cargue el equipo por segunda
    # vez: la OS abierta es de la misma entrada o sigue viva en el taller. Es la misma regla
    # que aplican la validación del remito y el alta (`bloqueo_por_os_abierta`).
    row["reingreso_bloqueo"] = (
        (bloqueo_por_os_abierta(row, fecha_ingreso_nueva) or "") if row["ingreso_en_curso"] else ""
    )
    row["os"] = os_label(row.get("id"))
    row.pop("fecha_creacion", None)
    return row


def _customer_match_by_name(name: str):
    name = (name or "").strip()
    if not name:
        return None
    if _has_customer_alias_column():
        return q(
            """
            SELECT id, COALESCE(razon_social,'') AS razon_social,
                   COALESCE(cod_empresa,'') AS cod_empresa,
                   COALESCE(telefono,'') AS telefono
              FROM customers
             WHERE LOWER(razon_social)=LOWER(%s)
                OR LOWER(COALESCE(alias_interno,''))=LOWER(%s)
             ORDER BY CASE WHEN LOWER(razon_social)=LOWER(%s) THEN 0 ELSE 1 END, id
             LIMIT 1
            """,
            [name, name, name],
            one=True,
        )
    return q(
        """
        SELECT id, COALESCE(razon_social,'') AS razon_social,
               COALESCE(cod_empresa,'') AS cod_empresa,
               COALESCE(telefono,'') AS telefono
          FROM customers
         WHERE LOWER(razon_social)=LOWER(%s)
         LIMIT 1
        """,
        [name],
        one=True,
    )


def _has_customer_alias_column() -> bool:
    try:
        if connection.vendor == "postgresql":
            row = q(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_name='customers'
                   AND column_name='alias_interno'
                   AND table_schema = ANY(current_schemas(true))
                 LIMIT 1
                """,
                one=True,
            )
            return bool(row)
        with connection.cursor() as cur:
            columns = connection.introspection.get_table_description(cur, "customers")
        return any(getattr(col, "name", None) == "alias_interno" for col in columns)
    except Exception:
        return False


def _rental_return_customer(device: dict | None, ingreso: dict | None):
    device = device or {}
    ingreso = ingreso or {}
    rental_name = (ingreso.get("alquiler_a") or device.get("alquiler_a") or "").strip()
    if not rental_name:
        return None
    estado = str(ingreso.get("estado") or "").strip().lower()
    is_rented = bool(ingreso.get("alquilado")) or bool(device.get("alquilado")) or estado == "alquilado"
    if not is_rented:
        return None

    customer = _customer_match_by_name(rental_name) or {}
    return {
        "id": customer.get("id"),
        "razon_social": customer.get("razon_social") or rental_name,
        "cod_empresa": customer.get("cod_empresa") or "",
        "telefono": customer.get("telefono") or "",
        "alquiler_a": rental_name,
    }


def _parse_ingreso_id(raw: str):
    value = (raw or "").strip()
    if not value:
        return None, None
    match = re.search(r"(?:^|[/-])ingresos(?:[/-])(\d+)", value, re.IGNORECASE)
    if match:
        return int(match.group(1)), "url"
    match = re.search(r"\bOS\s*#?\s*(\d{1,9})\b", value, re.IGNORECASE)
    if match:
        return int(match.group(1)), "os"
    match = re.search(r"(?:ingreso_id|ingreso)=(\d+)", value, re.IGNORECASE)
    if match:
        return int(match.group(1)), "query"
    if value.isdigit():
        return int(value), "numeric"
    return None, None


def _fetch_ingreso_summary(ingreso_id: int):
    # El escáner es la otra pantalla desde la que se entrega. Sin las columnas del cambio
    # sólo veía `resolucion`: no sabía qué equipo hay que entregar (pedía una serie a
    # ciegas) ni podía distinguir una parte de pago, en la que no sale ningún equipo.
    # El dueño va por el mismo motivo: detrás de 'Particular' o 'MG BIO' el mostrador no veía
    # de quién es el equipo que está entregando.
    from .ingresos_views import _owner_list_select_sql, _swap_list_select_sql

    return _normalize_ingreso_summary(q(
        f"""
        SELECT
          t.id,
          t.estado,
          t.presupuesto_estado,
          t.resolucion,
          {_swap_list_select_sql()}
          COALESCE(t.fecha_ingreso, t.fecha_creacion) AS fecha_ingreso,
          t.fecha_creacion,
          t.fecha_entrega,
          COALESCE(t.equipo_variante,'') AS equipo_variante,
          t.device_id,
          c.id AS customer_id,
          {_owner_list_select_sql()}
          COALESCE(c.razon_social,'') AS razon_social,
          COALESCE(c.cod_empresa,'') AS cod_empresa,
          COALESCE(c.telefono,'') AS telefono,
          COALESCE(d.numero_serie,'') AS numero_serie,
          COALESCE(d.numero_interno,'') AS numero_interno,
          d.marca_id,
          COALESCE(b.nombre,'') AS marca,
          d.model_id,
          COALESCE(m.nombre,'') AS modelo,
          COALESCE(m.tipo_equipo,'') AS tipo_equipo
        FROM ingresos t
        JOIN devices d ON d.id = t.device_id
        JOIN customers c ON c.id = d.customer_id
        LEFT JOIN marcas b ON b.id = d.marca_id
        LEFT JOIN models m ON m.id = d.model_id
        WHERE t.id = %s
        """,
        [ingreso_id],
        one=True,
    ))


def _has_mg_schema() -> bool:
    try:
        if connection.vendor == "postgresql":
            row = q(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_name='devices'
                   AND column_name='mg_estado'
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
             WHERE table_name='devices'
               AND column_name='mg_estado'
             LIMIT 1
            """,
            one=True,
        )
        return bool(row)
    except Exception:
        return False


def _fetch_device_by_code(raw: str, mg_select_sql: str, device_id=None):
    """Equipos que responden a ese código.

    Devuelve ``(elegido, ns_key, candidatos)``. Desde que ``devices`` es único por número de
    serie **más** tipo de equipo, un mismo número puede traer dos equipos distintos: el
    calentador humidificador no tiene serie propia y entra con la del CPAP con el que vino.
    Antes esto era un ``LIMIT 1`` que elegía cualquiera de los dos en silencio, y el
    autocompletado llenaba la pantalla con el equipo equivocado.

    ``device_id`` fija cuál de los candidatos se quiere, para cuando el operador ya eligió.
    """

    raw = (raw or "").strip()
    if not raw:
        return None, None, []
    ns_key = re.sub(r"[\s-]+", "", raw).upper()
    # Criterio único de número interno (`mg_codes`): "MG1678", "MG 1678" y "MG 001678" traen el
    # mismo equipo, esté guardado de la forma que esté.
    es_codigo_mg = normalize_mg_code(raw) is not None

    wh = []
    params = []
    if ns_key:
        wh.append("REPLACE(REPLACE(UPPER(COALESCE(d.numero_serie,'')),' ',''),'-','') = %s")
        params.append(ns_key)
    if es_codigo_mg:
        wh.append(f"{sql_mg_key('d.numero_interno')} = {sql_mg_key('%s')}")
        params.append(raw)
        wh.append(f"{sql_mg_key('d.numero_serie')} = {sql_mg_key('%s')}")
        params.append(raw)
    if not wh:
        return None, ns_key, []

    where_sql = " OR ".join(wh)
    sql = f"""
        SELECT
          d.id,
          d.customer_id,
          COALESCE(c.razon_social,'') AS customer_nombre,
          COALESCE(c.cod_empresa,'') AS customer_cod,
          COALESCE(c.telefono,'') AS customer_telefono,
          d.marca_id,
          COALESCE(b.nombre,'') AS marca,
          d.model_id,
          COALESCE(m.nombre,'') AS modelo,
          COALESCE(NULLIF(d.tipo_equipo,''), m.tipo_equipo, '') AS tipo_equipo,
          COALESCE(d.numero_serie,'') AS numero_serie,
          COALESCE(d.numero_interno,'') AS numero_interno,
          COALESCE(d.variante,'') AS variante,
          COALESCE(d.propietario_nombre, d.propietario, '') AS propietario_nombre,
          COALESCE(d.propietario_contacto, '') AS propietario_contacto,
          COALESCE(d.propietario_doc, '') AS propietario_doc,
          COALESCE(d.alquilado, false) AS alquilado,
          COALESCE(d.alquiler_a, '') AS alquiler_a,
          {mg_select_sql}
        FROM devices d
        LEFT JOIN customers c ON c.id = d.customer_id
        LEFT JOIN marcas b ON b.id = d.marca_id
        LEFT JOIN models m ON m.id = d.model_id
        WHERE ({where_sql})
        ORDER BY LOWER(TRIM(COALESCE(NULLIF(d.tipo_equipo,''), m.tipo_equipo, ''))), d.id
    """
    rows = q(sql, params) or []
    if device_id:
        # El operador ya eligió: se respeta su elección, pero sólo entre los equipos que de
        # verdad responden a este código.
        elegido = next((row for row in rows if int(row.get("id") or 0) == int(device_id)), None)
        if elegido:
            return elegido, ns_key, rows
    return (rows[0] if rows else None), ns_key, rows


def _device_candidate_summary(row: dict, selected_id) -> dict:
    """Lo justo para que alguien pueda decidir cuál de los dos equipos es el que tiene enfrente."""

    return {
        "id": row.get("id"),
        "tipo_equipo": row.get("tipo_equipo") or "",
        "marca": row.get("marca") or "",
        "modelo": row.get("modelo") or "",
        "variante": row.get("variante") or "",
        "numero_serie": row.get("numero_serie") or "",
        "numero_interno": row.get("numero_interno") or "",
        "customer_nombre": row.get("customer_nombre") or "",
        "selected": int(row.get("id") or 0) == int(selected_id or 0),
    }


def _fetch_ingreso_en_curso(device_id: int, fecha_ingreso_nueva=None):
    # Un ingreso 'liberado' entra por acá, así que desde el escaneo del equipo también se
    # entrega: necesita los mismos datos del cambio y del dueño que el escaneo de la OS.
    from .ingresos_views import _owner_list_select_sql, _swap_list_select_sql

    return _normalize_ingreso_summary(q(
        f"""
        SELECT
          t.id,
          t.estado,
          t.presupuesto_estado,
          t.resolucion,
          {_swap_list_select_sql()}
          {_owner_list_select_sql()}
          COALESCE(t.alquilado, false) AS alquilado,
          COALESCE(t.alquiler_a, '') AS alquiler_a,
          COALESCE(t.fecha_ingreso, t.fecha_creacion) AS fecha_ingreso,
          t.fecha_creacion,
          t.fecha_entrega,
          (SELECT MAX(e.ts) FROM ingreso_events e WHERE e.ingreso_id = t.id) AS ultimo_movimiento,
          COALESCE(t.equipo_variante,'') AS equipo_variante,
          COALESCE(c.razon_social,'') AS razon_social,
          COALESCE(d.numero_serie,'') AS numero_serie,
          COALESCE(d.numero_interno,'') AS numero_interno,
          COALESCE(b.nombre,'') AS marca,
          COALESCE(m.nombre,'') AS modelo,
          COALESCE(m.tipo_equipo,'') AS tipo_equipo
        FROM ingresos t
        JOIN devices d ON d.id = t.device_id
        JOIN customers c ON c.id = d.customer_id
        LEFT JOIN marcas b ON b.id = d.marca_id
        LEFT JOIN models m ON m.id = d.model_id
        WHERE t.device_id = %s
          AND t.estado NOT IN ('entregado','alquilado','baja','vendido_pendiente_entrega','vendido_entregado')
        ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
        LIMIT 1
        """,
        [device_id],
        one=True,
    ), ingreso_en_curso=True, fecha_ingreso_nueva=fecha_ingreso_nueva)


def _fetch_last_ingreso(device_id: int):
    return _normalize_ingreso_summary(q(
        """
        SELECT
          t.id,
          t.estado,
          t.presupuesto_estado,
          COALESCE(t.alquilado, false) AS alquilado,
          COALESCE(t.alquiler_a, '') AS alquiler_a,
          COALESCE(t.fecha_ingreso, t.fecha_creacion) AS fecha_ingreso,
          t.fecha_creacion,
          t.fecha_entrega,
          COALESCE(t.equipo_variante,'') AS equipo_variante,
          COALESCE(c.razon_social,'') AS razon_social,
          COALESCE(d.numero_serie,'') AS numero_serie,
          COALESCE(d.numero_interno,'') AS numero_interno,
          COALESCE(b.nombre,'') AS marca,
          COALESCE(m.nombre,'') AS modelo,
          COALESCE(m.tipo_equipo,'') AS tipo_equipo
        FROM ingresos t
        JOIN devices d ON d.id = t.device_id
        JOIN customers c ON c.id = d.customer_id
        LEFT JOIN marcas b ON b.id = d.marca_id
        LEFT JOIN models m ON m.id = d.model_id
        WHERE t.device_id = %s
        ORDER BY COALESCE(t.fecha_ingreso, t.fecha_creacion) DESC, t.id DESC
        LIMIT 1
        """,
        [device_id],
        one=True,
    ))


def _company_key_from_request(request) -> str:
    raw = (
        request.GET.get("company_key")
        or request.GET.get("companyKey")
        or request.GET.get("empresa_bejerman")
        or ""
    )
    company = company_for_key(raw, default="SEPID")
    return company.key if company else "SEPID"


def _find_sale_for_new_device(serial: str, user_id: int | None = None, company_key: str | None = None):
    company = company_for_key(company_key, default="SEPID")
    normalized_company_key = company.key if company else "SEPID"
    sale_payload = find_latest_sale_by_serial_any_company(
        serial,
        preferred_company_key=normalized_company_key,
    )
    if sale_payload.get("found"):
        return sale_payload
    try:
        return lookup_and_cache_sale_by_serial(
            BejermanSDKClient(company_key=normalized_company_key, actor_user_id=user_id),
            serial,
        )
    except Exception as exc:
        logger.warning(
            "scan_bejerman_sale_lookup_failed",
            exc_info=True,
            extra={"serial": serial, "company_key": normalized_company_key},
        )
        if is_bejerman_sales_query_schema_message(str(exc)):
            lookup_error = (
                "No se encontró el equipo en NEXORA. No se pudo consultar una venta asociada en Bejerman "
                "por un error interno del servicio. "
                "Podés completar los datos del equipo manualmente o reintentar en unos minutos."
            )
        else:
            lookup_error = (
                "No se encontró el equipo en NEXORA. No se pudo consultar una venta asociada en Bejerman "
                "en este momento. "
                "Podés completar los datos del equipo manualmente o reintentar en unos minutos."
            )
        return {
            "found": False,
            "source": "bejerman_sale_live",
            "lookup_error": lookup_error,
        }


class ScanLookupView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_roles(request, ["tecnico", "jefe", "jefe_veedor", "admin", "recepcion"])
        _set_audit_user(request)
        code = (request.GET.get("code") or "").strip()
        if not code:
            return Response({"detail": "code requerido"}, status=400)
        company_key = _company_key_from_request(request)
        try:
            requested_device_id = int(request.GET.get("device_id") or 0) or None
        except (TypeError, ValueError):
            requested_device_id = None

        ingreso_id, source = _parse_ingreso_id(code)
        if ingreso_id:
            ingreso = _fetch_ingreso_summary(ingreso_id)
            if ingreso:
                return Response({
                    "kind": "ingreso",
                    "source": source,
                    "raw": code,
                    "ingreso": ingreso,
                })
            if source != "numeric":
                return Response({
                    "kind": "none",
                    "source": source,
                    "raw": code,
                    "detail": "Ingreso no encontrado",
                })

        has_mg_schema = _has_mg_schema()
        if has_mg_schema:
            mg_select_sql = """
              COALESCE(d.mg_estado, 'activo') AS mg_estado,
              d.mg_inactivo_desde AS mg_inactivo_desde,
              d.mg_venta_fecha AS mg_venta_fecha,
              COALESCE(d.mg_venta_factura_numero,'') AS mg_venta_factura_numero,
              COALESCE(d.mg_venta_remito_numero,'') AS mg_venta_remito_numero,
              COALESCE(d.mg_venta_observaciones,'') AS mg_venta_observaciones,
              d.mg_venta_usuario_id AS mg_venta_usuario_id
            """
        else:
            mg_select_sql = """
              'activo' AS mg_estado,
              NULL AS mg_inactivo_desde,
              NULL AS mg_venta_fecha,
              '' AS mg_venta_factura_numero,
              '' AS mg_venta_remito_numero,
              '' AS mg_venta_observaciones,
              NULL AS mg_venta_usuario_id
            """

        device, ns_key, device_candidates = _fetch_device_by_code(
            code, mg_select_sql, device_id=requested_device_id
        )
        if not device:
            user_id = getattr(getattr(request, "user", None), "id", None) or getattr(request, "user_id", None)
            sale_payload = _find_sale_for_new_device(code, user_id=user_id, company_key=company_key)
            sale_response = bejerman_sale_response(code, ns_key, sale_payload or {}, create_customer=True)
            if sale_response:
                return Response(sale_response)
            return Response({
                "kind": "none",
                "companyKey": company_key,
                "source": source or "serial",
                "raw": code,
                "normalized": code,
                "normalized_key": ns_key,
                "bejerman_lookup_error": (sale_payload or {}).get("lookup_error") if isinstance(sale_payload, dict) else None,
            })

        # La fecha que el operador puso al ingreso nuevo: la OS abierta del mismo día (o
        # posterior) es la misma entrada. Sin fecha, cuenta hoy.
        ingreso_en_curso = _fetch_ingreso_en_curso(
            device["id"], fecha_ingreso_nueva=(request.GET.get("fecha_ingreso") or "").strip() or None
        )
        last_ingreso = ingreso_en_curso or _fetch_last_ingreso(device["id"])

        mg_owner = q(
            "SELECT id FROM customers WHERE LOWER(razon_social) LIKE %s ORDER BY id ASC LIMIT 1",
            ["%mg%bio%"],
            one=True,
        )
        mg_owner_id = mg_owner["id"] if mg_owner else None
        flags = resolve_mg_flags(device, mg_owner_id)

        sale_payload = find_latest_sale_by_serial_any_company(
            device.get("numero_serie") or code,
            preferred_company_key=company_key,
        )
        sale_response = bejerman_sale_response(
            device.get("numero_serie") or code,
            ns_key,
            sale_payload or {},
            create_customer=False,
        )

        # `kind` sigue siendo "device" y `device` sigue trayendo uno solo: los consumidores que
        # ya existen (el lector de QR) no tienen que saber nada de esto. Lo nuevo es la lista:
        # quien pueda preguntar cuál de los dos es, que pregunte.
        return Response({
            "kind": "device",
            "companyKey": company_key,
            "source": source or "serial",
            "raw": code,
            "normalized": code,
            "normalized_key": ns_key,
            "device": device,
            "ingreso": last_ingreso,
            "rental_return_customer": _rental_return_customer(device, last_ingreso),
            "flags": flags,
            "bejerman_sale": (sale_response or {}).get("suggestion"),
            "ambiguous": len(device_candidates) > 1 and not requested_device_id,
            "device_candidates": [
                _device_candidate_summary(row, device["id"]) for row in device_candidates
            ],
        })


__all__ = ["ScanLookupView"]
