from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = "Aplica y verifica el esquema de unidades y documentos de producción."

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("Las órdenes de producción requieren PostgreSQL.")
        sql = (Path(__file__).resolve().parents[2] / "sql" / "production_finished.sql").read_text(encoding="utf-8")
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
            cursor.execute("""
                SELECT to_regclass('production_finished_units') IS NOT NULL,
                       to_regclass('production_stock_documents') IS NOT NULL,
                       to_regclass('idx_production_finished_units_serial_key') IS NOT NULL,
                       to_regclass('idx_production_stock_documents_state') IS NOT NULL
            """)
            if cursor.fetchone() != (True, True, True, True):
                raise CommandError("El esquema de producción terminada no quedó aplicado por completo.")
        self.stdout.write(self.style.SUCCESS("Esquema de unidades y documentos aplicado y verificado."))
