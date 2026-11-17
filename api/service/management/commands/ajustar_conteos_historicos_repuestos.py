import json

from django.core.management.base import BaseCommand, CommandError

from service.repuestos_conteos import ajustar_conteos_historicos


class Command(BaseCommand):
    help = ('Ajusta en Bejerman los conteos de repuestos que se cargaron como observación '
            '(por defecto, los del 27 y 28/10/2026 en VAL). Sin --apply sólo muestra qué haría.')

    def add_arguments(self, parser):
        parser.add_argument('--desde', default='2026-10-27', help='Fecha inicial del conteo (AAAA-MM-DD).')
        parser.add_argument('--hasta', default='2026-10-28', help='Fecha final del conteo (AAAA-MM-DD).')
        parser.add_argument('--deposito', default='VAL', help='Depósito de los conteos: VAL o SAR.')
        parser.add_argument('--user-id', type=int, default=None, help='Usuario que queda como autor del ajuste.')
        parser.add_argument('--apply', action='store_true', help='Encola el ajuste. Sin esta opción no se escribe nada.')

    def handle(self, *args, **options):
        try:
            reporte = ajustar_conteos_historicos(
                desde=options['desde'], hasta=options['hasta'], deposito=options['deposito'],
                aplicar=options['apply'], user_id=options['user_id'],
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(reporte, ensure_ascii=False, indent=2, default=str))
        self.stdout.write(
            f"Ajustar: {len(reporte['ajustar'])} · sin control de stock: {len(reporte['sin_control_stock'])} · "
            f"recontar: {len(reporte['recontar'])} · reemplazados: {len(reporte['reemplazados'])} · "
            + ('APLICADO: ' + ', '.join(f"{row['tipo']} #{row['id']} ({row['renglones']} renglones)" for row in reporte['ajustes'])
               if reporte['aplicado'] else 'simulación, sin cambios')
        )
