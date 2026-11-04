"""Aviso a Cobranzas cuando se anula un presupuesto aprobado que ya podía estar facturado.

Anular un presupuesto aprobado deja la versión como histórica (estado 'anulado') y
abre una copia para corregir. Si para ese momento Cobranzas ya tenía con qué
facturarlo, hay que avisarle del error: si todavía no lo facturó, que no lo facture;
si ya lo hizo, que emita la nota de crédito. Cobranzas pudo haberlo facturado cuando:

- la OS ya tiene una factura registrada;
- la OS ya salió del taller o se cerró (al liberarla se le avisa "OS lista para
  facturar");
- el equipo es un MG propio, cuyo presupuesto aprobado le llega por correo apenas se
  aprueba (``quote_mg_notifications``).

En cualquier otro caso el presupuesto nunca llegó a Cobranzas y no hay nada que
avisar. El aviso lleva el motivo que cargó quien anuló y el PDF de la versión anulada.
"""

from __future__ import annotations

import logging
from typing import Any

from django.utils import timezone

from .notification_email_outbox import queue_notification_email
from .notifications import (
    active_users_for_notification,
    emit_notification,
    notification_allowed_roles,
    notification_email_recipients_for_users,
    user_ids_subscribed_to,
)
from .quote_mg_notifications import _clean, _is_mg_propio, _money, _os_label, _quote_amounts
from .repair_ready_notifications import _email_append_footer_text, _frontend_url, q

logger = logging.getLogger(__name__)

NOTIFICATION_KEY = "presupuesto_aprobado_anulado"
ATTACHMENT_KIND = "quote_pdf"

# La OS ya salió del taller o se cerró: desde 'liberado' figura para facturar.
BILLABLE_INGRESO_STATES = {
    "liberado",
    "entregado",
    "alquilado",
    "baja",
    "vendido_pendiente_entrega",
    "vendido_entregado",
}

REASON_INVOICED = "factura_registrada"
REASON_CLOSED = "os_cerrada"
REASON_MG = "mg_propio"


def _date(value: Any) -> str:
    if not value:
        return "-"
    try:
        resolved = timezone.localtime(value) if timezone.is_aware(value) else value
        return resolved.strftime("%d/%m/%Y")
    except (AttributeError, TypeError, ValueError):
        return _clean(value) or "-"


def _estado_label(value: Any) -> str:
    raw = _clean(value).replace("_", " ")
    return raw[:1].upper() + raw[1:] if raw else "-"


def _context(ingreso_id: int, quote_id: int) -> dict[str, Any]:
    row = q(
        """
        SELECT
          t.id AS ingreso_id,
          CAST(t.estado AS TEXT)            AS ingreso_estado,
          COALESCE(t.factura_numero,'')     AS factura_numero,
          COALESCE(c.razon_social,'')       AS cliente,
          COALESCE(b.nombre,'')             AS marca,
          COALESCE(m.nombre,'')             AS modelo,
          COALESCE(m.tipo_equipo,'')        AS tipo_equipo,
          COALESCE(d.numero_serie,'')       AS numero_serie,
          COALESCE(d.numero_interno,'')     AS numero_interno,
          qt.version_num,
          COALESCE(qt.moneda,'ARS')         AS moneda,
          qt.fecha_aprobado
        FROM ingresos t
        JOIN devices   d ON d.id = t.device_id
        LEFT JOIN customers c ON c.id = d.customer_id
        LEFT JOIN marcas    b ON b.id = d.marca_id
        LEFT JOIN models    m ON m.id = d.model_id
        LEFT JOIN quotes   qt ON qt.id = %s
        WHERE t.id = %s
        """,
        [quote_id, ingreso_id],
        one=True,
    )
    return row or {}


def billing_reason(context: dict[str, Any]) -> str:
    """Por qué Cobranzas pudo haber facturado el presupuesto; vacío si no pudo."""
    if _clean(context.get("factura_numero")):
        return REASON_INVOICED
    if _clean(context.get("ingreso_estado")).lower() in BILLABLE_INGRESO_STATES:
        return REASON_CLOSED
    if context.get("ingreso_id") and _is_mg_propio(int(context["ingreso_id"])):
        return REASON_MG
    return ""


def _email_recipients() -> list[str]:
    users = active_users_for_notification(
        NOTIFICATION_KEY,
        roles=notification_allowed_roles(NOTIFICATION_KEY),
        channel="email",
        require_email=True,
    )
    return notification_email_recipients_for_users(users)


def _instruction(context: dict[str, Any]) -> str:
    factura = _clean(context.get("factura_numero"))
    if factura:
        return (
            f"La OS ya tiene registrada la factura {factura}: emitir una nota de crédito "
            "por el total de la versión anulada."
        )
    return (
        "No facturar este presupuesto. Si ya se facturó en Bejerman, emitir una nota "
        "de crédito por el total de la versión anulada."
    )


def _body(
    context: dict[str, Any],
    amounts: dict[str, Any],
    *,
    motivo: str,
    actor_name: str,
    link: str,
) -> str:
    moneda = _clean(context.get("moneda")) or "ARS"
    version = context.get("version_num")
    lines = [
        f"Se anuló por un error el presupuesto aprobado de la {_os_label(context.get('ingreso_id'))}.",
        "",
        "Qué hacer:",
        _instruction(context),
        "",
        "Motivo de la anulación:",
        _clean(motivo) or "-",
        "",
        "Presupuesto anulado:",
        f"- Versión: {version if version is not None else '-'}",
        f"- Aprobado el: {_date(context.get('fecha_aprobado'))}",
        f"- Neto: {_money(amounts['subtotal'], moneda)}",
        f"- IVA 21%: {_money(amounts['iva_21'], moneda)}",
        f"- Total: {_money(amounts['total'], moneda)}",
        f"- Anulado por: {_clean(actor_name) or '-'}",
        "",
        "Orden de servicio:",
        f"- Cliente de la orden: {_clean(context.get('cliente')) or '-'}",
        f"- Estado: {_estado_label(context.get('ingreso_estado'))}",
        f"- Factura registrada: {_clean(context.get('factura_numero')) or 'Ninguna'}",
        f"- N° interno: {_clean(context.get('numero_interno')) or '-'}",
        f"- N° de serie: {_clean(context.get('numero_serie')) or '-'}",
        f"- Marca/Modelo: {_clean(context.get('marca')) or '-'} / {_clean(context.get('modelo')) or '-'}",
        f"- Tipo: {_clean(context.get('tipo_equipo')) or '-'}",
        "",
        "La versión anulada queda en el historial del presupuesto y su PDF va adjunto. "
        "Si corresponde cobrar otro importe, se va a emitir una versión corregida.",
        "",
        f"Abrir hoja de servicio: {link}",
        "",
        "Aviso automático - no responder a este correo.",
    ]
    return _email_append_footer_text("\n".join(lines))


def notify_quote_approved_annulled(
    ingreso_id: int,
    quote_id: int,
    *,
    motivo: str,
    request: Any = None,
    actor_name: str = "",
) -> dict[str, Any]:
    """Avisa a Cobranzas (campana y correo) que se anuló un presupuesto aprobado.

    Devuelve qué se hizo para que la pantalla lo pueda contar: ``notified`` dice si
    salió el aviso, ``reason`` por qué correspondía y ``skipped`` por qué no.
    """
    context = _context(ingreso_id, quote_id)
    if not context:
        return {"notified": False, "skipped": "sin_ingreso", "emails": 0, "notifications": 0}

    reason = billing_reason(context)
    if not reason:
        return {"notified": False, "skipped": "sin_facturacion", "emails": 0, "notifications": 0}

    amounts = _quote_amounts(quote_id)
    moneda = _clean(context.get("moneda")) or "ARS"
    os_label = _os_label(ingreso_id)
    equipo = _clean(context.get("numero_interno")) or _clean(context.get("numero_serie"))
    accion = "Emitir nota de crédito" if _clean(context.get("factura_numero")) else "No facturar"
    subject = f"{os_label} - Presupuesto aprobado ANULADO - {accion}"
    if equipo:
        subject = f"{subject} ({equipo})"
    href = f"/ingresos/{ingreso_id}"
    # La versión entra en la clave: si la versión corregida también se anula, es
    # otro error y tiene que volver a avisar.
    dedupe_key = f"{NOTIFICATION_KEY}:{ingreso_id}:{quote_id}"

    notifications = emit_notification(
        NOTIFICATION_KEY,
        user_ids=user_ids_subscribed_to(NOTIFICATION_KEY, notification_allowed_roles(NOTIFICATION_KEY)),
        title=f"{os_label} - Presupuesto aprobado anulado: {accion.lower()}",
        body="\n".join(
            [
                f"Cliente: {_clean(context.get('cliente')) or '-'}",
                f"Versión {context.get('version_num') or '-'} - Total {_money(amounts['total'], moneda)}",
                f"Motivo: {_clean(motivo) or '-'}",
            ]
        ),
        href=href,
        severity="critical",
        entity_type="ingreso",
        entity_id=ingreso_id,
        dedupe_key=dedupe_key,
        payload={
            "ingreso_id": ingreso_id,
            "quote_id": quote_id,
            "version_num": context.get("version_num"),
            "factura_numero": _clean(context.get("factura_numero")),
            "motivo": _clean(motivo),
            "total": amounts["total"],
        },
    )

    recipients = _email_recipients()
    queued = {"queued": 0, "reactivated": 0}
    if recipients:
        queued = queue_notification_email(
            notification_key=NOTIFICATION_KEY,
            dedupe_key=dedupe_key,
            recipients=recipients,
            subject=subject,
            body=_body(
                context,
                amounts,
                motivo=motivo,
                actor_name=actor_name,
                link=_frontend_url(request, href),
            ),
            attachment_kind=ATTACHMENT_KIND,
            attachment_reference=f"{ingreso_id}:{quote_id}",
            # Sin el PDF el correo igual sirve: el cuerpo trae importes, motivo y link.
            attachment_context={"optional": True},
        )
    emails = int(queued.get("queued", 0)) + int(queued.get("reactivated", 0))
    logger.info(
        "presupuesto_aprobado_anulado_aviso_cobranzas",
        extra={
            "ingreso_id": ingreso_id,
            "quote_id": quote_id,
            "reason": reason,
            "recipients": len(recipients),
            "emails": emails,
            "notifications": notifications,
        },
    )
    result = {
        "notified": bool(recipients or notifications),
        "reason": reason,
        "emails": len(recipients),
        "notifications": notifications,
    }
    if not result["notified"]:
        result["skipped"] = "sin_destinatarios"
    return result
