import json

from django.core.management.base import BaseCommand

from service.repuestos_bejerman_sync import sync_catalog
from service.repuestos_worker import run_cycle, run_loop


class Command(BaseCommand):
    help = 'Sincroniza repuestos SEPID: catálogo, subrubros, stock, compras y consumos.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
        parser.add_argument('--force', action='store_true')
        parser.add_argument('--dry-run', action='store_true', help='Previsualiza el catálogo sin escribir datos.')
        parser.add_argument('--interval', type=int, default=10)

    def handle(self, *args, **options):
        if options['dry_run']:
            result = sync_catalog(dry_run=True)
        elif options['once']:
            result = run_cycle(force=options['force'])
        else:
            run_loop(interval=options['interval'])
            return
        self.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
