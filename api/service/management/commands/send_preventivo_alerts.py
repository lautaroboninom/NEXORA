import logging
from django.conf import settings
from django.core.management.base import BaseCommand
from django.core.mail import send_mail

from service.views.helpers import _email_append_footer_text, mg_estado_select_sql, q
from service.notifications import (
    emit_notification,
    filter_email_recipients_by_preference,
    resolve_notifications,
)

logger = logging.getLogger(__name__)


def _frontend_link(path: str) -> str:
    base = (getattr(settings, "PUBLIC_WEB_URL", "") or getattr(settings, "FRONTEND_ORIGIN", "")).strip()
    if base:
        return f"{base.rstrip('/')}{path}"
    return path


def _send(subject, body, recipients):
    if not recipients:
        return False
    try:
        sent = send_mail(
            subject,
            body,
            getattr(settings, "DEFAULT_FROM_EMAIL", None),
            recipients,
            fail_silently=False,
        )
        return bool(sent and sent > 0)
    except Exception:
        logger.exception("preventivo_alerts send failed")
        return False


class Command(BaseCommand):
    help = "Envia resumen diario de mantenimientos preventivos proximos/vencidos (rol jefe)"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="No envia emails; solo muestra conteos.")
        parser.add_argument("--limit", type=int, default=0, help="Limitar items en el resumen.")

    def handle(self, *args, **opts):
        if not getattr(settings, "PREVENTIVO_ALERT_ENABLED", True):
            self.stdout.write("PREVENTIVO_ALERT_ENABLED=0; skip")
            return

        try:
            q("SELECT 1 FROM preventivo_planes LIMIT 1")
        except Exception:
            self.stderr.write("Tabla preventivo_planes no existe. Ejecuta apply_preventivos_schema.")
            return

        recipients = [
            r.get("email")
            for r in (
                q(
                    """
                    SELECT DISTINCT LOWER(email) AS email
                      FROM users
                     WHERE activo=true
                       AND rol IN ('jefe','jefe_suplente')
                       AND COALESCE(email,'') <> ''
                    """
                )
                or []
            )
            if r.get("email")
        ]
        if not recipients:
            self.stdout.write("No hay destinatarios activos con rol jefe.")
            return
        # La campana usa la lista completa; el correo, sólo los jefes que
        # dejaron prendido el canal Mail en el centro de notificaciones.
        campana = list(recipients)

        has_repuestos = True
        try:
            q("SELECT 1 FROM preventivo_plan_repuestos LIMIT 1")
        except Exception:
            has_repuestos = False

        if has_repuestos:
            rows = q(
                f"""
                WITH plans AS (
                  SELECT
                    p.id AS plan_id,
                    p.scope_type::text AS scope_type,
                    p.device_id,
                    p.customer_id,
                    p.periodicidad_valor,
                    p.periodicidad_unidad::text AS periodicidad_unidad,
                    COALESCE(prn.repuesto_aviso_anticipacion_dias, p.aviso_anticipacion_dias) AS aviso_anticipacion_dias,
                    COALESCE(prn.repuesto_ultima_revision_fecha, p.ultima_revision_fecha) AS ultima_revision_fecha,
                    COALESCE(prn.repuesto_proxima_revision_fecha, p.proxima_revision_fecha) AS proxima_revision_fecha,
                    COALESCE(prn.repuesto_nombre, '') AS repuesto_proximo_nombre,
                    COALESCE(cdev.razon_social, ccust.razon_social, '') AS cliente,
                    COALESCE(d.numero_interno,'') AS numero_interno,
                    COALESCE(d.numero_serie,'') AS numero_serie,
                    {mg_estado_select_sql()}
                    COALESCE(b.nombre,'') AS marca,
                    COALESCE(m.nombre,'') AS modelo
                  FROM preventivo_planes p
                  LEFT JOIN devices d ON d.id = p.device_id
                  LEFT JOIN customers cdev ON cdev.id = d.customer_id
                  LEFT JOIN customers ccust ON ccust.id = p.customer_id
                  LEFT JOIN marcas b ON b.id = d.marca_id
                  LEFT JOIN models m ON m.id = d.model_id
                  LEFT JOIN LATERAL (
                    SELECT
                      COALESCE(pr.nombre_repuesto,'') AS repuesto_nombre,
                      pr.aviso_anticipacion_dias AS repuesto_aviso_anticipacion_dias,
                      pr.ultima_revision_fecha AS repuesto_ultima_revision_fecha,
                      pr.proxima_revision_fecha AS repuesto_proxima_revision_fecha
                    FROM preventivo_plan_repuestos pr
                    WHERE pr.plan_id = p.id
                      AND pr.activa = true
                    ORDER BY
                      CASE WHEN pr.proxima_revision_fecha IS NULL THEN 1 ELSE 0 END,
                      pr.proxima_revision_fecha ASC,
                      pr.id ASC
                    LIMIT 1
                  ) prn ON TRUE
                  WHERE p.activa = true
                    AND COALESCE(prn.repuesto_proxima_revision_fecha, p.proxima_revision_fecha) IS NOT NULL
                )
                SELECT
                  plans.*,
                  CASE
                    WHEN CURRENT_DATE > plans.proxima_revision_fecha THEN 'vencido'
                    WHEN (CURRENT_DATE + (COALESCE(plans.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= plans.proxima_revision_fecha THEN 'proximo'
                    ELSE 'al_dia'
                  END AS preventivo_estado,
                  (plans.proxima_revision_fecha - CURRENT_DATE) AS dias_restantes
                FROM plans
                WHERE
                  CURRENT_DATE > plans.proxima_revision_fecha
                  OR (CURRENT_DATE + (COALESCE(plans.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= plans.proxima_revision_fecha
                ORDER BY plans.proxima_revision_fecha ASC, plans.plan_id ASC
                """
            ) or []
        else:
            rows = q(
                f"""
                WITH plans AS (
                  SELECT
                    p.id AS plan_id,
                    p.scope_type::text AS scope_type,
                    p.device_id,
                    p.customer_id,
                    p.periodicidad_valor,
                    p.periodicidad_unidad::text AS periodicidad_unidad,
                    p.aviso_anticipacion_dias,
                    p.ultima_revision_fecha,
                    p.proxima_revision_fecha,
                    ''::text AS repuesto_proximo_nombre,
                    COALESCE(cdev.razon_social, ccust.razon_social, '') AS cliente,
                    COALESCE(d.numero_interno,'') AS numero_interno,
                    COALESCE(d.numero_serie,'') AS numero_serie,
                    {mg_estado_select_sql()}
                    COALESCE(b.nombre,'') AS marca,
                    COALESCE(m.nombre,'') AS modelo
                  FROM preventivo_planes p
                  LEFT JOIN devices d ON d.id = p.device_id
                  LEFT JOIN customers cdev ON cdev.id = d.customer_id
                  LEFT JOIN customers ccust ON ccust.id = p.customer_id
                  LEFT JOIN marcas b ON b.id = d.marca_id
                  LEFT JOIN models m ON m.id = d.model_id
                  WHERE p.activa = true
                    AND p.proxima_revision_fecha IS NOT NULL
                )
                SELECT
                  plans.*,
                  CASE
                    WHEN CURRENT_DATE > plans.proxima_revision_fecha THEN 'vencido'
                    WHEN (CURRENT_DATE + (COALESCE(plans.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= plans.proxima_revision_fecha THEN 'proximo'
                    ELSE 'al_dia'
                  END AS preventivo_estado,
                  (plans.proxima_revision_fecha - CURRENT_DATE) AS dias_restantes
                FROM plans
                WHERE
                  CURRENT_DATE > plans.proxima_revision_fecha
                  OR (CURRENT_DATE + (COALESCE(plans.aviso_anticipacion_dias,30) * INTERVAL '1 day'))::date >= plans.proxima_revision_fecha
                ORDER BY plans.proxima_revision_fecha ASC, plans.plan_id ASC
                """
            ) or []

        if not rows:
            resolve_notifications("preventivo_vencido", entity_type="preventivo", entity_id="vencidos")
            resolve_notifications("preventivo_proximo", entity_type="preventivo", entity_id="proximos")
            self.stdout.write("No hay preventivos para alertar.")
            return

        limit = int(opts.get("limit") or 0)
        if limit > 0:
            rows = rows[:limit]

        vencidos = [r for r in rows if (r.get("preventivo_estado") or "") == "vencido"]
        proximos = [r for r in rows if (r.get("preventivo_estado") or "") == "proximo"]

        def preventivo_href(row):
            if row.get("device_id"):
                return f"/equipos?tab=preventivos&device_id={row['device_id']}"
            if row.get("customer_id"):
                return f"/equipos?tab=instituciones&institucion_id={row['customer_id']}"
            return "/equipos?tab=preventivos"

        def fmt_row(r):
            if r.get("scope_type") == "device":
                equipo = " | ".join(
                    p for p in [r.get("marca") or "", r.get("modelo") or ""] if p
                ) or "-"
                interno = (r.get("numero_interno") or "").strip()
                serie = (r.get("numero_serie") or "").strip()
                # Un MG vendido es histórico: el equipo ya se identifica por su N/S.
                if str(r.get("mg_estado") or "").strip().lower() == "inactivo_venta":
                    interno = ""
                ns = interno or serie or "-"
                detail = (
                    f"- Plan #{r.get('plan_id')} | Cliente: {r.get('cliente') or '-'} | "
                    f"Equipo: {equipo} | Serie: {ns} | Próxima: {r.get('proxima_revision_fecha')} | "
                    f"Repuesto: {(r.get('repuesto_proximo_nombre') or '-') } | "
                    f"Dias: {r.get('dias_restantes')}"
                )
            else:
                detail = (
                    f"- Plan #{r.get('plan_id')} | Institucion: {r.get('cliente') or '-'} | "
                    f"Próxima: {r.get('proxima_revision_fecha')} | Días: {r.get('dias_restantes')}"
                )
            return f"{detail}\n  Abrir: {_frontend_link(preventivo_href(r))}"

        vencidos_recipients = filter_email_recipients_by_preference("preventivo_vencido", campana)
        proximos_recipients = filter_email_recipients_by_preference("preventivo_proximo", campana)

        if opts.get("dry_run"):
            self.stdout.write(f"[DRY] destinatarios de vencidos: {', '.join(vencidos_recipients)}")
            self.stdout.write(f"[DRY] destinatarios de próximos: {', '.join(proximos_recipients)}")
            self.stdout.write(f"[DRY] vencidos={len(vencidos)} próximos={len(proximos)} total={len(rows)}")
            return

        try:
            # Sin la fecha en el dedupe: el resumen es siempre el mismo renglón
            # de la campana, que se actualiza con el conteo del día.
            if vencidos:
                emit_notification(
                    "preventivo_vencido",
                    emails=campana,
                    title=f"Preventivos vencidos: {len(vencidos)}",
                    body="\n".join(fmt_row(r) for r in vencidos[:8]),
                    href=preventivo_href(vencidos[0]),
                    severity="critical",
                    entity_type="preventivo",
                    entity_id="vencidos",
                    dedupe_key="preventivo_vencido",
                    payload={"count": len(vencidos)},
                    push=True,
                    refresh=True,
                )
            else:
                resolve_notifications("preventivo_vencido", entity_type="preventivo", entity_id="vencidos")
            if proximos:
                emit_notification(
                    "preventivo_proximo",
                    emails=campana,
                    title=f"Preventivos próximos: {len(proximos)}",
                    body="\n".join(fmt_row(r) for r in proximos[:8]),
                    href=preventivo_href(proximos[0]),
                    severity="warning",
                    entity_type="preventivo",
                    entity_id="proximos",
                    dedupe_key="preventivo_proximo",
                    payload={"count": len(proximos)},
                    push=True,
                    refresh=True,
                )
            else:
                resolve_notifications("preventivo_proximo", entity_type="preventivo", entity_id="proximos")
        except Exception:
            logger.exception(
                "No se pudieron crear las notificaciones de preventivos",
                extra={"vencidos": len(vencidos), "proximos": len(proximos)},
            )

        sent = 0
        failed = []
        for label, category, recipients in (
            ("vencidos", vencidos, vencidos_recipients),
            ("próximos", proximos, proximos_recipients),
        ):
            if not category or not recipients:
                continue
            lines = [
                f"Mantenimientos preventivos {label}",
                "",
                *(fmt_row(row) for row in category),
                "",
                f"Abrir agenda: {_frontend_link(preventivo_href(category[0]))}",
                "Aviso automático - no responder a este correo.",
            ]
            subject = f"Preventivos {label}: {len(category)}"
            body = _email_append_footer_text("\n".join(lines))
            if _send(subject, body, recipients):
                sent += len(recipients)
            else:
                failed.append(label)
        self.stdout.write(f"Resumen preventivos procesado. correos_enviados={sent}")
        if failed:
            self.stderr.write(f"Falló el envío del resumen de: {', '.join(failed)}")
