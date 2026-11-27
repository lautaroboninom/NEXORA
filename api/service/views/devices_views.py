import re
from contextlib import nullcontext
from datetime import datetime

from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from ..permissions import MappedPermissionGuard, require_permission
from ..patrimonial_notifications import notify_patrimonial_email
from ..bejerman_companies import (
    DEFAULT_INGRESS_COMPANY_KEY,
    list_ingress_companies,
    require_company,
)
from ..bejerman_sdk import (
    BejermanSdkConfigError,
    BejermanSdkResponseError,
    BejermanSdkUnavailable,
)
from ..bejerman_sync import (
    BejermanBlockedError,
    _mg_owner_customer_id,
    enqueue_stock_val_to_stl_for_device,
)
from .helpers import (
    q,
    exec_void,
    exec_returning,
    ensure_default_locations,
    require_roles,
    _fetchall_dicts,
    _set_audit_user,
)
from .mg_state import normalize_mg, resolve_mg_flags
from ..mg_codes import MG_CODE_PATTERN, MG_CODE_RE, MG_KEY_SQL, normalize_mg_input, sql_is_mg_code, sql_mg_key
from .tipo_equipo_utils import sentence_case_tipo_equipo, tipo_equipo_key


def _has_mg_schema() -> bool:
    try:
        # Estas detecciones son opcionales y se invocan dentro de endpoints
        # atómicos. Un savepoint evita que una falla de introspección deshaga una
        # edición que luego termina respondiendo correctamente.
        with (transaction.atomic() if connection.in_atomic_block else nullcontext()):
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


def _has_table_column(table_name: str, column_name: str, *, strict: bool = False) -> bool:
    try:
        with (transaction.atomic() if connection.in_atomic_block else nullcontext()):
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
        if strict:
            raise
        return False


def _has_mg_sale_extended_schema() -> bool:
    return _has_table_column("devices", "mg_venta_customer_id") and _has_table_column(
        "devices", "mg_venta_numero_alternativo"
    )


def _has_mg_events_extended_schema() -> bool:
    return _has_table_column("device_mg_events", "venta_customer_id") and _has_table_column(
        "device_mg_events", "venta_numero_alternativo"
    )


def _mg_owner_customer_id():
    row = q(
        "SELECT id FROM customers WHERE LOWER(razon_social) LIKE %s ORDER BY id ASC LIMIT 1",
        ["%mg%bio%"],
        one=True,
    )
    return row.get("id") if row else None


def _parse_sale_datetime(raw):
    if raw is None or str(raw).strip() == "":
        return timezone.now()
    if isinstance(raw, datetime):
        dt = raw
    else:
        s = str(raw).strip()
        s_norm = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = parse_datetime(s_norm) or parse_datetime(s)
        if not dt:
            d = parse_date(s)
            if d:
                dt = datetime(d.year, d.month, d.day, 0, 0, 0)
    if not dt:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


MG_PREFIXES = ("MG", "NM", "NV", "CE")

# El número interno se compara con la clave de `mg_codes` (`MG_KEY_SQL`, importada arriba), el
# criterio único de NEXORA: mayúsculas, un espacio y sin ceros a la izquierda, para que `mg1234`,
# `MG 1234` y `MG 001234` den lo mismo. Estos alias quedan porque los importan el alta masiva, la
# carga masiva de partidas y sus tests.
MG_KEY_PATTERN = MG_CODE_PATTERN
_MG_CANONICAL_RE = MG_CODE_RE


def _normalize_mg(numero_interno: str) -> str:
    """Forma canónica del número interno: `MG 1234`.

    `MG1234`, `mg 1234`, `MG 001678` y `1234` son la misma etiqueta escrita distinto, y hasta
    ahora se guardaban tal cual: dos fichas del mismo equipo convivían sin que nada avisara,
    porque las comparaciones exactas (y el índice `uq_devices_numint_norm`, que espera
    `XX ####`) las veían como distintas. Normalizar al escribir hace que el valor guardado y
    el que compara la base sean literalmente el mismo.

    Lo que no encaja en el patrón numérico (`MG SM-004`) se deja como está, salvo el prefijo,
    que va en mayúsculas: no es un código canónico y forzarlo sería inventar un número que
    nadie escribió.

    Es la regla única de `mg_codes.normalize_mg_input`, la misma que aplica el trigger de la base.
    """
    return normalize_mg_input(numero_interno)


def _fetch_device_editable(device_id: int):
    return q(
        """
        SELECT
          d.id,
          d.customer_id,
          COALESCE(c.razon_social,'') AS customer_nombre,
          COALESCE(c.cod_empresa,'') AS cod_empresa,
          d.marca_id,
          d.model_id,
          COALESCE(b.nombre,'') AS marca,
          COALESCE(m.nombre,'') AS modelo,
          COALESCE(NULLIF(d.tipo_equipo,''), NULLIF(m.tipo_equipo,''), '') AS tipo_equipo,
          COALESCE(NULLIF(d.variante,''), NULLIF(m.variante,''), '') AS variante,
          COALESCE(d.numero_serie,'') AS numero_serie,
          COALESCE(d.numero_interno,'') AS numero_interno,
          d.ubicacion_id,
          COALESCE(loc.nombre,'') AS ubicacion_nombre,
          COALESCE(d.alquilado,false) AS alquilado,
          COALESCE(d.alquiler_a,'') AS alquiler_a
        FROM devices d
        LEFT JOIN customers c ON c.id = d.customer_id
        LEFT JOIN marcas b ON b.id = d.marca_id
        LEFT JOIN models m ON m.id = d.model_id
        LEFT JOIN locations loc ON loc.id = d.ubicacion_id
        WHERE d.id=%s
        """,
        [device_id],
        one=True,
    )


class DeviceIdentificadoresView(APIView):
    """
    Obtiene y corrige datos clave de un equipo existente.
    Mantiene compatibilidad con PATCH parcial de numero_serie/numero_interno.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, device_id: int):
        require_roles(request, ["jefe", "jefe_veedor", "admin", "tecnico"])
        dev = _fetch_device_editable(device_id)
        if not dev:
            return Response({"detail": "Device inexistente"}, status=404)
        return Response({"ok": True, "device": dev})

    @transaction.atomic
    def patch(self, request, device_id: int):
        require_roles(request, ["jefe", "jefe_veedor", "admin", "tecnico"])
        _set_audit_user(request)
        data = request.data or {}
        if not isinstance(data, dict):
            return Response({"detail": "Payload invalido"}, status=400)

        dev = _fetch_device_editable(device_id)
        if not dev:
            return Response({"detail": "Device inexistente"}, status=404)

        editable_keys = {
            "customer_id",
            "tipo_equipo",
            "marca_id",
            "model_id",
            "variante",
            "numero_serie",
            "numero_interno",
            "ubicacion_id",
            "alquilado",
            "alquiler_a",
        }
        if not any(key in data for key in editable_keys):
            return Response({"detail": "No se enviaron cambios"}, status=400)

        next_customer_id = int(dev.get("customer_id") or 0)
        next_marca_id = _parse_int_or_none(dev.get("marca_id"))
        next_model_id = _parse_int_or_none(dev.get("model_id"))
        next_ubicacion_id = _parse_int_or_none(dev.get("ubicacion_id"))
        next_tipo_equipo = (dev.get("tipo_equipo") or "").strip()
        next_variante = (dev.get("variante") or "").strip()
        next_numero_serie = (dev.get("numero_serie") or "").strip()
        next_numero_interno = (dev.get("numero_interno") or "").strip()
        next_alquilado = bool(dev.get("alquilado"))
        next_alquiler_a = (dev.get("alquiler_a") or "").strip()

        if "customer_id" in data:
            parsed_customer_id = _parse_int_or_none(data.get("customer_id"))
            if not parsed_customer_id:
                return Response({"detail": "customer_id requerido"}, status=400)
            next_customer_id = parsed_customer_id

        if "marca_id" in data:
            next_marca_id = _parse_int_or_none(data.get("marca_id"))
        if "model_id" in data:
            next_model_id = _parse_int_or_none(data.get("model_id"))
        if "ubicacion_id" in data:
            next_ubicacion_id = _parse_int_or_none(data.get("ubicacion_id"))
        if "tipo_equipo" in data:
            tipo_input = str(data.get("tipo_equipo") or "").strip()
            # Reenviar un tipo histórico no debe reformatearlo al editar otros campos.
            # Las correcciones que cambian su clave SQL se validan antes de escribir.
            if tipo_input.lower() != next_tipo_equipo.lower():
                next_tipo_equipo = sentence_case_tipo_equipo(tipo_input)
        if "variante" in data:
            next_variante = (data.get("variante") or "").strip()
        if "numero_serie" in data:
            next_numero_serie = (data.get("numero_serie") or "").strip()
        if "numero_interno" in data:
            mg_input = _normalize_mg(data.get("numero_interno") or "")
            # El barrido de MG deja pendientes los formatos históricos que colisionan.
            # Si sigue siendo el mismo MG, conservar el valor evita activar el trigger
            # de normalización al guardar una ubicación u otro dato de esa ficha.
            if mg_input != _normalize_mg(next_numero_interno):
                next_numero_interno = mg_input
        if "alquilado" in data:
            next_alquilado = bool(_parse_bool_or_default(data.get("alquilado"), next_alquilado))
        if "alquiler_a" in data:
            next_alquiler_a = (data.get("alquiler_a") or "").strip()
        if not next_alquilado:
            next_alquiler_a = ""

        customer = q("SELECT id FROM customers WHERE id=%s", [next_customer_id], one=True)
        if not customer:
            return Response({"detail": "Institucion/cliente inexistente"}, status=404)

        model_marca_id = None
        if next_model_id:
            model = q("SELECT id, marca_id FROM models WHERE id=%s", [next_model_id], one=True)
            if not model:
                return Response({"detail": "model_id inexistente"}, status=400)
            model_marca_id = int(model.get("marca_id") or 0) if model.get("marca_id") is not None else None

        if next_marca_id:
            marca = q("SELECT id FROM marcas WHERE id=%s", [next_marca_id], one=True)
            if not marca:
                return Response({"detail": "marca_id inexistente"}, status=400)

        if next_model_id and model_marca_id:
            if next_marca_id and int(next_marca_id) != int(model_marca_id):
                return Response({"detail": "model_id no pertenece a marca_id"}, status=400)
            if not next_marca_id:
                next_marca_id = int(model_marca_id)

        if next_ubicacion_id:
            loc = q("SELECT id FROM locations WHERE id=%s", [next_ubicacion_id], one=True)
            if not loc:
                return Response({"detail": "ubicacion_id inexistente"}, status=400)

        # La identidad es la serie más el tipo, incluyendo el tipo heredado del modelo.
        # Reenviar los identificadores al editar otros datos no debe bloquear la ficha por
        # duplicados históricos. También se comprueban correcciones de tildes o espacios:
        # el índice SQL distingue esas variantes aunque semánticamente sean el mismo tipo.
        ns_key = next_numero_serie.replace(" ", "").replace("-", "").upper()
        tipo_key = tipo_equipo_key(next_tipo_equipo)
        tipo_sql_key = next_tipo_equipo.strip().lower()
        current_ns_key = (
            (dev.get("numero_serie") or "").strip().replace(" ", "").replace("-", "").upper()
        )
        current_tipo_sql_key = (dev.get("tipo_equipo") or "").strip().lower()
        if next_numero_serie and (ns_key, tipo_sql_key) != (current_ns_key, current_tipo_sql_key):
            candidates = q(
                """
                SELECT d.id,
                       COALESCE(NULLIF(d.tipo_equipo,''), NULLIF(m.tipo_equipo,''), '') AS tipo_equipo
                  FROM devices d
                  LEFT JOIN models m ON m.id = d.model_id
                 WHERE REPLACE(REPLACE(UPPER(d.numero_serie),' ',''),'-','') = %s
                   AND d.id <> %s
                 ORDER BY d.id
                """,
                [ns_key, device_id],
            ) or []
            other = next(
                (row for row in candidates if tipo_equipo_key(row.get("tipo_equipo")) == tipo_key),
                None,
            )
            if other:
                return Response(
                    {
                        "detail": (
                            "El número de serie ya está asignado a otro equipo del mismo tipo. "
                            "Dos equipos pueden compartir el número de serie sólo si son de "
                            "tipos distintos."
                        ),
                        "conflict_type": "NS_DUPLICATE",
                        "conflict_device_id": other["id"],
                        "current_device_id": device_id,
                        "numero_serie_input": next_numero_serie,
                        "tipo_equipo_input": next_tipo_equipo,
                    },
                    status=400,
                )

        if (
            "numero_interno" in data
            and next_numero_interno
            and _normalize_mg(dev.get("numero_interno") or "") != _normalize_mg(next_numero_interno)
        ):
            if connection.vendor == "postgresql":
                # Mismo criterio que el alta: el espacio y los ceros a la izquierda son
                # formato, no identidad. Si acá se comparara con otra regla, el alta y la
                # edición discreparían sobre qué es un duplicado.
                conflict = q(
                    f"""
                    SELECT id
                      FROM devices
                     WHERE id <> %s
                       AND numero_interno ~* '{MG_KEY_PATTERN}'
                       AND {MG_KEY_SQL.format(col="numero_interno")} = {MG_KEY_SQL.format(col="%s")}
                     LIMIT 1
                    """,
                    [device_id, next_numero_interno],
                    one=True,
                )
            else:
                conflict = q(
                    "SELECT id FROM devices WHERE id <> %s AND numero_interno = %s LIMIT 1",
                    [device_id, next_numero_interno],
                    one=True,
                )
            if conflict:
                return Response(
                    {
                        "detail": "El número interno ya está asignado a otro equipo.",
                        "conflict_type": "MG_DUPLICATE",
                        "conflict_device_id": conflict["id"],
                        "current_device_id": device_id,
                        "numero_interno_input": next_numero_interno,
                    },
                    status=400,
                )

        updates = []
        params = []

        if int(dev.get("customer_id") or 0) != int(next_customer_id):
            updates.append("customer_id = %s")
            params.append(next_customer_id)

        cur_marca_id = _parse_int_or_none(dev.get("marca_id"))
        if cur_marca_id != next_marca_id:
            updates.append("marca_id = %s")
            params.append(next_marca_id)

        cur_model_id = _parse_int_or_none(dev.get("model_id"))
        if cur_model_id != next_model_id:
            updates.append("model_id = %s")
            params.append(next_model_id)

        cur_ubicacion_id = _parse_int_or_none(dev.get("ubicacion_id"))
        if cur_ubicacion_id != next_ubicacion_id:
            updates.append("ubicacion_id = %s")
            params.append(next_ubicacion_id)

        if (dev.get("tipo_equipo") or "").strip() != next_tipo_equipo:
            updates.append("tipo_equipo = NULLIF(%s,'')")
            params.append(next_tipo_equipo)

        if (dev.get("variante") or "").strip() != next_variante:
            updates.append("variante = NULLIF(%s,'')")
            params.append(next_variante)

        if (dev.get("numero_serie") or "").strip() != next_numero_serie:
            updates.append("numero_serie = NULLIF(%s,'')")
            params.append(next_numero_serie)

        if (dev.get("numero_interno") or "").strip() != next_numero_interno:
            updates.append("numero_interno = NULLIF(%s,'')")
            params.append(next_numero_interno)

        if bool(dev.get("alquilado")) != bool(next_alquilado):
            updates.append("alquilado = %s")
            params.append(bool(next_alquilado))

        if (dev.get("alquiler_a") or "").strip() != next_alquiler_a:
            updates.append("alquiler_a = NULLIF(%s,'')")
            params.append(next_alquiler_a)

        if not updates:
            return Response({"detail": "No se enviaron cambios"}, status=400)

        params.append(device_id)
        sql = "UPDATE devices SET " + ", ".join(updates) + " WHERE id=%s"
        exec_void(sql, params)
        if "numero_serie" in data and _has_table_column("bejerman_sync_jobs", "device_id"):
            exec_void(
                """
                UPDATE bejerman_sync_jobs
                   SET numero_serie = NULLIF(%s, ''),
                       updated_at = CURRENT_TIMESTAMP
                 WHERE device_id = %s
                   AND status IN ('pending', 'failed', 'blocked')
                   AND sync_type NOT IN ('stock_entry_str', 'stock_exit_rts')
                """,
                [next_numero_serie, device_id],
            )
        if (
            "numero_serie" in data
            or "numero_interno" in data
            or "tipo_equipo" in data
            or "marca_id" in data
            or "model_id" in data
            or "variante" in data
        ):
            exec_void(
                """
                UPDATE preventivo_revision_items i
                   SET serie_snapshot = COALESCE(d.numero_serie, ''),
                       interno_snapshot = COALESCE(d.numero_interno, '')
                  FROM devices d,
                       preventivo_revisiones r
                 WHERE d.id = %s
                   AND i.device_id = d.id
                   AND r.id = i.revision_id
                   AND r.estado = 'borrador'
                """,
                [device_id],
            )
        return Response({"ok": True})


class DevicesListView(APIView):
    """
    Listado de devices (equipos) con info de propiedad (MG/propio), último cliente
    y datos básicos de identificación. Solo visible para roles de sistema.
    """

    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def get(self, request):
        require_roles(request, ["jefe", "jefe_veedor", "admin", "tecnico"])
        q_raw = (request.GET.get("q") or "").strip()
        propiedad_raw = (request.GET.get("propiedad") or "").strip().lower()
        # Compatibilidad con enlaces previos: un MG vendido es propiedad del cliente.
        if propiedad_raw == "mg_historico":
            propiedad_raw = "cliente"
        tipo_equipo_raw = (request.GET.get("tipo_equipo") or "").strip()
        marca_id_raw = (request.GET.get("marca_id") or "").strip()
        modelo_raw = (request.GET.get("modelo") or "").strip()
        ubicacion_id_raw = (request.GET.get("ubicacion_id") or "").strip()
        propio_raw = (request.GET.get("propio") or "").strip().lower()
        alquilado_raw = (request.GET.get("alquilado") or "").strip().lower()
        preventivo_estado_raw = (request.GET.get("preventivo_estado") or "").strip().lower()
        con_plan_raw = (request.GET.get("con_plan") or "").strip().lower()
        sort_raw = (request.GET.get("sort") or "").strip()
        page_raw = (request.GET.get("page") or "").strip()
        page_size_raw = (request.GET.get("page_size") or "").strip()

        page = int(page_raw) if page_raw.isdigit() and int(page_raw) > 0 else 1
        try:
            page_size = int(page_size_raw) if page_size_raw else 0
        except Exception:
            page_size = 0
        if page_size < 0:
            page_size = 0
        if page_size > 0:
            page_size = min(page_size, 500)

        has_preventivos = bool(
            q(
                """
                SELECT 1
                  FROM information_schema.tables
                 WHERE table_schema='public'
                   AND table_name='preventivo_planes'
                """,
                one=True,
            )
        )
        has_mg_schema = _has_mg_schema()
        has_mg_sale_extended = _has_mg_sale_extended_schema()
        mg_sale_customer_join = (
            "LEFT JOIN customers c_mg_sale ON c_mg_sale.id = d.mg_venta_customer_id"
            if has_mg_sale_extended
            else "LEFT JOIN customers c_mg_sale ON 1=0"
        )

        if preventivo_estado_raw and preventivo_estado_raw not in ("sin_plan", "sin_fecha", "al_dia", "proximo", "vencido"):
            return Response({"detail": "preventivo_estado inválido"}, status=400)
        if propiedad_raw and propiedad_raw not in ("mg", "cliente"):
            return Response({"detail": "propiedad inválida"}, status=400)

        marca_id_val = _parse_int_or_none(marca_id_raw)
        ubicacion_id_val = _parse_int_or_none(ubicacion_id_raw)

        con_plan_val = None
        if con_plan_raw in ("1", "true", "yes", "y", "t"):
            con_plan_val = True
        elif con_plan_raw in ("0", "false", "no", "n", "f"):
            con_plan_val = False

        if has_preventivos:
            from_sql = f"""
                FROM devices d
                LEFT JOIN customers c ON c.id = d.customer_id
                LEFT JOIN marcas b ON b.id = d.marca_id
                LEFT JOIN models m ON m.id = d.model_id
                LEFT JOIN locations loc ON loc.id = d.ubicacion_id
                {mg_sale_customer_join}
                LEFT JOIN LATERAL (
                  SELECT i.id AS ingreso_id,
                         i.estado::text AS estado,
                         COALESCE(i.fecha_ingreso, i.fecha_creacion) AS fecha_ingreso
                    FROM ingresos i
                   WHERE i.device_id = d.id
                   ORDER BY COALESCE(i.fecha_ingreso, i.fecha_creacion) DESC, i.id DESC
                   LIMIT 1
                ) lasti ON TRUE
                LEFT JOIN LATERAL (
                  SELECT
                    p.id,
                    p.periodicidad_valor,
                    p.periodicidad_unidad::text AS periodicidad_unidad,
                    p.aviso_anticipacion_dias,
                    p.ultima_revision_fecha,
                    p.proxima_revision_fecha
                  FROM preventivo_planes p
                  WHERE p.scope_type='device'
                    AND p.device_id=d.id
                    AND p.activa=true
                  ORDER BY p.id DESC
                  LIMIT 1
                ) pp ON TRUE
            """
        else:
            from_sql = f"""
                FROM devices d
                LEFT JOIN customers c ON c.id = d.customer_id
                LEFT JOIN marcas b ON b.id = d.marca_id
                LEFT JOIN models m ON m.id = d.model_id
                LEFT JOIN locations loc ON loc.id = d.ubicacion_id
                {mg_sale_customer_join}
                LEFT JOIN LATERAL (
                  SELECT i.id AS ingreso_id,
                         i.estado::text AS estado,
                         COALESCE(i.fecha_ingreso, i.fecha_creacion) AS fecha_ingreso
                    FROM ingresos i
                   WHERE i.device_id = d.id
                   ORDER BY COALESCE(i.fecha_ingreso, i.fecha_creacion) DESC, i.id DESC
                   LIMIT 1
                ) lasti ON TRUE
            """

        with connection.cursor() as cur:
            # Identificar id de cliente propio (MG BIO) si existe
            cur.execute(
                "SELECT id FROM customers WHERE LOWER(razon_social) LIKE %s ORDER BY id ASC LIMIT 1",
                ["%mg%bio%"],
            )
            row_mg_owner = cur.fetchone()
            mg_owner_id = row_mg_owner[0] if row_mg_owner else None

            wh, params = [], []
            if q_raw:
                like = f"%{q_raw}%"
                has_customer_alias = _has_table_column("customers", "alias_interno")
                clauses = [
                    "LOWER(COALESCE(d.numero_serie,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(d.numero_interno,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(c.razon_social,'')) LIKE LOWER(%s)",
                    *(["LOWER(COALESCE(c.alias_interno,'')) LIKE LOWER(%s)"] if has_customer_alias else []),
                    "LOWER(COALESCE(b.nombre,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(m.nombre,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(NULLIF(d.tipo_equipo,''), NULLIF(m.tipo_equipo,''), '')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(NULLIF(d.variante,''), NULLIF(m.variante,''), '')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(d.propietario_nombre,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(d.propietario_contacto,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(d.propietario_doc,'')) LIKE LOWER(%s)",
                    "LOWER(COALESCE(loc.nombre,'')) LIKE LOWER(%s)",
                ]
                if has_mg_sale_extended:
                    clauses.append("LOWER(COALESCE(d.mg_venta_numero_alternativo,'')) LIKE LOWER(%s)")
                wh.append("(" + " OR ".join(clauses) + ")")
                params.extend([like] * len(clauses))

            mg_code_sql = f"({sql_is_mg_code('d.numero_interno')} OR {sql_is_mg_code('d.numero_serie')})"
            mg_estado_sql = "COALESCE(d.mg_estado, 'activo')" if has_mg_schema else "'activo'"
            if mg_owner_id:
                active_mg_sql = f"((d.customer_id = %s OR {mg_code_sql}) AND {mg_estado_sql} <> 'inactivo_venta')"
                active_mg_params = [mg_owner_id]
            else:
                active_mg_sql = f"({mg_code_sql} AND {mg_estado_sql} <> 'inactivo_venta')"
                active_mg_params = []

            if propiedad_raw == "mg":
                wh.append(active_mg_sql)
                params.extend(active_mg_params)
            elif propiedad_raw == "cliente":
                wh.append(f"(NOT {active_mg_sql})")
                params.extend(active_mg_params)

            if tipo_equipo_raw:
                wh.append("LOWER(TRIM(COALESCE(NULLIF(d.tipo_equipo,''), NULLIF(m.tipo_equipo,''), ''))) = LOWER(TRIM(%s))")
                params.append(tipo_equipo_raw)
            if marca_id_val:
                wh.append("d.marca_id = %s")
                params.append(marca_id_val)
            if modelo_raw:
                like_modelo = f"%{modelo_raw}%"
                wh.append(
                    "("
                    "LOWER(COALESCE(m.nombre,'')) LIKE LOWER(%s) OR "
                    "LOWER(COALESCE(NULLIF(d.variante,''), NULLIF(m.variante,''), '')) LIKE LOWER(%s)"
                    ")"
                )
                params.extend([like_modelo, like_modelo])
            if ubicacion_id_val:
                wh.append("d.ubicacion_id = %s")
                params.append(ubicacion_id_val)

            if propio_raw in ("1", "true", "yes", "y", "t"):
                wh.append(f"({sql_is_mg_code('d.numero_interno')} OR {sql_is_mg_code('d.numero_serie')})")
            if alquilado_raw in ("1", "true", "yes", "y", "t"):
                wh.append("COALESCE(d.alquilado,false) = true")
            elif alquilado_raw in ("0", "false", "no", "n"):
                wh.append("COALESCE(d.alquilado,false) = false")

            if has_preventivos:
                if con_plan_val is True:
                    wh.append("pp.id IS NOT NULL")
                elif con_plan_val is False:
                    wh.append("pp.id IS NULL")

                if preventivo_estado_raw == "sin_plan":
                    wh.append("pp.id IS NULL")
                elif preventivo_estado_raw == "vencido":
                    wh.append("pp.id IS NOT NULL AND pp.proxima_revision_fecha IS NOT NULL AND CURRENT_DATE > pp.proxima_revision_fecha")
                elif preventivo_estado_raw == "proximo":
                    wh.append(
                        "pp.id IS NOT NULL "
                        "AND pp.proxima_revision_fecha IS NOT NULL "
                        "AND CURRENT_DATE <= pp.proxima_revision_fecha "
                        "AND (CURRENT_DATE + (COALESCE(pp.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= pp.proxima_revision_fecha"
                    )
                elif preventivo_estado_raw == "sin_fecha":
                    wh.append("pp.id IS NOT NULL AND pp.proxima_revision_fecha IS NULL")
                elif preventivo_estado_raw == "al_dia":
                    wh.append(
                        "pp.id IS NOT NULL AND ("
                        "pp.proxima_revision_fecha IS NULL OR ("
                        "CURRENT_DATE <= pp.proxima_revision_fecha AND "
                        "(CURRENT_DATE + (COALESCE(pp.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date < pp.proxima_revision_fecha"
                        "))"
                    )
            else:
                # Sin esquema preventivo aplicado: todo se considera sin plan.
                if con_plan_val is True:
                    wh.append("1=0")
                if preventivo_estado_raw in ("vencido", "proximo", "al_dia"):
                    wh.append("1=0")

            where_sql = (" WHERE " + " AND ".join(wh)) if wh else ""

            mg_status_sql = "COALESCE(d.mg_estado, 'activo')" if has_mg_schema else "'activo'"
            mg_owner_sql = "FALSE"
            if mg_owner_id is not None:
                mg_owner_sql = f"d.customer_id = {int(mg_owner_id)}"
            mg_code_sql = f"({sql_is_mg_code('d.numero_interno')} OR {sql_is_mg_code('d.numero_serie')})"
            property_sort_sql = f"""
                CASE
                  WHEN {mg_status_sql} <> 'inactivo_venta' AND (({mg_owner_sql}) OR ({mg_code_sql})) THEN 0
                  ELSE 1
                END
            """
            sort_map = {
                "id": "d.id",
                "ns": "NULLIF(LOWER(BTRIM(COALESCE(d.numero_serie, d.numero_interno, ''))), '')",
                "mg": "NULLIF(LOWER(BTRIM(COALESCE(d.numero_interno, ''))), '')",
                "marca": "NULLIF(LOWER(BTRIM(COALESCE(b.nombre, ''))), '')",
                "modelo": "NULLIF(LOWER(BTRIM(COALESCE(m.nombre, ''))), '')",
                "cliente": "NULLIF(LOWER(BTRIM(COALESCE(c.razon_social, ''))), '')",
                "ubicacion": "NULLIF(LOWER(BTRIM(COALESCE(loc.nombre, ''))), '')",
                "propiedad": property_sort_sql,
                "alquiler": "COALESCE(d.alquilado, FALSE)",
            }
            if has_preventivos:
                sort_map.update(
                    {
                        "preventivo_ultima": "pp.ultima_revision_fecha",
                        "preventivo_proxima": "pp.proxima_revision_fecha",
                        "preventivo_estado": (
                            "CASE "
                            "WHEN pp.id IS NULL THEN 0 "
                            "WHEN pp.proxima_revision_fecha IS NOT NULL AND CURRENT_DATE > pp.proxima_revision_fecha THEN 1 "
                            "WHEN pp.proxima_revision_fecha IS NOT NULL AND (CURRENT_DATE + (COALESCE(pp.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= pp.proxima_revision_fecha THEN 2 "
                            "ELSE 3 END"
                        ),
                    }
                )
            else:
                sort_map.update(
                    {
                        "preventivo_ultima": "d.id",
                        "preventivo_proxima": "d.id",
                        "preventivo_estado": "0",
                    }
                )
            descending = sort_raw.startswith("-")
            sort_field = sort_raw[1:] if descending else sort_raw
            sort_expression = sort_map.get(sort_field)
            if sort_expression:
                direction = "DESC" if descending else "ASC"
                order_sql = f"{sort_expression} {direction} NULLS LAST, d.id {direction}"
            else:
                order_sql = "d.id DESC"

            limit_sql = ""
            limit_params = []
            overfetch = 0
            if page_size > 0:
                overfetch = 1
                limit_sql = " LIMIT %s OFFSET %s"
                limit_params.extend([page_size + overfetch, max(0, (page - 1) * page_size)])

            if has_preventivos:
                preventivo_select_sql = """
                  pp.id AS preventivo_plan_id,
                  pp.periodicidad_valor AS preventivo_periodicidad_valor,
                  pp.periodicidad_unidad AS preventivo_periodicidad_unidad,
                  pp.observaciones AS preventivo_observaciones,
                  pp.ultima_revision_fecha AS preventivo_ultima_revision,
                  pp.proxima_revision_fecha AS preventivo_proxima_revision,
                  pp.aviso_anticipacion_dias AS preventivo_aviso_dias,
                  (CASE
                    WHEN pp.id IS NULL THEN 'sin_plan'
                    WHEN pp.proxima_revision_fecha IS NOT NULL AND CURRENT_DATE > pp.proxima_revision_fecha THEN 'vencido'
                    WHEN pp.proxima_revision_fecha IS NOT NULL
                         AND (CURRENT_DATE + (COALESCE(pp.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= pp.proxima_revision_fecha
                         THEN 'proximo'
                    WHEN pp.proxima_revision_fecha IS NULL THEN 'sin_fecha'
                    ELSE 'al_dia'
                  END) AS preventivo_estado,
                  (CASE
                    WHEN pp.proxima_revision_fecha IS NULL THEN NULL
                    ELSE (pp.proxima_revision_fecha - CURRENT_DATE)
                  END) AS preventivo_dias_restantes
                """
            else:
                preventivo_select_sql = """
                  NULL::integer AS preventivo_plan_id,
                  NULL::integer AS preventivo_periodicidad_valor,
                  NULL::text AS preventivo_periodicidad_unidad,
                  NULL::date AS preventivo_ultima_revision,
                  NULL::date AS preventivo_proxima_revision,
                  NULL::integer AS preventivo_aviso_dias,
                  'sin_plan'::text AS preventivo_estado,
                  NULL::integer AS preventivo_dias_restantes
                """

            if has_mg_schema and has_mg_sale_extended:
                mg_select_sql = """
                  COALESCE(d.mg_estado, 'activo') AS mg_estado,
                  d.mg_inactivo_desde AS mg_inactivo_desde,
                  d.mg_venta_fecha AS mg_venta_fecha,
                  COALESCE(d.mg_venta_factura_numero,'') AS mg_venta_factura_numero,
                  COALESCE(d.mg_venta_remito_numero,'') AS mg_venta_remito_numero,
                  COALESCE(d.mg_venta_observaciones,'') AS mg_venta_observaciones,
                  d.mg_venta_usuario_id AS mg_venta_usuario_id,
                  d.mg_venta_customer_id AS mg_venta_customer_id,
                  COALESCE(c_mg_sale.razon_social,'') AS mg_venta_customer_nombre,
                  COALESCE(d.mg_venta_numero_alternativo,'') AS mg_venta_numero_alternativo,
                """
            else:
                mg_select_sql = """
                  'activo' AS mg_estado,
                  NULL AS mg_inactivo_desde,
                  NULL AS mg_venta_fecha,
                  '' AS mg_venta_factura_numero,
                  '' AS mg_venta_remito_numero,
                  '' AS mg_venta_observaciones,
                  NULL AS mg_venta_usuario_id,
                  NULL AS mg_venta_customer_id,
                  '' AS mg_venta_customer_nombre,
                  '' AS mg_venta_numero_alternativo,
                """

            sql = f"""
                SELECT
                  d.id,
                  d.customer_id,
                  COALESCE(c.razon_social,'') AS customer_nombre,
                  d.marca_id,
                  d.model_id,
                  COALESCE(b.nombre,'') AS marca,
                  COALESCE(m.nombre,'') AS modelo,
                  COALESCE(d.numero_serie,'') AS numero_serie,
                  COALESCE(d.numero_interno,'') AS numero_interno,
                  COALESCE(NULLIF(d.tipo_equipo,''), NULLIF(m.tipo_equipo,''), '') AS tipo_equipo,
                  COALESCE(NULLIF(d.variante,''), NULLIF(m.variante,''), '') AS variante,
                  d.garantia_vence,
                  COALESCE(d.alquilado,false) AS alquilado,
                  COALESCE(d.alquiler_a,'') AS alquiler_a,
                  d.ubicacion_id,
                  COALESCE(loc.nombre,'') AS ubicacion_nombre,
                  d.propietario,
                  d.propietario_nombre,
                  d.propietario_contacto,
                  d.propietario_doc,
                  {mg_select_sql}
                  lasti.ingreso_id AS last_ingreso_id,
                  COALESCE(lasti.estado, '') AS last_ingreso_estado,
                  NULL::integer AS last_customer_id,
                  ''::text AS last_customer_nombre,
                  lasti.fecha_ingreso AS last_fecha_ingreso,
                  {preventivo_select_sql}
                {from_sql}
                {where_sql}
                ORDER BY {order_sql}
                {limit_sql}
            """
            cur.execute(sql, params + limit_params)
            rows = _fetchall_dicts(cur)
            for row in rows:
                row.update(resolve_mg_flags(row, mg_owner_id))

        with connection.cursor() as cur2:
            cur2.execute(
                f"""
                SELECT COUNT(*)
                {from_sql}
                {where_sql}
                """,
                params,
            )
            total_count = int(cur2.fetchone()[0] or 0)

        if page_size == 0:
            return Response({"items": rows, "total_count": total_count})
        has_next = False
        if len(rows) > page_size:
            has_next = True
            rows = rows[:page_size]
        return Response({
            "items": rows,
            "page": page,
            "page_size": page_size,
            "has_next": bool(has_next),
            "total_count": total_count,
        })

def _parse_int_or_none(raw):
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except Exception:
        return None


def _parse_bool_or_default(raw, default=False):
    if raw is None:
        return bool(default)
    if isinstance(raw, bool):
        return raw
    txt = str(raw).strip().lower()
    if txt in ("1", "true", "yes", "y", "t", "si", "s"):
        return True
    if txt in ("0", "false", "no", "n", "f"):
        return False
    return bool(default)


RENTAL_SHELF_LOCATION_NAME = "Estantería de Alquiler"


def _rental_shelf_location_id():
    """Id de la estantería de alquiler, resuelto por nombre.

    Los ids de `locations` son datos de instancia (en producción la ubicación '-' es la 10),
    así que clavar un número acá funcionaría en dev y mandaría los equipos a cualquier lado
    en producción. Mismo patrón que el pase automático a la estantería en ingresos_views.
    """
    ensure_default_locations()
    row = q(
        "SELECT id FROM locations WHERE LOWER(nombre) = LOWER(%s) LIMIT 1",
        [RENTAL_SHELF_LOCATION_NAME],
        one=True,
    )
    return row.get("id") if row else None


def _bejerman_company_key_or_default(raw):
    try:
        return require_company(raw or DEFAULT_INGRESS_COMPANY_KEY).key
    except ValueError:
        return None


# Depósitos de donde puede venir un equipo propio nuevo para la estantería: VAL (central) y SAR
# (Sarmiento). Hasta el 10/09/2026 el alta usaba sólo la lista del cambio de equipo y SAR quedaba
# afuera; esa lista se suma pero no se amplía, para no cambiar de rebote dónde busca el cambio de
# equipo la unidad que entrega.
ALTA_PROPIO_SOURCE_DEPOSITS = ("VAL", "SAR")


def _alta_propio_source_deposits() -> list[str]:
    # Import diferido, como en DeviceStockCandidatosView: `ingresos_views` es pesado.
    from .ingresos_views import _swap_source_deposits

    return list(dict.fromkeys([*ALTA_PROPIO_SOURCE_DEPOSITS, *_swap_source_deposits()]))


class DeviceStockCandidatosView(APIView):
    """Unidades del stock real de Bejerman que se pueden dar de alta como equipo propio.

    El alta de un equipo nuevo arranca por la partida que ya está en el depósito central: la
    serie se toma de ahí, no se tipea. Es la misma lista que usa el cambio de equipo —stock
    real, filtrado a artículos de equipo, con el artículo mapeado a marca/modelo—, pero sin
    colgar de una orden de servicio, porque acá no hay ninguna.
    """

    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    def get(self, request):
        # Import diferido: `ingresos_views` es pesado y sólo hace falta cuando alguien abre
        # el buscador de stock.
        from .ingresos_views import _swap_stock_candidates

        company_key = _bejerman_company_key_or_default(
            request.GET.get("empresa") or request.GET.get("company_key")
        )
        if not company_key:
            return Response({"detail": "Empresa Bejerman no válida"}, status=400)

        disponibles = _alta_propio_source_deposits()
        pedido = (request.GET.get("deposito") or "").strip().upper()
        depositos = [pedido] if pedido else disponibles
        term = (request.GET.get("q") or "").strip()

        actor_user_id = getattr(getattr(request, "user", None), "id", None) or getattr(
            request, "user_id", None
        )
        try:
            items = _swap_stock_candidates(company_key, actor_user_id, depositos, term)
        except (BejermanSdkConfigError, BejermanSdkUnavailable, BejermanSdkResponseError) as exc:
            # Sin Bejerman no hay lista posible: se dice por qué, en vez de mostrar vacío.
            return Response({"detail": str(exc), "conflict_type": "BEJERMAN_UNAVAILABLE"}, status=502)

        return Response(
            {
                "items": items,
                "depositos": disponibles,
                "deposito": depositos[0] if len(depositos) == 1 else "",
                "empresa": company_key,
                "empresas": [
                    {"key": company.key, "label": company.label}
                    for company in list_ingress_companies()
                    if not company.is_test
                ],
            }
        )


class DeviceDirectCreateView(APIView):
    """
    Alta directa de equipo en tabla devices sin generar un ingreso.
    Pensado para equipos bajo tutela del servicio técnico instalados en instituciones.

    Con `propio` marcado el alta es la de un equipo nuestro nuevo para el parque de alquiler:
    queda a nombre de MG BIO, en la estantería, y encola la transferencia de stock que lo deja
    en STL —sin ese movimiento el equipo no figura como disponible y, si igual se alquila, el
    RTA deja STL en negativo en silencio.
    """

    permission_classes = [permissions.IsAuthenticated, MappedPermissionGuard]

    @transaction.atomic
    def post(self, request):
        require_roles(request, ["jefe", "jefe_veedor", "admin"])
        _set_audit_user(request)
        data = request.data or {}

        propio = bool(_parse_bool_or_default(data.get("propio"), False))
        if propio:
            # El alta propia mueve stock real a STL: pide su propio permiso, aparte del alta
            # de equipos de clientes que la matriz habilita para esta vista.
            require_permission(request, "action.devices_preventivos.create_own")

        customer_id = _parse_int_or_none(data.get("customer_id"))
        if propio:
            # Un equipo propio es de MG BIO por definición: el cliente no se elige. Es el
            # mismo dueño que reconocen los ruteos de stock (`_is_mg_owner_customer`).
            customer_id = _mg_owner_customer_id()
            if not customer_id:
                return Response(
                    {
                        "detail": (
                            "No hay un cliente MG BIO cargado en el sistema: sin él no se puede "
                            "registrar un equipo propio."
                        ),
                        "conflict_type": "MG_OWNER_MISSING",
                    },
                    status=400,
                )
        if not customer_id:
            return Response({"detail": "customer_id requerido"}, status=400)
        customer = q(
            "SELECT id FROM customers WHERE id=%s",
            [customer_id],
            one=True,
        )
        if not customer:
            return Response({"detail": "Institución/cliente inexistente"}, status=404)

        marca_id = _parse_int_or_none(data.get("marca_id"))
        model_id = _parse_int_or_none(data.get("model_id"))
        ubicacion_id = _parse_int_or_none(data.get("ubicacion_id"))

        company_key = None
        stock_deposito = ""
        if propio:
            company_key = _bejerman_company_key_or_default(
                data.get("empresa") or data.get("company_key")
            )
            if not company_key:
                return Response({"detail": "Empresa Bejerman no válida"}, status=400)
            stock_deposito = (data.get("stock_deposito") or "").strip().upper()
            # Disponible para alquiler = ubicación de estantería ∩ stock en STL. Dejar la
            # ubicación en blanco haría el equipo invisible aunque el stock quede bien.
            ubicacion_id = _rental_shelf_location_id()
            if not ubicacion_id:
                return Response(
                    {
                        "detail": (
                            f"No existe la ubicación «{RENTAL_SHELF_LOCATION_NAME}»: "
                            "no se puede dejar el equipo en la estantería de alquiler."
                        ),
                        "conflict_type": "RENTAL_SHELF_MISSING",
                    },
                    status=400,
                )

        if marca_id:
            marca = q("SELECT id FROM marcas WHERE id=%s", [marca_id], one=True)
            if not marca:
                return Response({"detail": "marca_id inexistente"}, status=400)

        if model_id:
            model = q("SELECT id, marca_id FROM models WHERE id=%s", [model_id], one=True)
            if not model:
                return Response({"detail": "model_id inexistente"}, status=400)
            model_marca_id = int(model.get("marca_id") or 0) if model.get("marca_id") is not None else None
            if marca_id and model_marca_id and int(marca_id) != model_marca_id:
                return Response({"detail": "model_id no pertenece a marca_id"}, status=400)
            if not marca_id:
                marca_id = model_marca_id

        if ubicacion_id:
            loc = q("SELECT id FROM locations WHERE id=%s", [ubicacion_id], one=True)
            if not loc:
                return Response({"detail": "ubicacion_id inexistente"}, status=400)

        numero_serie = (data.get("numero_serie") or "").strip()
        numero_interno = _normalize_mg(data.get("numero_interno"))

        tipo_equipo = sentence_case_tipo_equipo(data.get("tipo_equipo"))
        variante = (data.get("variante") or "").strip()
        alquilado = bool(_parse_bool_or_default(data.get("alquilado"), False))
        alquiler_a = (data.get("alquiler_a") or "").strip()
        if propio:
            # "Nunca estuvo alquilado ni vendido" es lo que declara el modo propio.
            alquilado = False
        if not alquilado:
            alquiler_a = ""

        if propio:
            # La serie es la partida de Bejerman: sin ella no hay nada que transferir, y el MG
            # es lo que identifica al equipo como nuestro para el ruteo de stock.
            if not numero_serie:
                return Response(
                    {
                        "detail": "Elegí la unidad en el stock de Bejerman: el número de serie es obligatorio.",
                        "conflict_type": "PROPIO_SERIE_REQUERIDA",
                    },
                    status=400,
                )
            if not numero_interno:
                return Response(
                    {
                        "detail": "Cargá el número interno (MG) del equipo propio.",
                        "conflict_type": "PROPIO_MG_REQUERIDO",
                    },
                    status=400,
                )

        if not (numero_serie or numero_interno or tipo_equipo or variante or model_id):
            return Response(
                {"detail": "Completa al menos N/S, MG, tipo_equipo, variante o modelo."},
                status=400,
            )

        # Identidad = número de serie + tipo de equipo (uq_devices_ns_tipo_norm). Un CPAP y el
        # calentador humidificador que lo acompaña comparten la serie —el humidificador no
        # trae una propia—, así que el alta del segundo tiene que poder entrar.
        if numero_serie:
            ns_key = numero_serie.replace(" ", "").replace("-", "").upper()
            other_ns = q(
                """
                SELECT id
                  FROM devices
                 WHERE REPLACE(REPLACE(UPPER(numero_serie),' ',''),'-','') = %s
                   AND LOWER(TRIM(COALESCE(tipo_equipo,''))) = %s
                 LIMIT 1
                """,
                [ns_key, tipo_equipo.strip().lower()],
                one=True,
            )
            if other_ns:
                return Response(
                    {
                        "detail": (
                            "El número de serie ya está asignado a otro equipo del mismo tipo. "
                            "Dos equipos pueden compartir el número de serie sólo si son de "
                            "tipos distintos."
                        ),
                        "conflict_type": "NS_DUPLICATE",
                        "conflict_device_id": other_ns["id"],
                        "tipo_equipo_input": tipo_equipo,
                    },
                    status=400,
                )

        if numero_interno:
            if connection.vendor == "postgresql":
                # Hasta 6 dígitos, igual que INTERNAL_CODE_RE: el número interno también se
                # carga con ceros a la izquierda ("MG 001678"). Con el tope en 4, esos MG no
                # entraban en la comparación y se podían duplicar sin que nadie avisara.
                other_mg = q(
                    f"""
                    SELECT id
                      FROM devices
                     WHERE numero_interno ~* '{MG_KEY_PATTERN}'
                       AND {MG_KEY_SQL.format(col="numero_interno")} = {MG_KEY_SQL.format(col="%s")}
                     LIMIT 1
                    """,
                    [numero_interno],
                    one=True,
                )
            else:
                other_mg = q(
                    "SELECT id FROM devices WHERE numero_interno = %s LIMIT 1",
                    [numero_interno],
                    one=True,
                )
            if other_mg:
                return Response(
                    {
                        "detail": "El número interno ya esta asignado a otro equipo.",
                        "conflict_type": "MG_DUPLICATE",
                        "conflict_device_id": other_mg["id"],
                    },
                    status=400,
                )

        device_id = exec_returning(
            """
            INSERT INTO devices(
              customer_id, marca_id, model_id, numero_serie, numero_interno,
              tipo_equipo, variante, ubicacion_id, alquilado, alquiler_a
            ) VALUES (%s, %s, %s, NULLIF(%s,''), NULLIF(%s,''), NULLIF(%s,''), NULLIF(%s,''), %s, %s, NULLIF(%s,''))
            RETURNING id
            """,
            [
                customer_id,
                marca_id,
                model_id,
                numero_serie,
                numero_interno,
                tipo_equipo,
                variante,
                ubicacion_id,
                alquilado,
                alquiler_a,
            ],
        )

        stock_job = None
        stock_job_error = ""
        if propio:
            # El job se encola acá y lo ejecuta el worker después del commit: no se llama a
            # Bejerman dentro de la transacción del alta. Si el encolado falla, el equipo ya
            # está bien registrado y lo que falta es el movimiento de stock, así que se
            # informa en la respuesta en vez de tirar abajo el alta entera.
            try:
                stock_job = enqueue_stock_val_to_stl_for_device(
                    device_id,
                    company_key=company_key,
                    source_deposit=stock_deposito or None,
                    article_code=(data.get("stock_article_code") or "").strip(),
                    actor_user_id=getattr(getattr(request, "user", None), "id", None),
                )
            except BejermanBlockedError as exc:
                stock_job_error = str(exc)

        row = q(
            """
            SELECT
              d.id,
              d.customer_id,
              COALESCE(c.razon_social,'') AS customer_nombre,
              d.marca_id,
              d.model_id,
              COALESCE(b.nombre,'') AS marca,
              COALESCE(m.nombre,'') AS modelo,
              COALESCE(d.numero_serie,'') AS numero_serie,
              COALESCE(d.numero_interno,'') AS numero_interno,
              COALESCE(d.tipo_equipo,'') AS tipo_equipo,
              COALESCE(d.variante,'') AS variante,
              d.ubicacion_id,
              COALESCE(loc.nombre,'') AS ubicacion_nombre,
              COALESCE(d.alquilado,false) AS alquilado,
              COALESCE(d.alquiler_a,'') AS alquiler_a
            FROM devices d
            LEFT JOIN customers c ON c.id = d.customer_id
            LEFT JOIN marcas b ON b.id = d.marca_id
            LEFT JOIN models m ON m.id = d.model_id
            LEFT JOIN locations loc ON loc.id = d.ubicacion_id
            WHERE d.id=%s
            """,
            [device_id],
            one=True,
        )
        payload = {"ok": True, "device": row}
        if propio:
            payload["propio"] = True
            payload["stock_job"] = (
                {
                    "id": stock_job.get("id"),
                    "status": stock_job.get("status"),
                    "source_deposit": stock_deposito or "VAL",
                    "target_deposit": "STL",
                }
                if stock_job
                else {"status": "blocked", "last_error": stock_job_error}
            )
        return Response(payload, status=201)


def _norm_mg(value: str):
    return normalize_mg(value)


class DevicesMergeView(APIView):
    """
    Unificar dos devices en uno solo, moviendo sus ingresos al destino.
    - Se mantiene el device destino (target_id) y se elimina el source_id.
    - Si se envía numero_serie, se aplica; vacío lo borra si queda un MG final.
    - Si se omite numero_serie, se conserva la serie del destino.
    - El numero_interno se mantiene del destino por defecto.
    - Si se envía numero_interno, se aplica (debe coincidir con MG del target o source).
    - Si no se envía numero_interno y ambos MG existen y difieren, devuelve error.
    """

    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        require_roles(request, ["jefe", "jefe_veedor", "admin"])
        _set_audit_user(request)
        data = request.data or {}
        try:
            target_id = int(data.get("target_id"))
            source_id = int(data.get("source_id"))
        except Exception:
            return Response({"detail": "target_id y source_id requeridos"}, status=400)
        if target_id == source_id:
            return Response({"detail": "target_id y source_id deben ser distintos"}, status=400)

        has_ns_override = "numero_serie" in data
        new_ns = (data.get("numero_serie") or "").strip() if has_ns_override else None
        copy_mg_if_missing = bool(data.get("copy_mg_if_missing"))
        has_mg_override = "numero_interno" in data
        desired_mg_raw = (data.get("numero_interno") or "").strip() if has_mg_override else None

        devices = q(
            """
            SELECT d.id, d.numero_serie, d.numero_interno,
                   COALESCE(NULLIF(TRIM(d.tipo_equipo),''), NULLIF(TRIM(m.tipo_equipo),''), '') AS tipo_equipo
              FROM devices d
              LEFT JOIN models m ON m.id=d.model_id
             WHERE d.id IN (%s, %s)
             ORDER BY d.id
             FOR UPDATE OF d
            """,
            [target_id, source_id],
        ) or []
        devices_by_id = {int(row["id"]): row for row in devices}
        target = devices_by_id.get(target_id)
        source = devices_by_id.get(source_id)
        if not target or not source:
            return Response({"detail": "Device destino o fuente inexistente"}, status=404)

        tipo_target = (target.get("tipo_equipo") or "").strip()
        tipo_source = (source.get("tipo_equipo") or "").strip()
        # Dos equipos de tipos distintos no son el mismo equipo cargado dos veces, aunque
        # compartan el número de serie: es justamente el caso del CPAP y su calentador
        # humidificador. Unificarlos borraría uno de los dos y su historial.
        if tipo_target and tipo_source and tipo_equipo_key(tipo_target) != tipo_equipo_key(tipo_source):
            return Response(
                {
                    "detail": (
                        f"No se pueden unificar: uno es «{tipo_target}» y el otro «{tipo_source}». "
                        "Los equipos de distinto tipo son equipos distintos, aunque compartan "
                        "el número de serie."
                    ),
                    "conflict_type": "TIPO_MISMATCH",
                    "tipo_target": tipo_target,
                    "tipo_source": tipo_source,
                },
                status=400,
            )

        mg_target = _norm_mg(target.get("numero_interno") or "")
        mg_source = _norm_mg(source.get("numero_interno") or "")

        desired_mg = None
        if has_mg_override:
            if desired_mg_raw:
                desired_mg = _norm_mg(desired_mg_raw)
                if not desired_mg:
                    return Response(
                        {
                            "detail": "numero_interno inválido para unificar.",
                            "conflict_type": "MG_INVALID",
                        },
                        status=400,
                    )
            if desired_mg not in (None, mg_target, mg_source):
                return Response(
                    {
                        "detail": "numero_interno inválido para unificar.",
                        "conflict_type": "MG_INVALID",
                    },
                    status=400,
                )

        # MG conflict check
        if (not has_mg_override) and mg_target and mg_source and mg_target != mg_source:
            return Response(
                {
                    "detail": "Los equipos a unificar tienen numeros internos distintos.",
                    "conflict_type": "MG_MISMATCH",
                    "mg_target": mg_target,
                    "mg_source": mg_source,
                },
                status=400,
            )

        # Determinar MG final
        mg_to_apply = mg_target
        if has_mg_override:
            mg_to_apply = desired_mg
        elif not mg_target and mg_source and copy_mg_if_missing:
            mg_to_apply = mg_source

        final_ns = new_ns if has_ns_override else (target.get("numero_serie") or "").strip()
        if not final_ns and not mg_to_apply:
            return Response({"detail": "Se requiere N/S o número interno para unificar."}, status=400)

        if final_ns:
            ns_key = final_ns.replace(" ", "").replace("-", "").upper()
            # El equipo unificado queda con el tipo del destino: el choque es contra los
            # equipos que tengan ese mismo par serie + tipo, no contra cualquiera que
            # comparta la serie.
            ns_candidates = q(
                """
                SELECT d.id,
                       COALESCE(NULLIF(TRIM(d.tipo_equipo),''), NULLIF(TRIM(m.tipo_equipo),''), '') AS tipo_equipo
                  FROM devices d
                  LEFT JOIN models m ON m.id=d.model_id
                 WHERE REPLACE(REPLACE(UPPER(d.numero_serie),' ',''),'-','') = %s
                   AND d.id NOT IN (%s, %s)
                 ORDER BY d.id
                """,
                [ns_key, target_id, source_id],
            )
            tipo_final_key = tipo_equipo_key(tipo_target or tipo_source)
            ns_conflict = next(
                (row for row in (ns_candidates or []) if tipo_equipo_key(row.get("tipo_equipo")) == tipo_final_key),
                None,
            )
            if ns_conflict:
                return Response(
                    {
                        "detail": (
                            "El número de serie ya está asignado a otro equipo del mismo tipo."
                        ),
                        "conflict_type": "NS_DUPLICATE",
                        "conflict_device_id": ns_conflict["id"],
                    },
                    status=400,
                )

        # Si vamos a aplicar MG (nuevo o distinto), validar que no choque con otros
        if mg_to_apply and mg_to_apply != mg_target:
            mg_conflict = q(
                f"""
                SELECT id
                  FROM devices
                 WHERE id NOT IN (%s,%s)
                   AND {sql_is_mg_code('numero_interno')}
                   AND {sql_mg_key('numero_interno')} = {sql_mg_key('%s')}
                 LIMIT 1
                """,
                [target_id, source_id, mg_to_apply],
                one=True,
            )
            if mg_conflict:
                return Response(
                    {
                        "detail": "El número interno ya está asignado a otro equipo.",
                        "conflict_type": "MG_DUPLICATE",
                        "conflict_device_id": mg_conflict["id"],
                    },
                    status=400,
                )

        # No permitir que el DELETE borre planes o desconecte documentos/historial.
        # La existencia de columnas se consulta antes de la primera escritura.
        optional_references = [
            ("ingresos", "device_cambio_id"),
            ("bejerman_sync_jobs", "device_id"),
            ("device_mg_events", "device_id"),
            ("delivery_orders", "device_id"),
            ("delivery_order_items", "device_id"),
            ("delivery_order_item_partidas", "device_id"),
            ("preventivo_planes", "device_id"),
            ("preventivo_revision_items", "device_id"),
        ]
        existing_references = [
            (table, column)
            for table, column in optional_references
            if _has_table_column(table, column, strict=True)
        ]
        if ("preventivo_planes", "device_id") in existing_references:
            plans = q(
                """
                SELECT id, device_id, activa
                  FROM preventivo_planes
                 WHERE device_id IN (%s, %s)
                 ORDER BY id
                 FOR UPDATE
                """,
                [target_id, source_id],
            ) or []
            target_plans = [
                row["id"] for row in plans if row.get("activa") and int(row["device_id"]) == target_id
            ]
            source_plans = [
                row["id"] for row in plans if row.get("activa") and int(row["device_id"]) == source_id
            ]
            if target_plans and source_plans:
                return Response(
                    {
                        "detail": (
                            "Ambos equipos tienen un plan de mantenimiento preventivo activo. "
                            "Elegí qué plan debe seguir activo antes de unificarlos; se conservarán sus revisiones."
                        ),
                        "conflict_type": "PREVENTIVO_PLAN_CONFLICT",
                        "target_plan_ids": target_plans,
                        "source_plan_ids": source_plans,
                    },
                    status=400,
                )
        if ("bejerman_sync_jobs", "device_id") in existing_references:
            job_conflict = q(
                """
                SELECT t.id AS target_job_id, s.id AS source_job_id, s.sync_type
                  FROM bejerman_sync_jobs s
                  JOIN bejerman_sync_jobs t ON t.sync_type=s.sync_type
                 WHERE s.device_id=%s AND t.device_id=%s
                   AND s.ingreso_id IS NULL AND t.ingreso_id IS NULL
                 ORDER BY s.id, t.id
                 LIMIT 1
                """,
                [source_id, target_id],
                one=True,
            )
            if job_conflict:
                return Response(
                    {
                        "detail": (
                            "Ambos equipos tienen una sincronización de Bejerman del mismo tipo "
                            "sin orden de servicio. Revisá esas sincronizaciones antes de unificarlos."
                        ),
                        "conflict_type": "BEJERMAN_JOB_CONFLICT",
                        **job_conflict,
                    },
                    status=400,
                )

        # 1) Liberar la serie de la fuente antes de aplicar la identidad final al destino.
        # También evita choques al heredar su tipo sin cambiar la serie del destino.
        exec_void("UPDATE devices SET numero_serie = NULL WHERE id=%s", [source_id])
        if has_ns_override:
            exec_void("UPDATE devices SET numero_serie = NULLIF(%s,'') WHERE id=%s", [final_ns, target_id])
        if not tipo_target and tipo_source:
            # Si sólo la fuente tenía tipo, conservarlo al eliminar esa ficha.
            exec_void("UPDATE devices SET tipo_equipo = %s WHERE id=%s", [tipo_source, target_id])
        # 3) Aplicar MG al target si corresponde (liberar source si necesitamos moverlo)
        if mg_to_apply != mg_target:
            if mg_to_apply:
                try:
                    exec_void("UPDATE devices SET numero_interno = NULL WHERE id=%s", [source_id])
                    exec_void("UPDATE devices SET numero_interno = %s WHERE id=%s", [mg_to_apply, target_id])
                except Exception as e:
                    transaction.set_rollback(True)
                    return Response(
                        {
                            "detail": "No se pudo asignar el número interno al destino (posible duplicado).",
                            "conflict_type": "MG_UNIQUE_CONSTRAINT",
                            "numero_interno_input": mg_to_apply,
                            "error": str(e),
                        },
                        status=400,
                    )
            else:
                exec_void("UPDATE devices SET numero_interno = NULL WHERE id=%s", [target_id])
        # 4) Mover referencias operativas al target antes de borrar el source
        exec_void("UPDATE ingresos SET device_id=%s WHERE device_id=%s", [target_id, source_id])
        for table, column in existing_references:
            exec_void(
                f"UPDATE {table} SET {column}=%s WHERE {column}=%s",
                [target_id, source_id],
            )
        # 5) Eliminar el source
        exec_void("DELETE FROM devices WHERE id=%s", [source_id])

        return Response({
            "ok": True,
            "target_id": target_id,
            "source_id": source_id,
            "applied_numero_serie": final_ns,
            "applied_numero_interno": mg_to_apply,
        })


# Estados en los que una venta registrada fuera de la hoja de servicio (página Equipos, planilla
# MADRE) le cambia sola el estado a la OS del equipo: el taller ya terminó o el equipo está
# alquilado. Una reparación en curso sigue con el técnico, y una OS ya entregada o dada de baja
# no se reescribe.
ESTADOS_OS_VENTA_AUTOMATICA = frozenset(
    {"reparado", "controlado_sin_defecto", "no_se_repara", "liberado", "alquilado"}
)


def ingreso_para_venta_mg(device_id):
    """La OS que acompaña una venta registrada sin elegir OS, o `None`.

    Es la última del equipo, y sólo si está en `ESTADOS_OS_VENTA_AUTOMATICA`. Caso que lo
    motivó: OS 29131 (14/09/2026). El MG 6770 quedó "controlado sin defecto" en la estantería
    de alquiler; la planilla MADRE registró la venta a NOVAMED y la OS quedó ahí, con el equipo
    vendido y afuera de todas las colas.
    """
    row = q(
        """
        SELECT id, LOWER(COALESCE(estado::text, '')) AS estado
          FROM ingresos
         WHERE device_id = %s
         ORDER BY id DESC
         LIMIT 1
        """,
        [device_id],
        one=True,
    )
    if not row or row.get("estado") not in ESTADOS_OS_VENTA_AUTOMATICA:
        return None
    return int(row["id"])


def aplicar_venta_mg_a_ingreso(ingreso_id, *, fecha_venta, factura_numero="", remito_numero="", usuario_id=None):
    """Pasa la OS al estado de venta que corresponde y devuelve el estado nuevo.

    Si el cliente ya tiene el equipo, `vendido_entregado` en la ubicación '-'. Si no,
    `vendido_pendiente_entrega` en el Taller, para que aparezca en Liberados y se cierre con el
    RT o el RTN por el que sale. La usan la venta desde la hoja de servicio, desde Equipos y la
    planilla MADRE, para que las tres dejen la OS igual.
    """
    has_ingreso_alquilado = _has_table_column("ingresos", "alquilado")
    alquilado_sql = "COALESCE(alquilado,false) AS alquilado" if has_ingreso_alquilado else "FALSE AS alquilado"
    ingreso_row = q(
        f"""
        SELECT id, estado, {alquilado_sql}
          FROM ingresos
         WHERE id=%s
        """,
        [ingreso_id],
        one=True,
    ) or {}
    estado_anterior = (ingreso_row.get("estado") or "").strip().lower()
    estaba_alquilado = bool(ingreso_row.get("alquilado")) or estado_anterior == "alquilado"
    # La venta no vuelve a traer el equipo: si el cliente ya lo tiene, la entrega está
    # hecha y la OS cierra como `vendido_entregado`. Mirar sólo `alquilado` mandaba una
    # OS ya entregada para atrás, a "pendiente de entrega" (OS 29534: se entregó el
    # 04/09/2026 y la venta registrada el 07/09 la reabrió).
    ya_lo_tiene_el_cliente = estaba_alquilado or estado_anterior in (
        "entregado",
        "vendido_entregado",
    )
    nuevo_estado = "vendido_entregado" if ya_lo_tiene_el_cliente else "vendido_pendiente_entrega"
    ingreso_sets = ["estado=%s"]
    ingreso_params = [nuevo_estado]

    if _has_table_column("ingresos", "factura_numero"):
        ingreso_sets.append("factura_numero = COALESCE(NULLIF(%s,''), factura_numero)")
        ingreso_params.append(factura_numero)
    # Fecha y remito de la venta sólo rellenan lo que falte. En un alquiler no había
    # nada cargado y quedan ellos; sobre una OS ya entregada el `remito_salida` es el
    # comprobante real por el que salió el equipo -un RSS, por ejemplo- y el remito de
    # la venta no tiene por qué pisarlo. La factura sí se actualiza: la de la venta es
    # la que vale.
    if ya_lo_tiene_el_cliente and _has_table_column("ingresos", "fecha_entrega"):
        ingreso_sets.append("fecha_entrega = COALESCE(fecha_entrega, %s)")
        ingreso_params.append(fecha_venta)
    if ya_lo_tiene_el_cliente and _has_table_column("ingresos", "remito_salida"):
        ingreso_sets.append("remito_salida = COALESCE(NULLIF(remito_salida,''), NULLIF(%s,''))")
        ingreso_params.append(remito_numero)
    if has_ingreso_alquilado:
        ingreso_sets.append("alquilado = FALSE")
    if _has_table_column("ingresos", "alquiler_a"):
        ingreso_sets.append("alquiler_a = NULL")
    if _has_table_column("ingresos", "alquiler_remito"):
        ingreso_sets.append("alquiler_remito = NULL")
    if _has_table_column("ingresos", "alquiler_fecha"):
        ingreso_sets.append("alquiler_fecha = NULL")
    # El equipo (`devices`) sí se va a '-': vendido, ya no es patrimonio nuestro ni
    # stock de alquiler. La OS es otra cosa: dice dónde está físicamente el equipo
    # dentro de nuestro circuito.
    #
    # Si la entrega quedó pendiente, el equipo sigue acá esperando el RT, así que la
    # OS va al taller. Mandarla a '-' la hacía desaparecer de todas las colas -todas
    # filtran por ubicación 'taller'-, incluida "Listos", que sí contempla
    # 'vendido_pendiente_entrega' en su WHERE y en la fila del listado: ese camino
    # nunca se ejecutaba porque la misma transacción sacaba la OS del taller.
    # Tampoco puede quedarse en la Estantería de Alquiler: un equipo vendido no se
    # ofrece más para alquilar.
    if _has_table_column("ingresos", "ubicacion_id"):
        if nuevo_estado == "vendido_entregado":
            destino_row = q("SELECT id FROM locations WHERE nombre='-' LIMIT 1", one=True)
        else:
            destino_row = q(
                "SELECT id FROM locations WHERE LOWER(nombre)='taller' ORDER BY id LIMIT 1",
                one=True,
            )
        destino_id = destino_row.get("id") if destino_row else None
        if destino_id:
            ingreso_sets.append("ubicacion_id = %s")
            ingreso_params.append(destino_id)

    ingreso_params.append(ingreso_id)
    exec_void(
        f"UPDATE ingresos SET {', '.join(ingreso_sets)} WHERE id=%s",
        ingreso_params,
    )
    try:
        with transaction.atomic():
            exec_void(
                """
                INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, ts, comentario)
                VALUES (%s, NULLIF(%s,'')::ticket_state, %s::ticket_state, %s, %s, %s)
                """,
                [
                    ingreso_id,
                    estado_anterior,
                    nuevo_estado,
                    usuario_id,
                    fecha_venta,
                    (
                        "Venta registrada y entrega confirmada"
                        if nuevo_estado == "vendido_entregado"
                        else "Venta registrada; entrega pendiente"
                    ),
                ],
            )
    except Exception:
        try:
            with transaction.atomic():
                exec_void(
                    """
                    INSERT INTO ingreso_events (ticket_id, a_estado, usuario_id, ts, comentario)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    [
                        ingreso_id,
                        nuevo_estado,
                        usuario_id,
                        fecha_venta,
                        (
                            "Venta registrada y entrega confirmada"
                            if nuevo_estado == "vendido_entregado"
                            else "Venta registrada; entrega pendiente"
                        ),
                    ],
                )
        except Exception:
            pass
    return nuevo_estado


class DeviceMgVentaView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request, device_id: int):
        require_roles(request, ["jefe", "jefe_veedor", "admin", "tecnico"])
        _set_audit_user(request)

        if not _has_mg_schema() or not _has_mg_sale_extended_schema() or not _has_mg_events_extended_schema():
            return Response(
                {"detail": "Schema MG venta extendido no aplicado. Ejecuta apply_historical_corrections_schema."},
                status=500,
            )

        data = request.data or {}
        factura_numero = (data.get("factura_numero") or "").strip()
        remito_numero = (data.get("remito_numero") or "").strip()
        if not factura_numero and not remito_numero:
            return Response(
                {
                    "detail": "Debe informar factura o remito para marcar venta.",
                    "conflict_type": "MG_VENTA_COMPROBANTE_REQUERIDO",
                },
                status=400,
            )

        source = (data.get("source") or "equipos").strip().lower()
        if source not in ("equipos", "service_sheet"):
            return Response({"detail": "source inválido"}, status=400)

        fecha_venta = _parse_sale_datetime(data.get("fecha_venta"))
        if not fecha_venta:
            return Response({"detail": "fecha_venta inválida"}, status=400)

        observaciones = (data.get("observaciones") or "").strip()
        venta_numero_alternativo = (data.get("venta_numero_alternativo") or "").strip()
        venta_customer_id_raw = data.get("venta_customer_id")
        if venta_customer_id_raw in (None, ""):
            return Response(
                {
                    "detail": "Debe informar comprador de venta.",
                    "conflict_type": "MG_VENTA_COMPRADOR_REQUERIDO",
                },
                status=400,
            )
        try:
            venta_customer_id = int(venta_customer_id_raw)
        except Exception:
            return Response({"detail": "venta_customer_id inválido"}, status=400)
        if venta_customer_id <= 0:
            return Response({"detail": "venta_customer_id inválido"}, status=400)
        venta_customer = q("SELECT id FROM customers WHERE id=%s", [venta_customer_id], one=True)
        if not venta_customer:
            return Response({"detail": "Comprador inexistente"}, status=404)
        ingreso_id_raw = data.get("ingreso_id")
        ingreso_id = None
        if ingreso_id_raw not in (None, ""):
            try:
                ingreso_id = int(ingreso_id_raw)
            except Exception:
                return Response({"detail": "ingreso_id inválido"}, status=400)

        uid = getattr(getattr(request, "user", None), "id", None) or getattr(request, "user_id", None)

        device = q(
            """
            SELECT
              id, customer_id,
              COALESCE(numero_interno,'') AS numero_interno,
              COALESCE(numero_serie,'') AS numero_serie,
              COALESCE(alquilado,false) AS alquilado,
              COALESCE(mg_estado,'activo') AS mg_estado
            FROM devices
            WHERE id=%s
            """,
            [device_id],
            one=True,
        )
        if not device:
            return Response({"detail": "Equipo inexistente"}, status=404)

        mg_owner_id = _mg_owner_customer_id()
        mg_norm = _norm_mg(device.get("numero_interno") or "")
        if not mg_norm:
            return Response(
                {
                    "detail": "El equipo no tiene un número interno MG válido.",
                    "conflict_type": "MG_NUMERO_INTERNO_REQUERIDO",
                },
                status=400,
            )

        mg_flags = resolve_mg_flags(device, mg_owner_id)
        if mg_flags.get("mg_inactivo_venta"):
            return Response(
                {
                    "detail": "El MG ya está inactivo por venta.",
                    "conflict_type": "MG_YA_INACTIVO_VENTA",
                },
                status=400,
            )

        if ingreso_id is not None:
            ing = q("SELECT id, device_id FROM ingresos WHERE id=%s", [ingreso_id], one=True)
            if not ing:
                return Response({"detail": "ingreso_id inexistente"}, status=404)
            if int(ing.get("device_id") or 0) != int(device_id):
                return Response({"detail": "ingreso_id no corresponde al equipo"}, status=400)

        device_sets = [
            "mg_estado = 'inactivo_venta'",
            "mg_inactivo_desde = %s",
            "mg_venta_fecha = %s",
            "mg_venta_factura_numero = NULLIF(%s,'')",
            "mg_venta_remito_numero = NULLIF(%s,'')",
            "mg_venta_observaciones = NULLIF(%s,'')",
            "mg_venta_usuario_id = %s",
            "mg_venta_customer_id = %s",
            "mg_venta_numero_alternativo = NULLIF(%s,'')",
        ]
        device_params = [
            fecha_venta,
            fecha_venta,
            factura_numero,
            remito_numero,
            observaciones,
            uid,
            venta_customer_id,
            venta_numero_alternativo,
        ]
        if _has_table_column("devices", "alquilado"):
            device_sets.append("alquilado = FALSE")
        if _has_table_column("devices", "alquiler_a"):
            device_sets.append("alquiler_a = NULL")
        if _has_table_column("devices", "ubicacion_id"):
            dash_row = q("SELECT id FROM locations WHERE nombre='-' LIMIT 1", one=True)
            dash_id = dash_row.get("id") if dash_row else None
            if dash_id:
                device_sets.append("ubicacion_id = %s")
                device_params.append(dash_id)
        device_params.append(device_id)
        exec_void(
            f"""
            UPDATE devices
               SET {', '.join(device_sets)}
             WHERE id = %s
            """,
            device_params,
        )
        # La OS que acompaña la venta. Desde la hoja de servicio es la que eligió el operador;
        # desde Equipos o la planilla MADRE, la última del equipo si el taller ya terminó con
        # ella o si está alquilada. Sin esto el equipo quedaba vendido y la OS varada en la
        # estantería de alquiler, afuera de todas las colas (OS 29131, 14/09/2026).
        if source == "service_sheet" and ingreso_id is not None:
            ingreso_venta_id = ingreso_id
        else:
            ingreso_venta_id = ingreso_para_venta_mg(device_id)

        exec_void(
            """
            INSERT INTO device_mg_events(
              device_id, accion, numero_interno_snapshot, fecha_evento,
              factura_numero, remito_numero, observaciones, usuario_id, ingreso_id,
              venta_customer_id, venta_numero_alternativo, source
            )
            VALUES (%s, 'venta', %s, %s, NULLIF(%s,''), NULLIF(%s,''), NULLIF(%s,''), %s, %s, %s, NULLIF(%s,''), %s)
            """,
            [
                device_id,
                mg_norm,
                fecha_venta,
                factura_numero,
                remito_numero,
                observaciones,
                uid,
                ingreso_venta_id or ingreso_id,
                venta_customer_id,
                venta_numero_alternativo,
                source,
            ],
        )

        if ingreso_venta_id is not None:
            aplicar_venta_mg_a_ingreso(
                ingreso_venta_id,
                fecha_venta=fecha_venta,
                factura_numero=factura_numero,
                remito_numero=remito_numero,
                usuario_id=uid,
            )

        row = q(
            """
            SELECT
              d.id,
              COALESCE(d.numero_interno,'') AS numero_interno,
              COALESCE(d.numero_serie,'') AS numero_serie,
              COALESCE(d.mg_estado,'activo') AS mg_estado,
              d.mg_inactivo_desde,
              d.mg_venta_fecha,
              COALESCE(d.mg_venta_factura_numero,'') AS mg_venta_factura_numero,
              COALESCE(d.mg_venta_remito_numero,'') AS mg_venta_remito_numero,
              COALESCE(d.mg_venta_observaciones,'') AS mg_venta_observaciones,
              d.mg_venta_usuario_id,
              d.mg_venta_customer_id AS mg_venta_customer_id,
              COALESCE(c.razon_social,'') AS mg_venta_customer_nombre,
              COALESCE(d.mg_venta_numero_alternativo,'') AS mg_venta_numero_alternativo
            FROM devices d
            LEFT JOIN customers c ON c.id = d.mg_venta_customer_id
            WHERE d.id=%s
            """,
            [device_id],
            one=True,
        ) or {}
        row.update(resolve_mg_flags(row, mg_owner_id))

        patrimonial_email = notify_patrimonial_email(
            request,
            evento="venta_mg",
            device_id=device_id,
            ingreso_id=ingreso_venta_id or ingreso_id,
            fecha_evento=fecha_venta,
            venta={
                "comprador": row.get("mg_venta_customer_nombre") or "",
                "factura_numero": factura_numero,
                "remito_numero": remito_numero,
                "numero_alternativo": venta_numero_alternativo,
                "observaciones": observaciones,
            },
        )
        return Response({"ok": True, "device": row, "patrimonial_email": patrimonial_email})


class DeviceMgReactivarView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request, device_id: int):
        require_roles(request, ["jefe", "jefe_veedor", "admin", "tecnico"])
        _set_audit_user(request)

        if not _has_mg_schema() or not _has_mg_sale_extended_schema() or not _has_mg_events_extended_schema():
            return Response(
                {"detail": "Schema MG venta extendido no aplicado. Ejecuta apply_historical_corrections_schema."},
                status=500,
            )

        data = request.data or {}
        source = (data.get("source") or "equipos").strip().lower()
        if source not in ("equipos", "service_sheet"):
            return Response({"detail": "source inválido"}, status=400)
        observaciones = (data.get("observaciones") or "").strip()
        ingreso_id_raw = data.get("ingreso_id")
        ingreso_id = None
        if ingreso_id_raw not in (None, ""):
            try:
                ingreso_id = int(ingreso_id_raw)
            except Exception:
                return Response({"detail": "ingreso_id inválido"}, status=400)

        uid = getattr(getattr(request, "user", None), "id", None) or getattr(request, "user_id", None)

        device = q(
            """
            SELECT
              id, customer_id,
              COALESCE(numero_interno,'') AS numero_interno,
              COALESCE(numero_serie,'') AS numero_serie,
              COALESCE(alquilado,false) AS alquilado,
              COALESCE(mg_estado,'activo') AS mg_estado
            FROM devices
            WHERE id=%s
            """,
            [device_id],
            one=True,
        )
        if not device:
            return Response({"detail": "Equipo inexistente"}, status=404)

        mg_owner_id = _mg_owner_customer_id()
        mg_norm = _norm_mg(device.get("numero_interno") or "")
        if not mg_norm:
            return Response(
                {
                    "detail": "El equipo no tiene un número interno MG válido.",
                    "conflict_type": "MG_NUMERO_INTERNO_REQUERIDO",
                },
                status=400,
            )

        mg_flags = resolve_mg_flags(device, mg_owner_id)
        if not mg_flags.get("mg_inactivo_venta"):
            return Response(
                {
                    "detail": "El MG ya está activo.",
                    "conflict_type": "MG_YA_ACTIVO",
                },
                status=400,
            )

        if ingreso_id is not None:
            ing = q("SELECT id, device_id FROM ingresos WHERE id=%s", [ingreso_id], one=True)
            if not ing:
                return Response({"detail": "ingreso_id inexistente"}, status=404)
            if int(ing.get("device_id") or 0) != int(device_id):
                return Response({"detail": "ingreso_id no corresponde al equipo"}, status=400)

        now_ts = timezone.now()
        exec_void(
            """
            UPDATE devices
               SET mg_estado = 'activo',
                   mg_inactivo_desde = NULL,
                   mg_venta_fecha = NULL,
                   mg_venta_factura_numero = NULL,
                   mg_venta_remito_numero = NULL,
                   mg_venta_observaciones = NULL,
                   mg_venta_usuario_id = NULL,
                   mg_venta_customer_id = NULL,
                   mg_venta_numero_alternativo = NULL
             WHERE id = %s
            """,
            [device_id],
        )
        exec_void(
            """
            INSERT INTO device_mg_events(
              device_id, accion, numero_interno_snapshot, fecha_evento,
              factura_numero, remito_numero, observaciones, usuario_id, ingreso_id,
              venta_customer_id, venta_numero_alternativo, source
            )
            VALUES (%s, 'reactivacion', %s, %s, NULL, NULL, NULLIF(%s,''), %s, %s, NULL, NULL, %s)
            """,
            [
                device_id,
                mg_norm,
                now_ts,
                observaciones,
                uid,
                ingreso_id,
                source,
            ],
        )

        row = q(
            """
            SELECT
              d.id,
              COALESCE(d.numero_interno,'') AS numero_interno,
              COALESCE(d.numero_serie,'') AS numero_serie,
              COALESCE(d.mg_estado,'activo') AS mg_estado,
              d.mg_inactivo_desde,
              d.mg_venta_fecha,
              COALESCE(d.mg_venta_factura_numero,'') AS mg_venta_factura_numero,
              COALESCE(d.mg_venta_remito_numero,'') AS mg_venta_remito_numero,
              COALESCE(d.mg_venta_observaciones,'') AS mg_venta_observaciones,
              d.mg_venta_usuario_id,
              d.mg_venta_customer_id AS mg_venta_customer_id,
              COALESCE(c.razon_social,'') AS mg_venta_customer_nombre,
              COALESCE(d.mg_venta_numero_alternativo,'') AS mg_venta_numero_alternativo
            FROM devices d
            LEFT JOIN customers c ON c.id = d.mg_venta_customer_id
            WHERE d.id=%s
            """,
            [device_id],
            one=True,
        ) or {}
        row.update(resolve_mg_flags(row, mg_owner_id))
        return Response({"ok": True, "device": row})


__all__ = [
    "DeviceDirectCreateView",
    "DeviceStockCandidatosView",
    "DeviceIdentificadoresView",
    "DevicesListView",
    "DevicesMergeView",
    "DeviceMgVentaView",
    "DeviceMgReactivarView",
]
