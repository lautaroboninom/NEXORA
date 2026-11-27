"""Aviso a Producción cuando se repara un aspirador Movi-vac.

Los Movi-vac son equipos de fabricación propia: quien lleva el stock de sus
repuestos (Juan Manuel Peirano) necesita enterarse de cada reparación terminada
para saber qué piezas salieron, sin tener que revisar las órdenes una por una.

El aviso sale cuando el técnico marca el equipo como reparado y va por campana,
mail y push. Está apagado por defecto para todos: sólo lo recibe quien lo tenga
prendido en su centro de notificaciones.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from django.utils import timezone

from . import repuestos_unidades
from .notification_email_outbox import queue_notification_email
from .notifications import (
    active_users_for_notification,
    emit_notification,
    notification_allowed_roles,
    notification_email_recipients_for_users,
)
from .repair_ready_notifications import _email_append_footer_text, _frontend_url, q

logger = logging.getLogger(__name__)

NOTIFICATION_KEY = "reparacion_movivac"


def _clean(value: Any) -> str:
    return str(value or "").strip()


def es_movivac(*textos: Any) -> bool:
    """La marca se cargó de varias formas: "Movi-vac", "MOVIVAC", "Movi Vac"…

    Se compara sin espacios, guiones ni mayúsculas. Se mira también el modelo
    porque hay alguno cargado con la marca del fabricante del repuesto
    ("Tronik / Movivac A-550").
    """
    for texto in textos:
        if "movivac" in re.sub(r"[^a-z0-9]", "", _clean(texto).lower()):
            return True
    return False


def _os_label(ingreso_id: Any) -> str:
    try:
        return f"OS {str(int(ingreso_id)).zfill(6)}"
    except Exception:
        return f"OS {_clean(ingreso_id)}"


def _qty(value: Any) -> str:
    try:
        amount = Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError):
        return _clean(value) or "-"
    if amount == amount.to_integral_value():
        return str(int(amount))
    return f"{amount.normalize()}".replace(".", ",")


def _context(ingreso_id: int) -> dict[str, Any]:
    return (
        q(
            """
            SELECT t.id AS ingreso_id,
                   COALESCE(t.resolucion::text,'')         AS resolucion,
                   COALESCE(t.trabajos_realizados,'')      AS trabajos_realizados,
                   COALESCE(c.razon_social,'')             AS cliente,
                   COALESCE(b.nombre,'')                   AS marca,
                   COALESCE(m.nombre,'')                   AS modelo,
                   COALESCE(m.tipo_equipo,'')              AS tipo_equipo,
                   COALESCE(d.numero_serie,'')             AS numero_serie,
                   COALESCE(d.numero_interno,'')           AS numero_interno,
                   COALESCE(u.nombre,'')                   AS tecnico_nombre
              FROM ingresos t
              JOIN devices d ON d.id = t.device_id
              LEFT JOIN customers c ON c.id = d.customer_id
              LEFT JOIN marcas    b ON b.id = d.marca_id
              LEFT JOIN models    m ON m.id = d.model_id
              LEFT JOIN users     u ON u.id = t.asignado_a
             WHERE t.id = %s
            """,
            [ingreso_id],
            one=True,
        )
        or {}
    )


def _repuestos(ingreso_id: int) -> list[dict[str, Any]]:
    """Repuestos de la versión vigente del presupuesto (la misma que imprime el PDF)."""
    return (
        q(
            """
            SELECT qi.descripcion, qi.qty, COALESCE(qi.repuesto_codigo,'') AS codigo,
                   COALESCE(cr.unidad_medida,'unidad') AS unidad_medida
              FROM quote_items qi
              LEFT JOIN catalogo_repuestos cr ON cr.id = qi.repuesto_id
             WHERE qi.quote_id = (
                     SELECT id
                       FROM quotes
                      WHERE ingreso_id = %s
                      ORDER BY COALESCE(version_num, 1) DESC, id DESC
                      LIMIT 1
                   )
               AND qi.tipo::text = 'repuesto'
             ORDER BY qi.id
            """,
            [ingreso_id],
        )
        or []
    )


def _detalle(context: dict[str, Any], repuestos: list[dict[str, Any]]) -> list[str]:
    lines = [
        f"Equipo: {_clean(context.get('marca')) or '-'} {_clean(context.get('modelo'))}".rstrip(),
        f"N/S: {_clean(context.get('numero_interno')) or _clean(context.get('numero_serie')) or '-'}",
        f"Cliente: {_clean(context.get('cliente')) or '-'}",
        f"Técnico: {_clean(context.get('tecnico_nombre')) or '-'}",
        "",
    ]
    if repuestos:
        lines.append("Repuestos del presupuesto:")
        for item in repuestos:
            codigo = _clean(item.get("codigo"))
            prefijo = f"[{codigo}] " if codigo else ""
            unidad = repuestos_unidades.normalizar(item.get("unidad_medida"))
            if unidad == repuestos_unidades.UNIDAD:
                cantidad = f"{_qty(item.get('qty'))} x"
            else:
                # Un repuesto que se mide por largo: «7 cm de …».
                cantidad = f"{repuestos_unidades.texto_cantidad(item.get('qty') or 0, unidad)} de"
            lines.append(f"- {cantidad} {prefijo}{_clean(item.get('descripcion'))}")
    else:
        lines.append("El presupuesto no lleva repuestos cargados.")
    return lines


def notify_movivac_reparado(
    ingreso_id: int,
    *,
    request: Any = None,
    actor_user_id: Any = None,
) -> dict[str, Any]:
    """Avisa que se terminó la reparación de un Movi-vac.

    No hace nada si el equipo no es Movi-vac o si la resolución no quedó en
    "reparado" (presupuesto rechazado: la reparación se deshace y los
    repuestos vuelven). Devuelve el motivo del salteo para poder loguearlo.
    """
    context = _context(ingreso_id)
    if not context:
        return {"notifications": 0, "emails": 0, "skipped": "sin_ingreso"}
    if not es_movivac(context.get("marca"), context.get("modelo")):
        return {"notifications": 0, "emails": 0, "skipped": "no_movivac"}
    if _clean(context.get("resolucion")).lower() != "reparado":
        return {"notifications": 0, "emails": 0, "skipped": "no_reparado"}

    try:
        actor_id = int(actor_user_id) if actor_user_id is not None else None
    except (TypeError, ValueError):
        actor_id = None

    roles = notification_allowed_roles(NOTIFICATION_KEY)
    # Quien marca el equipo reparado no necesita el aviso de su propio trabajo.
    audiencia = [
        row
        for row in active_users_for_notification(NOTIFICATION_KEY, roles=roles, channel="any")
        if int(row["id"]) != actor_id
    ]
    if not audiencia:
        return {"notifications": 0, "emails": 0, "skipped": "sin_destinatarios"}
    user_ids = [int(row["id"]) for row in audiencia]

    repuestos = _repuestos(ingreso_id)
    detalle = _detalle(context, repuestos)
    os_txt = _os_label(ingreso_id)
    ns = _clean(context.get("numero_interno")) or _clean(context.get("numero_serie"))
    title = f"Movi-vac reparado - {os_txt}" + (f" ({ns})" if ns else "")
    href = f"/ingresos/{ingreso_id}?tab=principal"
    # Con la fecha en la clave, si se deshace y se vuelve a marcar otro día el
    # aviso vuelve a salir; el mismo día no se repite.
    dedupe_key = f"ingreso:{ingreso_id}:{NOTIFICATION_KEY}:{timezone.localdate().isoformat()}"

    inserted = 0
    try:
        inserted = emit_notification(
            NOTIFICATION_KEY,
            user_ids=user_ids,
            title=title,
            body="\n".join(detalle),
            href=href,
            severity="info",
            entity_type="ingreso",
            entity_id=ingreso_id,
            dedupe_key=dedupe_key,
            payload={"ingreso_id": ingreso_id, "repuestos": len(repuestos)},
            push=True,
        )
    except Exception:
        logger.exception("No se pudo crear la campana de Movi-vac reparado", extra={"ingreso_id": ingreso_id})

    emails = 0
    try:
        destinatarios = notification_email_recipients_for_users(
            active_users_for_notification(
                NOTIFICATION_KEY,
                user_ids=user_ids,
                channel="email",
                require_email=True,
            )
        )
        if destinatarios:
            trabajos = _clean(context.get("trabajos_realizados"))
            cuerpo = [
                f"Se terminó la reparación de un Movi-vac ({os_txt}).",
                "",
                *detalle,
            ]
            if trabajos:
                cuerpo += ["", "Trabajos realizados:", trabajos]
            cuerpo += [
                "",
                f"Abrir hoja de servicio: {_frontend_url(request, href)}",
                "",
                "Aviso automático - no responder a este correo.",
            ]
            queue_notification_email(
                notification_key=NOTIFICATION_KEY,
                dedupe_key=dedupe_key,
                recipients=destinatarios,
                subject=title,
                body=_email_append_footer_text("\n".join(cuerpo)),
            )
            emails = len(destinatarios)
    except Exception:
        # La campana ya quedó: un correo que falla no tiene que tapar el aviso.
        logger.exception("No se pudo encolar el mail de Movi-vac reparado", extra={"ingreso_id": ingreso_id})

    return {"notifications": inserted, "emails": emails}
