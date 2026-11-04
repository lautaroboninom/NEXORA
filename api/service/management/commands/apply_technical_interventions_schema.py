from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from service import technical_interventions as technical

EQUIPMENT_SEED = "technical_equipment_usage_20261030_v1"


class Command(BaseCommand):
    help = "Aplica el esquema de carga técnica y sus datos iniciales de tarifas y precios completos."

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("La carga técnica requiere PostgreSQL.")
        # Los nuevos valores de enum deben confirmarse antes de usarse.
        with connection.cursor() as cursor:
            cursor.execute("ALTER TYPE quote_estado ADD VALUE IF NOT EXISTS 'sustituido'")
        sql = (Path(__file__).resolve().parents[2] / "sql" / "technical_interventions.sql").read_text(encoding="utf-8")
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
            # Por única vez, las cargas existentes asocian sus artículos con los equipos donde se usaron.
            cursor.execute("SELECT pg_advisory_xact_lock(7162026103001)")
            cursor.execute("INSERT INTO technical_data_seeds(nombre) VALUES (%s) ON CONFLICT DO NOTHING RETURNING nombre", [EQUIPMENT_SEED])
            if cursor.fetchone():
                cursor.execute("SELECT DISTINCT ingreso_id FROM technical_intervention_items ORDER BY ingreso_id")
                for (ingreso_id,) in cursor.fetchall():
                    technical.remember_equipment(technical.ingreso_data(ingreso_id))
        self.stdout.write(self.style.SUCCESS("Esquema de carga técnica aplicado; seed de precios iniciales y equipos de uso verificados."))
