from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection, transaction


class Command(BaseCommand):
    help = 'Aplica el esquema de stock unificado de repuestos SEPID (nuevos, usados y conteos).'

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise RuntimeError('El stock unificado requiere PostgreSQL.')
        schema = Path(__file__).resolve().parents[2] / 'sql' / 'repuestos_bejerman.sql'
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute(schema.read_text(encoding='utf-8'))
            cur.execute(schema.with_name('repuestos_compras.sql').read_text(encoding='utf-8'))
            cur.execute("SELECT to_regclass('repuestos_stock_bejerman'), "
                        "to_regclass('repuestos_presupuesto_operaciones'), "
                        "to_regclass('repuestos_sync_estado'), "
                        "to_regclass('repuestos_compras_historial'), "
                        "to_regclass('uq_repuesto_bejerman_codigo_normalizado'), "
                        "EXISTS(SELECT 1 FROM information_schema.columns "
                        "WHERE table_name='quote_items' AND column_name='stock_deposito'), "
                        "to_regclass('repuestos_stock_local'), "
                        "to_regclass('repuestos_partidas_bejerman'), "
                        "to_regclass('repuestos_altas_bejerman'), "
                        "to_regclass('uq_repuestos_altas_bejerman_abierta'), "
                        "to_regclass('uq_repuestos_operaciones_conteo'), "
                        "to_regclass('uq_repuestos_movimientos_taller_presupuesto'), "
                        "EXISTS(SELECT 1 FROM pg_constraint WHERE conname='chk_catalogo_repuestos_tipo_articulo'), "
                        "EXISTS(SELECT 1 FROM pg_constraint WHERE conname='chk_repuestos_operaciones_origen'), "
                        "EXISTS(SELECT 1 FROM information_schema.columns "
                        "WHERE table_name='repuestos_conteos' AND column_name='resultado'), "
                        "EXISTS(SELECT 1 FROM information_schema.columns "
                        "WHERE table_name='repuestos_movimientos' AND column_name='deposito'), "
                        "EXISTS(SELECT 1 FROM information_schema.columns "
                        "WHERE table_name='catalogo_repuestos' AND column_name='bejerman_factor_conversion'), "
                        "EXISTS(SELECT 1 FROM information_schema.columns "
                        "WHERE table_name='catalogo_repuestos' AND column_name='bejerman_tiene_um2'), "
                        "EXISTS(SELECT 1 FROM pg_constraint WHERE conname='chk_catalogo_repuestos_unidad_medida')")
            if not all(cur.fetchone()):
                raise RuntimeError('No se pudo verificar el esquema de repuestos.')
        self.stdout.write(self.style.SUCCESS('Esquema de repuestos Bejerman aplicado y verificado.'))
