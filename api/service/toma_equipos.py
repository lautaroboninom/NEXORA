"""Toma de equipos del cliente en parte de pago.

El cliente deja su equipo y SEPID se lo queda: el equipo pasa al cliente MG BIO y su OS se
resuelve según el destino. Lo usan la orden de entrega de cambio de equipos, que aplica la
toma al confirmarse su RT, y la parte de pago sin entrega que se registra desde la OS. Las
dos tienen que terminar exactamente igual, por eso la regla vive en un solo lugar.

Destinos:
  mg        parque propio: la OS sigue abierta como reparación interna y, cuando el taller la
            termina, el equipo va a la estantería de alquiler (STL) como cualquier equipo
            propio. Si la OS ya estaba reparada (o controlada sin defecto), va en el momento.
  venta     la OS se cierra como entregada y el equipo pasa al depósito de ventas (VAL).
  desguace  la OS queda en baja y el equipo pasa al depósito de desguace (DES).

Este módulo no importa las vistas al cargarse, porque las vistas lo importan a él para sus
guardas. Los helpers que viven en las vistas se importan adentro de cada función.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

from django.conf import settings
from django.db import connection, transaction


logger = logging.getLogger(__name__)

DESTINOS_TOMA = ("mg", "venta", "desguace")

DESTINO_TOMA_LABELS = {
    "mg": "parque propio",
    "venta": "venta",
    "desguace": "desguace",
}

# Lo que pasa con el equipo según el destino. Es el texto de la traza de la OS.
DESTINO_TOMA_EFECTOS = {
    "mg": "sigue en el taller con esta OS y, cuando el taller la termina, va a la estantería de alquiler (STL)",
    "venta": "se cierra la OS y el equipo pasa a ventas (VAL)",
    "desguace": "se da de baja y el equipo pasa a desguace (DES)",
}

# Parque propio con la OS ya terminada: no queda nada que lo lleve a la estantería, así que
# pasa en el momento (ver `rental_shelf.move_ingreso_to_rental_shelf_on_commit`).
EFECTO_MG_OS_TERMINADA = "la OS ya estaba terminada: pasa a la estantería de alquiler y su stock a STL"

# Decidir el destino pasa el equipo a nuestro patrimonio y mueve stock real: lo hace quien
# puede dar bajas y altas, igual que en la conversión manual a equipo propio.
PERMISOS_DESTINO_TOMA = ("action.ingreso.baja_alta", "action.devices_preventivos.manage")

# La OS tiene que seguir en el taller, que es cuando el equipo está en STR. Una OS liberada
# ya no: la orden de salida movió el equipo a STC para entregárselo al cliente.
ESTADOS_OS_TOMABLES = (
    "ingresado",
    "diagnosticado",
    "presupuestado",
    "reparar",
    "reparado",
    "controlado_sin_defecto",
    "no_se_repara",
)

# Un presupuesto aprobado, o emitido y sin respuesta, es un trato con el cliente que la toma
# no puede pisar en silencio: primero se registra qué pasó con él.
PRESUPUESTOS_QUE_BLOQUEAN_TOMA = {
    "aprobado": (
        "Tiene un presupuesto aprobado: si el cliente entrega el equipo en parte de pago, "
        "primero rechazá o anulá ese presupuesto."
    ),
    "presupuestado": (
        "Tiene un presupuesto emitido sin respuesta: registrá primero la respuesta del cliente."
    ),
    "emitido": (
        "Tiene un presupuesto emitido sin respuesta: registrá primero la respuesta del cliente."
    ),
}

# Lo que no llegó a presupuestarse pasa a "no aplica": el trabajo ya no se le cobra a nadie.
PRESUPUESTOS_A_NO_APLICA = {"", "pendiente"}


class TomaEquipoError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _one(cur) -> dict[str, Any] | None:
    row = cur.fetchone()
    if not row:
        return None
    return dict(zip([col[0] for col in cur.description], row))


def _rows(cur) -> list[dict[str, Any]]:
    cols = [col[0] for col in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def os_ref(ingreso_id: Any) -> str:
    try:
        return f"OS {int(ingreso_id)}"
    except (TypeError, ValueError):
        return "OS"


def estado_label(estado: Any) -> str:
    return _text(estado).replace("_", " ") or "sin estado"


def tabla_de_tomas_disponible() -> bool:
    """Si ya se aplicó `delivery_order_received_devices` (apply_delivery_orders_schema)."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT 1
              FROM information_schema.tables
             WHERE table_schema = ANY(current_schemas(true))
               AND table_name = 'delivery_order_received_devices'
             LIMIT 1
            """
        )
        return cur.fetchone() is not None


def toma_de_la_os(ingreso_id: Any, *, solo_pendiente: bool = False) -> dict[str, Any] | None:
    """La orden de cambio vigente de la OS, pendiente de RT o ya aplicada."""
    try:
        ingreso_id = int(ingreso_id)
    except (TypeError, ValueError):
        return None
    if not tabla_de_tomas_disponible():
        return None
    pendiente_sql = "AND r.applied_at IS NULL" if solo_pendiente else ""
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT r.id,
                   r.order_id,
                   o.order_number,
                   o.status AS order_status,
                   o.remito_number,
                   r.destino,
                   r.applied_at,
                   r.applied_remito_number,
                   r.apply_error
              FROM delivery_order_received_devices r
              JOIN delivery_orders o ON o.id = r.order_id
             WHERE r.ingreso_id = %s
               AND r.discarded_at IS NULL
               {pendiente_sql}
             ORDER BY r.created_at DESC, r.id DESC
             LIMIT 1
            """,
            [ingreso_id],
        )
        return _one(cur)


def mensaje_bloqueo_toma(
    *, orden_pendiente: Any = "", sin_entrega: Any = False, destino: Any = ""
) -> str:
    """El motivo de `bloqueo_por_toma`, armado con datos que el llamador ya leyó.

    Sirve a las vistas que ya traen esos datos en su propia consulta (la orden de salida).
    """
    if _text(orden_pendiente):
        return (
            f"La OS está en la orden de cambio {_text(orden_pendiente)} y se cierra al emitirse su "
            "RT. Si el equipo no se va a tomar, quitalo de esa orden o cancelala."
        )
    if sin_entrega and (_text(destino).lower() or "pendiente") == "pendiente":
        return (
            "El equipo se tomó en parte de pago y falta definir su destino (parque propio, venta "
            "o desguace). Lo define jefatura o administración desde la OS."
        )
    return ""


def bloqueo_por_toma(ingreso_id: Any) -> str:
    """Motivo por el que la OS no puede liberarse, entregarse ni cambiar de manos.

    Corta mientras la OS está en una orden de cambio sin RT (se cierra con el RT) y
    mientras una parte de pago sin entrega espera su destino. Vacío si nada la frena.
    """
    reserva = toma_de_la_os(ingreso_id, solo_pendiente=True)
    if reserva:
        return mensaje_bloqueo_toma(orden_pendiente=reserva.get("order_number"))
    try:
        ingreso_id = int(ingreso_id)
    except (TypeError, ValueError):
        return ""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT COALESCE((to_jsonb(i)->>'cambio_sin_entrega')::boolean, FALSE) AS sin_entrega,
                   LOWER(COALESCE(to_jsonb(i)->>'cambio_destino_viejo', '')) AS destino
              FROM ingresos i
             WHERE i.id = %s
            """,
            [ingreso_id],
        )
        row = _one(cur) or {}
    return mensaje_bloqueo_toma(sin_entrega=row.get("sin_entrega"), destino=row.get("destino"))


def foto_de_la_os(ingreso_id: Any, *, for_update: bool = False) -> dict[str, Any] | None:
    """Los datos de la OS y de su equipo que deciden si se puede tomar."""
    try:
        ingreso_id = int(ingreso_id)
    except (TypeError, ValueError):
        return None
    lock_sql = "FOR UPDATE OF i" if for_update and connection.vendor == "postgresql" else ""
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT i.id AS ingreso_id,
                   i.device_id,
                   i.estado::text AS estado,
                   LOWER(COALESCE(i.resolucion, '')) AS resolucion,
                   LOWER(COALESCE(i.presupuesto_estado::text, '')) AS presupuesto_estado,
                   UPPER(COALESCE(NULLIF(TRIM(to_jsonb(i)->>'empresa_bejerman'), ''), 'SEPID')) AS empresa_bejerman,
                   LOWER(COALESCE(to_jsonb(i)->>'cambio_destino_viejo', '')) AS cambio_destino_viejo,
                   COALESCE((to_jsonb(i)->>'cambio_sin_entrega')::boolean, FALSE) AS cambio_sin_entrega,
                   NULLIF(to_jsonb(i)->>'device_cambio_id', '') AS device_cambio_id,
                   COALESCE(to_jsonb(i)->>'serial_cambio', '') AS serial_cambio,
                   d.customer_id,
                   COALESCE(c.razon_social, '') AS cliente,
                   COALESCE(d.numero_serie, '') AS numero_serie,
                   COALESCE(d.numero_interno, '') AS numero_interno,
                   COALESCE(b.nombre, '') AS marca,
                   COALESCE(m.nombre, '') AS modelo,
                   COALESCE(NULLIF(TRIM(m.tipo_equipo), ''), NULLIF(TRIM(d.tipo_equipo), ''), '') AS tipo_equipo
              FROM ingresos i
              JOIN devices d ON d.id = i.device_id
              LEFT JOIN customers c ON c.id = d.customer_id
              LEFT JOIN marcas b ON b.id = d.marca_id
              LEFT JOIN models m ON m.id = d.model_id
             WHERE i.id = %s
             {lock_sql}
            """,
            [ingreso_id],
        )
        return _one(cur)


def etiqueta_equipo(foto: dict[str, Any]) -> str:
    """Marca y modelo; si faltan, el tipo de equipo."""
    partes = [_text(foto.get("marca")), _text(foto.get("modelo"))]
    etiqueta = " ".join(parte for parte in partes if parte)
    return etiqueta or _text(foto.get("tipo_equipo")) or "Equipo"


def _tiene_cambio_previo(foto: dict[str, Any]) -> bool:
    return bool(
        foto.get("resolucion") == "cambio"
        or foto.get("cambio_sin_entrega")
        or foto.get("cambio_destino_viejo")
        or foto.get("device_cambio_id")
        or _text(foto.get("serial_cambio"))
    )


def _parte_de_pago_pendiente(foto: dict[str, Any]) -> bool:
    return bool(
        foto.get("cambio_sin_entrega")
        and (foto.get("cambio_destino_viejo") or "pendiente") == "pendiente"
    )


def _es_equipo_propio(ingreso_id: int) -> bool:
    from .bejerman_sync import ingreso_is_internal_equipment

    try:
        with transaction.atomic():
            return bool(ingreso_is_internal_equipment(ingreso_id))
    except Exception:
        logger.exception("No se pudo saber si el equipo es propio", extra={"ingreso_id": ingreso_id})
        return False


def motivos_no_tomable(
    foto: dict[str, Any],
    *,
    customer_id: Any = None,
    company_key: Any = None,
    order_id: Any = None,
    permitir_parte_de_pago_pendiente: bool = False,
    permitir_presupuesto_sin_respuesta: bool = False,
) -> list[str]:
    """Por qué el equipo de esta OS no se puede tomar en parte de pago. Vacía si se puede."""
    from .derivations import get_active_derivation

    ingreso_id = int(foto["ingreso_id"])
    motivos: list[str] = []
    estado = _text(foto.get("estado")).lower()
    if estado not in ESTADOS_OS_TOMABLES:
        motivos.append(
            f"La OS está en estado {estado_label(estado)}: solo se toman equipos que siguen en el taller."
        )
    if customer_id not in (None, ""):
        try:
            mismo_cliente = int(foto.get("customer_id") or 0) == int(customer_id)
        except (TypeError, ValueError):
            mismo_cliente = False
        if not mismo_cliente:
            motivos.append(
                f"El equipo figura a nombre de {_text(foto.get('cliente')) or 'otro cliente'}, "
                "no del cliente de la orden."
            )
    empresa_orden = _text(company_key).upper()
    empresa_os = _text(foto.get("empresa_bejerman")).upper() or "SEPID"
    if empresa_orden and empresa_os != empresa_orden:
        motivos.append(
            f"La OS es de {empresa_os} y la orden de {empresa_orden}: el equipo tiene que estar "
            "en el STR de la misma empresa."
        )
    if _es_equipo_propio(ingreso_id):
        motivos.append("Es un equipo propio: no se toma en parte de pago.")
    if get_active_derivation(ingreso_id):
        motivos.append("El equipo está derivado a un servicio externo.")
    if _tiene_cambio_previo(foto) and not (
        permitir_parte_de_pago_pendiente and _parte_de_pago_pendiente(foto)
    ):
        motivos.append("La OS ya tiene registrado un cambio de equipo o una parte de pago.")
    reserva = toma_de_la_os(ingreso_id)
    if reserva and _text(reserva.get("order_id")) != _text(order_id):
        motivos.append(f"Ya está en la orden de cambio {reserva.get('order_number')}.")
    presupuesto_estado = _text(foto.get("presupuesto_estado")).lower()
    bloqueo_presupuesto = PRESUPUESTOS_QUE_BLOQUEAN_TOMA.get(presupuesto_estado)
    if permitir_presupuesto_sin_respuesta and presupuesto_estado in {"presupuestado", "emitido"}:
        bloqueo_presupuesto = None
    if bloqueo_presupuesto:
        motivos.append(bloqueo_presupuesto)
    return motivos


def advertencias_de_toma(foto: dict[str, Any]) -> list[str]:
    """Lo que no impide la toma pero conviene saber antes de confirmarla."""
    if _text(foto.get("presupuesto_estado")).lower() == "rechazado":
        return [
            "El presupuesto fue rechazado: si había un cargo por diagnóstico, sumalo como renglón "
            "de la venta, porque esta OS no se va a facturar."
        ]
    return []


def validar_os_para_toma(
    ingreso_id: Any,
    *,
    customer_id: Any = None,
    company_key: Any = None,
    order_id: Any = None,
    for_update: bool = False,
    permitir_parte_de_pago_pendiente: bool = False,
    permitir_presupuesto_sin_respuesta: bool = False,
) -> dict[str, Any]:
    """Devuelve los datos de la OS si su equipo se puede tomar; si no, levanta el motivo."""
    foto = foto_de_la_os(ingreso_id, for_update=for_update)
    if not foto:
        raise TomaEquipoError(
            "SWAP_INGRESO_NOT_FOUND", f"No existe la {os_ref(ingreso_id)}.", status_code=404
        )
    motivos = motivos_no_tomable(
        foto,
        customer_id=customer_id,
        company_key=company_key,
        order_id=order_id,
        permitir_parte_de_pago_pendiente=permitir_parte_de_pago_pendiente,
        permitir_presupuesto_sin_respuesta=permitir_presupuesto_sin_respuesta,
    )
    if motivos:
        raise TomaEquipoError(
            "SWAP_INGRESO_NOT_ELIGIBLE", f"{os_ref(ingreso_id)}: {motivos[0]}", status_code=409
        )
    return foto


def deposito_de_taller() -> str:
    """El depósito donde está el equipo de un cliente mientras sigue en el taller (STR)."""
    for name in ("BEJERMAN_RIS_DEPOSIT", "BEJERMAN_SOURCE_DEPOSIT"):
        value = _text(getattr(settings, name, "")).upper()
        if value:
            return value
    return "STR"


def serie_en_deposito_de_taller(
    company_key: Any,
    serial: Any,
    *,
    client: Any = None,
    actor_user_id: int | None = None,
    force_refresh: bool = False,
) -> bool | None:
    """True si Bejerman tiene la serie en STR; False si no; None si no se pudo consultar."""
    from .bejerman_catalog_cache import stock_rows
    from .bejerman_sdk import BejermanSDKClient, normalize_serial_for_lookup

    objetivo = normalize_serial_for_lookup(serial)
    if not objetivo:
        return False
    empresa = _text(company_key).upper() or "SEPID"
    try:
        cliente = client or BejermanSDKClient(company_key=empresa, actor_user_id=actor_user_id)
        filas = stock_rows(cliente, empresa, deposito_de_taller(), force_refresh=force_refresh) or []
    except Exception:
        logger.warning(
            "No se pudo consultar el stock de STR para la toma",
            extra={"company_key": empresa, "serial": _text(serial)},
            exc_info=True,
        )
        return None
    for fila in filas:
        if normalize_serial_for_lookup(fila.get("partida")) != objetivo:
            continue
        cantidad = fila.get("availableQuantity")
        if cantidad is None:
            cantidad = fila.get("realQuantity")
        try:
            if cantidad is not None and float(cantidad) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def puede_definir_destino(actor_user_id: int | None) -> bool:
    if not actor_user_id:
        return False
    from .permissions import resolve_effective_permissions

    with connection.cursor() as cur:
        cur.execute("SELECT rol FROM users WHERE id = %s AND activo = TRUE", [actor_user_id])
        row = cur.fetchone()
    if not row:
        return False
    permisos = resolve_effective_permissions(user_id=actor_user_id, role=_text(row[0]).lower())
    return any(bool(permisos.get(code)) for code in PERMISOS_DESTINO_TOMA)


def normalizar_numero_mg(device_id: Any, numero_interno_mg: Any) -> str:
    """Valida el número interno MG opcional del destino 'parque propio'."""
    crudo = _text(numero_interno_mg)
    if not crudo:
        return ""
    from .views.ingresos_views import find_mg_numero_interno_conflict
    from .views.mg_state import normalize_mg

    normalizado = normalize_mg(crudo)
    if not normalizado:
        raise TomaEquipoError(
            "MG_NUMERO_INTERNO_INVALIDO", "El número interno debe tener formato MG 0001."
        )
    if find_mg_numero_interno_conflict(device_id, normalizado):
        raise TomaEquipoError(
            "MG_DUPLICATE",
            f"El número interno {normalizado} ya está asignado a otro equipo.",
            status_code=409,
        )
    return normalizado


def _avisar_patrimonial(ingreso_id: int, evento: str, actor_user_id: int | None) -> None:
    """Aviso patrimonial de la toma. Va después del commit: no avisa algo que no quedó."""
    from .patrimonial_notifications import notify_patrimonial_email

    usuario = None
    if actor_user_id:
        try:
            from .models import User

            usuario = User.objects.filter(id=actor_user_id).first()
        except Exception:
            usuario = None
    try:
        notify_patrimonial_email(
            SimpleNamespace(user=usuario) if usuario else None,
            evento=evento,
            ingreso_id=ingreso_id,
        )
    except Exception:
        logger.exception(
            "No se pudo enviar el aviso patrimonial de la toma",
            extra={"ingreso_id": ingreso_id, "evento": evento},
        )


def aplicar_toma(
    ingreso_id: Any,
    destino: Any,
    *,
    actor_user_id: int | None = None,
    numero_interno_mg: Any = "",
    orden: dict[str, Any] | None = None,
    remito: Any = None,
    customer_id: Any = None,
    company_key: Any = None,
    parte_de_pago_sin_entrega: bool = False,
    avisar: bool = True,
) -> dict[str, Any]:
    """El equipo de la OS pasa a SEPID y la OS queda resuelta según el destino.

    Con `orden` ({id, order_number}) la toma viene de una orden de cambio y `remito` es el
    RT ya confirmado; `customer_id` y `company_key` son los de la orden. Sin orden es la
    parte de pago sin entrega registrada desde la OS.

    Tiene que correr dentro de una transacción: si algo falla, incluido el encolado del
    movimiento de stock, no queda nada a medias. Con `avisar=False` el aviso patrimonial
    queda a cargo de quien llama (la pantalla de la OS lo manda y muestra cómo salió).
    """
    from . import bejerman_sync
    from .rental_shelf import move_ingreso_to_rental_shelf_on_commit
    from .views.helpers import ensure_default_locations
    from .views.ingresos_views import (
        _dash_location_id,
        _mg_owner_customer_id,
        convertir_device_a_propio_mg,
    )
    from .views.quotes_views import anular_quote_por_canje, marcar_quote_no_aplica

    destino = _text(destino).lower()
    if destino not in DESTINOS_TOMA:
        raise TomaEquipoError(
            "SWAP_DESTINO_REQUIRED",
            "Elegí el destino del equipo: parque propio, venta o desguace.",
        )
    orden = orden or {}
    foto = validar_os_para_toma(
        ingreso_id,
        customer_id=customer_id,
        company_key=company_key,
        order_id=orden.get("id"),
        for_update=True,
        permitir_parte_de_pago_pendiente=parte_de_pago_sin_entrega,
        permitir_presupuesto_sin_respuesta=bool(orden),
    )
    ingreso_id = int(foto["ingreso_id"])
    mg_owner_id = _mg_owner_customer_id()
    if not mg_owner_id:
        raise TomaEquipoError(
            "MG_OWNER_CUSTOMER_MISSING", "No existe el cliente base 'MG BIO'.", status_code=409
        )
    numero_mg = normalizar_numero_mg(foto["device_id"], numero_interno_mg) if destino == "mg" else ""
    estado_actual = _text(foto.get("estado")).lower()

    convertir_device_a_propio_mg(foto["device_id"], numero_mg, mg_owner_id, ingreso_id=ingreso_id)

    presupuesto_estado = _text(foto.get("presupuesto_estado")).lower()
    if orden and presupuesto_estado in {"presupuestado", "emitido"}:
        numero_orden = _text(orden.get("order_number")) or _text(orden.get("id"))
        anular_quote_por_canje(
            ingreso_id,
            actor_user_id=actor_user_id,
            motivo=f"Anulación automática por cambio de equipo en orden {numero_orden}.",
        )
    elif presupuesto_estado in PRESUPUESTOS_A_NO_APLICA:
        if marcar_quote_no_aplica(ingreso_id):
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE ingresos SET presupuesto_estado = 'no_aplica' WHERE id = %s",
                    [ingreso_id],
                )

    sets = ["cambio_destino_viejo = %s", "cambio_fecha = now()", "cambio_registrado_por = %s"]
    params: list[Any] = [destino, actor_user_id]
    if parte_de_pago_sin_entrega:
        sets += ["cambio_sin_entrega = TRUE", "device_cambio_id = NULL", "serial_cambio = NULL"]
    else:
        sets += ["cambio_sin_entrega = FALSE", "device_cambio_id = NULL", "serial_cambio = NULL"]
    estado_destino = estado_actual
    if destino == "mg":
        # La OS sigue como reparación interna. Un 'cambio' como resolución la cortaría al
        # liberarla y el equipo nunca llegaría a la estantería de alquiler.
        sets.append(
            "resolucion = CASE WHEN LOWER(COALESCE(resolucion, '')) = 'cambio' THEN NULL ELSE resolucion END"
        )
    elif destino == "venta":
        ensure_default_locations()
        with connection.cursor() as cur:
            cur.execute("SELECT id FROM locations WHERE LOWER(nombre) = LOWER(%s) LIMIT 1", ["Sepid"])
            sepid = cur.fetchone()
        if not sepid:
            raise TomaEquipoError(
                "SWAP_SEPID_LOCATION_MISSING", "No se pudo preparar la ubicación Sepid (VAL).", status_code=409
            )
        sets += [
            "resolucion = 'cambio'",
            "estado = 'entregado'",
            "fecha_entrega = COALESCE(fecha_entrega, now())",
            "ubicacion_id = %s",
        ]
        params.append(sepid[0])
        if _text(remito):
            sets.append("remito_salida = %s")
            params.append(_text(remito))
        estado_destino = "entregado"
    else:
        sets += [
            "resolucion = 'cambio'",
            "estado = 'baja'",
            "ubicacion_id = COALESCE(%s, ubicacion_id)",
        ]
        params.append(_dash_location_id())
        estado_destino = "baja"
    params.append(ingreso_id)
    with connection.cursor() as cur:
        cur.execute(f"UPDATE ingresos SET {', '.join(sets)} WHERE id = %s", params)

    pase_estanteria = destino == "mg" and move_ingreso_to_rental_shelf_on_commit(
        ingreso_id, actor_user_id=actor_user_id
    )

    if orden:
        origen = f"Cambio de equipos {_text(orden.get('order_number'))}".strip()
        if _text(remito):
            origen += f" (RT {_text(remito)})"
    else:
        origen = "Parte de pago sin entrega"
    efecto = EFECTO_MG_OS_TERMINADA if pase_estanteria else DESTINO_TOMA_EFECTOS[destino]
    comentario = (
        f"{origen}: el equipo queda para SEPID con destino {DESTINO_TOMA_LABELS[destino]}; "
        f"{efecto}."
    )
    with connection.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            [ingreso_id, estado_actual or None, estado_destino, actor_user_id, comentario],
        )
        evento_id = cur.fetchone()[0]

    job = None
    if destino == "venta":
        job = bejerman_sync.enqueue_stock_venta_for_ingreso(
            ingreso_id, ingreso_event_id=evento_id, actor_user_id=actor_user_id
        )
    elif destino == "desguace":
        job = bejerman_sync.enqueue_stock_baja_for_ingreso(
            ingreso_id, ingreso_event_id=evento_id, actor_user_id=actor_user_id
        )

    evento_patrimonial = "baja" if destino == "desguace" else "alta_mg"
    if avisar:
        transaction.on_commit(lambda: _avisar_patrimonial(ingreso_id, evento_patrimonial, actor_user_id))
    return {
        "ingresoId": ingreso_id,
        "destino": destino,
        "estado": estado_destino,
        "bejermanSyncJob": job,
        "patrimonialEvento": evento_patrimonial,
        "paseEstanteria": bool(pase_estanteria),
    }
