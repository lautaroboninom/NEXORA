from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from service import technical_interventions as technical
from service.views.helpers import q, exec_void

EQUIPMENT_SEED = "technical_equipment_usage_20261030_v1"
# Columnas del precio final que cubría toda la reparación, reemplazado por el cobro por trabajos.
FINAL_PRICE_COLUMNS = ("technical_final_price", "precio_u_fuera_precio_final")


def retire_final_price():
    """Los borradores cobrados con un precio final vuelven a cobrar por horas, con cada repuesto
    a su precio; lo emitido conserva sus importes. Las columnas se quitan cuando ningún
    presupuesto las usa. Devuelve los presupuestos convertidos y si quedaron columnas."""
    from service.views.quotes_views import _refresh_quote_totals
    columns = {row["column_name"] for row in q("""SELECT column_name FROM information_schema.columns
                 WHERE table_schema=current_schema() AND table_name='quote_items' AND column_name=ANY(%s)""",
                 [list(FINAL_PRICE_COLUMNS)]) or []}
    if not columns:
        return [], False
    if columns != set(FINAL_PRICE_COLUMNS):
        raise CommandError("quote_items tiene solo una de las columnas del precio final; revisala antes de continuar.")
    drafts = q("""SELECT DISTINCT p.id,p.ingreso_id FROM quotes p JOIN quote_items i ON i.quote_id=p.id
                  WHERE p.estado='pendiente' AND (i.technical_final_price OR i.precio_u_fuera_precio_final IS NOT NULL)
                  ORDER BY p.id""") or []
    for draft in drafts:
        exec_void("""UPDATE quote_items SET precio_u=precio_u_fuera_precio_final,precio_u_fuera_precio_final=NULL
                     WHERE quote_id=%s AND precio_u_fuera_precio_final IS NOT NULL""", [draft["id"]])
        exec_void("DELETE FROM quote_items WHERE quote_id=%s AND technical_final_price", [draft["id"]])
        exec_void("""UPDATE quotes SET labor_snapshot=(COALESCE(labor_snapshot,'{}'::jsonb)-'precio_final_trabajo_id'-'nombre_precio_final'
                     -'tarifa_precio_final'-'requiere_seleccion_precio_final')||'{"modo_cobro":"horas"}'::jsonb WHERE id=%s""", [draft["id"]])
        technical._labor(draft["ingreso_id"], draft["id"])
        _refresh_quote_totals(draft["id"])
    remaining = bool(q("SELECT 1 AS x FROM quote_items WHERE technical_final_price OR precio_u_fuera_precio_final IS NOT NULL LIMIT 1"))
    if not remaining:
        exec_void("ALTER TABLE quote_items DROP COLUMN technical_final_price, DROP COLUMN precio_u_fuera_precio_final")
    return drafts, remaining


class Command(BaseCommand):
    help = "Aplica el esquema de carga técnica y sus datos iniciales de tarifas y precios de trabajos."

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
            drafts, remaining = retire_final_price()
        for draft in drafts:
            self.stdout.write(f"Presupuesto {draft['id']} (OS {draft['ingreso_id']}): dejó el precio final y pasó a cobrarse por horas.")
        if remaining:
            self.stdout.write(self.style.WARNING("Hay presupuestos emitidos con precio final: se conservan sus columnas y sus importes."))
        self.stdout.write(self.style.SUCCESS("Esquema de carga técnica aplicado; seed de precios iniciales y equipos de uso verificados."))
