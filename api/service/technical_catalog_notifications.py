"""Avisos internos de solicitudes de alta del catálogo técnico."""

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied

from . import technical_interventions as technical
from .models import User
from .notifications import emit_notification, resolve_notifications
from .views.helpers import q


REQUEST_KEY = 'solicitud_catalogo_tecnico'
RESOLVED_KEY = 'solicitud_catalogo_tecnico_resuelta'
ENTITY_TYPE = 'technical_catalog_request'


def notify_catalog_request_created(request_id):
    """Notifica una solicitud aún pendiente sin duplicar avisos al reintentar."""
    with transaction.atomic():
        row = q("""SELECT * FROM technical_catalog_requests
                   WHERE id=%s AND estado='pendiente' FOR UPDATE""", [request_id], one=True)
        if not row:
            return 0
        recipients = [user.id for user in User.objects.filter(activo=True).only('id', 'rol')
                      if technical.can_manage(user)]
        if not recipients:
            return 0
        actor = User.objects.filter(id=row['created_by']).values_list('nombre', flat=True).first()
        kind = 'trabajo' if row['tipo'] == 'trabajo' else 'repuesto'
        body = f"{actor or 'Un técnico'} solicita el alta de un {kind}: {row['nombre']}."
        if row.get('observaciones'):
            body += '\n' + row['observaciones']
        return emit_notification(
            REQUEST_KEY,
            title=f"Solicitud de alta de {kind} - OS {row['ingreso_id']:05d}",
            body=body,
            href=(f"/ingresos/{row['ingreso_id']}?tab=presupuesto"
                  f"&solicitud_catalogo={row['id']}#solicitudes-catalogo"),
            severity='warning',
            entity_type=ENTITY_TYPE,
            entity_id=row['id'],
            dedupe_key=f"solicitud_catalogo_tecnico:{row['id']}",
            payload={'solicitud_id': row['id'], 'ingreso_id': row['ingreso_id'], 'tipo': row['tipo']},
            user_ids=recipients,
        )


def notify_catalog_request_resolved(request_id):
    """Cierra el aviso pendiente y comunica el resultado al solicitante con acceso."""
    with transaction.atomic():
        row = q("""SELECT * FROM technical_catalog_requests
                   WHERE id=%s FOR UPDATE""", [request_id], one=True)
        if not row or row['estado'] not in ('aprobada', 'rechazada'):
            return 0
        resolve_notifications(REQUEST_KEY, entity_type=ENTITY_TYPE, entity_id=row['id'])
        requester = User.objects.filter(id=row['created_by'], activo=True).only('id', 'rol').first()
        if requester is None:
            return 0
        try:
            technical.ingreso_data(row['ingreso_id'], requester)
        except (NotFound, PermissionDenied):
            return 0
        kind = 'trabajo' if row['tipo'] == 'trabajo' else 'repuesto'
        body = f"{row['nombre']}."
        if row['estado'] == 'aprobada':
            table = 'technical_work_catalog' if row['tipo'] == 'trabajo' else 'catalogo_repuestos'
            item = q(f"SELECT nombre FROM {table} WHERE id=%s", [row['resolved_catalog_id']], one=True)
            if item and item['nombre'].strip().lower() != row['nombre'].strip().lower():
                body += f" Se agregó como «{item['nombre'].strip()}»."
            body += ' El artículo ya está agregado a la intervención técnica.'
        if row.get('respuesta'):
            body += '\n' + row['respuesta']
        return emit_notification(
            RESOLVED_KEY,
            title=f"Solicitud de {kind} {row['estado']} - OS {row['ingreso_id']:05d}",
            body=body,
            href=f"/ingresos/{row['ingreso_id']}?tab=diagnostico",
            entity_type=ENTITY_TYPE,
            entity_id=row['id'],
            dedupe_key=f"solicitud_catalogo_tecnico_resuelta:{row['id']}",
            payload={'solicitud_id': row['id'], 'ingreso_id': row['ingreso_id'],
                     'tipo': row['tipo'], 'estado': row['estado']},
            user_ids=[requester.id],
        )
