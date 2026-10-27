from django.core.management.base import BaseCommand

from service.technical_catalog_notifications import notify_catalog_request_created
from service.views.helpers import q


class Command(BaseCommand):
    help = 'Recupera los avisos de solicitudes técnicas pendientes sin duplicarlos.'

    def handle(self, *args, **options):
        requests = q("SELECT id FROM technical_catalog_requests WHERE estado='pendiente' ORDER BY id") or []
        count = sum(notify_catalog_request_created(row['id']) for row in requests)
        self.stdout.write(self.style.SUCCESS(
            f"Solicitudes pendientes revisadas: {len(requests)}. Avisos nuevos: {count}."))
