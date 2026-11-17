from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from service.production_reconciliation import reconcile_production_order


class Command(BaseCommand):
    help = "Consulta y concilia una orden MoviVac sin reenviar comprobantes."

    def add_arguments(self, parser):
        parser.add_argument("order_id", type=int, help="Identificador interno de la orden de producción.")
        parser.add_argument("--actor-user-id", type=int, required=True, help="Usuario activo responsable de la conciliación.")
        parser.add_argument("--aplicar", action="store_true", help="Guarda la conciliación y libera la barrera si hay evidencia completa.")

    def handle(self, *args, **options):
        try:
            reconcile_production_order(options["order_id"], options["actor_user_id"], apply=options["aplicar"])
        except (ValidationError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        if options["aplicar"]:
            self.stdout.write(self.style.SUCCESS("Orden conciliada; no se reenvió ningún comprobante."))
        else:
            self.stdout.write(self.style.SUCCESS("Evidencia y stock coinciden. Vista previa: no se modificó la orden."))
