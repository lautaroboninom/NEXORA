from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = "Aplica y verifica el esquema de órdenes de producción MoviVac."

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("Las órdenes de producción requieren PostgreSQL.")

        sql_path = Path(__file__).resolve().parents[2] / "sql" / "production_orders.sql"
        sql = sql_path.read_text(encoding="utf-8")
        durable_sql = (sql_path.parent / "production_durable_guard.sql").read_text(encoding="utf-8")
        finished_sql = (sql_path.parent / "production_finished.sql").read_text(encoding="utf-8")
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
            cursor.execute(finished_sql)
            cursor.execute(durable_sql)
            cursor.execute(
                """
                SELECT
                  to_regclass('production_orders') IS NOT NULL,
                  to_regclass('production_order_components') IS NOT NULL,
                  NOT EXISTS (
                    SELECT 1 FROM pg_trigger
                     WHERE tgname = 'trg_production_guard_reserved_stock'
                       AND tgrelid = 'catalogo_repuestos'::regclass
                       AND NOT tgisinternal
                  ),
                  to_regclass('repuestos_stock_bejerman') IS NOT NULL,
                  to_regclass('repuestos_presupuesto_operaciones') IS NOT NULL,
                  to_regprocedure('movivac_guardar_reservas()') IS NOT NULL,
                  to_regclass('production_finished_units') IS NOT NULL,
                  to_regclass('production_stock_documents') IS NOT NULL,
                  to_regclass('idx_production_finished_units_serial_key') IS NOT NULL,
                  to_regclass('uq_production_finished_article_serial') IS NOT NULL,
                  to_regclass('idx_production_stock_documents_state') IS NOT NULL,
                  to_regclass('production_component_guards') IS NOT NULL,
                  to_regclass('production_guard_epoch') IS NOT NULL,
                  to_regprocedure('movivac_guard_mark(bigint,integer[])') IS NOT NULL,
                  NOT EXISTS (SELECT 1 FROM catalogo_repuestos cr LEFT JOIN production_component_guards g ON g.repuesto_id=cr.id WHERE g.repuesto_id IS NULL),
                  (SELECT count(*) = 30 FROM pg_trigger WHERE tgname LIKE 'trg_movi_durable_%' AND tgrelid IN (SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=current_schema()) AND NOT tgisinternal AND tgenabled IN ('O','A')),
                  (SELECT count(*) = 20 FROM pg_trigger
                    WHERE tgname LIKE 'trg_movi_res_%' AND tgrelid IN (SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=current_schema()) AND NOT tgisinternal
                      AND tgenabled IN ('O','A'))
                """
            )
            if cursor.fetchone() != (True, True, True, True, True, True, True, True, True, True, True, True, True, True, True, True, True):
                raise CommandError("El esquema de producción no quedó aplicado por completo.")

        self.stdout.write(self.style.SUCCESS("Esquema de órdenes de producción aplicado y verificado."))
