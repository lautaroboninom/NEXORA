"""Recordatorio diario para Recepción: órdenes con el remito emitido que nadie marcó «Entregar».

Recepción emite el remito desde la orden y, cuando el equipo o la mercadería sale, muchas veces
no vuelve a apretar «Entregar». La orden queda en «armado_pendiente_entrega» indefinidamente:
las ventas no le llegan a Cobranzas para facturar y la orden aparece semanas después, cuando
alguien limpia la lista a mano. El aviso de la mañana enumera las que tienen el remito de un día
anterior y se repite cada mañana mientras sigan abiertas.
"""

from datetime import datetime, time
from uuid import uuid4

from django.core.management.base import BaseCommand
from django.db import connection
from django.utils import timezone

from service.notification_email_outbox import queue_notification_email
from service.notifications import (
    DELIVERY_NOTIFICATION_ROLES,
    _frontend_link,
    active_users_for_notification,
    emit_notification,
    notification_email_recipients_for_users,
    resolve_notifications,
    user_ids_subscribed_to,
)
from service.views.helpers import _email_append_footer_text


NOTIFICATION_KEY = "sales_order_delivery_pending"
DELIVERY_ORDERS_PATH = "/administracion/ordenes-entrega?estado=armado_pendiente_entrega"
# La campana muestra las más viejas; el correo, la lista entera hasta este tope.
BELL_LISTED = 5


def pending_delivery_orders(before):
    """Órdenes con remito emitido antes de ``before`` que siguen sin «Entregar»."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT o.id, o.order_number, o.customer_name, o.delivery_type, o.remito_number,
                   COALESCE(o.prepared_at, o.created_at) AS remito_at
              FROM delivery_orders o
             WHERE o.status = 'armado_pendiente_entrega'
               AND NULLIF(BTRIM(COALESCE(o.remito_number, '')), '') IS NOT NULL
               AND COALESCE(o.prepared_at, o.created_at) < %s
             ORDER BY remito_at ASC, o.order_number ASC
            """,
            [before],
        )
        columns = [col[0] for col in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


def _days_label(remito_at, today):
    days = (today - timezone.localtime(remito_at).date()).days
    if days <= 1:
        return "desde ayer"
    return f"hace {days} días"


def _short_remito(remito_number):
    # Una orden con varios remitos los guarda como «A / B / C»: en el aviso alcanza con el
    # primero y la cantidad.
    parts = [part.strip() for part in str(remito_number or "").split(" / ") if part.strip()]
    if len(parts) <= 1:
        return parts[0] if parts else "-"
    return f"{parts[0]} y {len(parts) - 1} más"


def _order_line(order, today):
    return (
        f"- {order.get('order_number') or '-'} | {order.get('customer_name') or '-'} | "
        f"{_short_remito(order.get('remito_number'))} | {_days_label(order['remito_at'], today)}"
    )


def _bell_body(orders, today):
    listed = [
        f"{order.get('order_number') or '-'} ({order.get('customer_name') or '-'}, "
        f"{_days_label(order['remito_at'], today)})"
        for order in orders[:BELL_LISTED]
    ]
    extra = len(orders) - len(listed)
    text = "Si ya salieron, abrí cada orden y apretá «Entregar»: " + "; ".join(listed)
    if extra > 0:
        text += f"; y {extra} más"
    return text + "."


def _email_body(user, orders, today):
    lines = [
        f"Hola {user.get('nombre') or ''},",
        "",
        f"Hay {len(orders)} orden(es) de entrega con el remito emitido que todavía no se marcaron entregadas.",
        "Si el equipo o la mercadería ya salió, abrí la orden y apretá «Entregar». Mientras no se marque,",
        "la orden sigue abierta y las ventas no le llegan a Cobranzas para facturar.",
        "",
        "Órdenes:",
    ]
    lines.extend(_order_line(order, today) for order in orders)
    lines.extend(["", "Ver las órdenes:", _frontend_link(DELIVERY_ORDERS_PATH)])
    return _email_append_footer_text("\n".join(lines))


class Command(BaseCommand):
    help = "Le recuerda a Recepción las órdenes con remito emitido que siguen sin «Entregar»"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--force", action="store_true")

    def handle(self, *args, **opts):
        dry_run = bool(opts["dry_run"])
        force = bool(opts["force"])

        today = timezone.localdate()
        start_of_today = timezone.make_aware(datetime.combine(today, time.min), timezone.get_current_timezone())
        orders = pending_delivery_orders(start_of_today)

        if not orders:
            # Sin pendientes, el aviso de ayer ya no corresponde: se cierra solo.
            if not dry_run:
                resolve_notifications(NOTIFICATION_KEY)
            self.stdout.write("Sin órdenes con remito pendientes de «Entregar».")
            return

        title = f"Órdenes con remito sin «Entregar»: {len(orders)}"
        bell_body = _bell_body(orders, today)
        payload = {
            "total": len(orders),
            "orders": [
                {"id": o["id"], "orderNumber": o.get("order_number"), "remitoNumber": o.get("remito_number")}
                for o in orders
            ],
        }

        # Recepción lo recibe por defecto; los otros roles de entregas, si lo prenden.
        bell_user_ids = user_ids_subscribed_to(NOTIFICATION_KEY, DELIVERY_NOTIFICATION_ROLES)
        email_users = active_users_for_notification(
            NOTIFICATION_KEY, roles=DELIVERY_NOTIFICATION_ROLES, require_email=True
        )

        if dry_run:
            self.stdout.write(f"DRY-RUN {len(orders)} orden(es); campana={len(bell_user_ids)} correo={len(email_users)}")
            for order in orders:
                self.stdout.write(_order_line(order, today))
            return

        notified = 0
        if bell_user_ids:
            # Clave estable y refresh: un renglón por persona que se actualiza cada mañana. Como el
            # texto cambia con los días que lleva cada orden, vuelve a quedar sin leer mientras haya
            # pendientes; si Recepción las entrega todas, la corrida siguiente lo cierra.
            notified = emit_notification(
                NOTIFICATION_KEY,
                user_ids=bell_user_ids,
                title=title,
                body=bell_body,
                href=DELIVERY_ORDERS_PATH,
                severity="warning",
                entity_type="delivery_order",
                entity_id="pending_delivery",
                dedupe_key=NOTIFICATION_KEY,
                payload=payload,
                push=True,
                refresh=True,
            )

        queued = 0
        skipped = 0
        dedupe_key = f"{NOTIFICATION_KEY}:{today.isoformat()}"
        for user in email_users:
            result = queue_notification_email(
                notification_key=NOTIFICATION_KEY,
                dedupe_key=f"{dedupe_key}:force:{uuid4()}" if force else dedupe_key,
                recipients=notification_email_recipients_for_users([user]),
                subject=title,
                body=_email_body(user, orders, today),
            )
            queued += int(result["queued"] + result["reactivated"])
            skipped += int(result["duplicates"])

        self.stdout.write(
            f"Recordatorio de entregas procesado. ordenes={len(orders)} campana={notified} "
            f"encolados={queued} omitidos={skipped}"
        )
