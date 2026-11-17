"""Ciclos independientes: un fallo de catálogo no borra las existencias leídas."""
import logging
import time

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from .repuestos_bejerman_sync import sync_catalog, sync_partidas, sync_stock
from .repuestos_compras import sync_repuestos_purchase_history
from .repuestos_movimientos import process_pending_operations
from .repuestos_stock import execute, query, stock_lock

logger = logging.getLogger(__name__)
_factor_checked = False


def _factor_backfill_pending():
    """Una vez por proceso: si falta el factor de conversión, se relee el catálogo
    en el primer ciclo en vez de esperar las seis horas del intervalo."""
    global _factor_checked
    if _factor_checked:
        return False
    _factor_checked = True
    row = query("SELECT EXISTS(SELECT 1 FROM catalogo_repuestos WHERE bejerman_codigo IS NOT NULL "
                "AND bejerman_factor_conversion IS NULL) AS falta", one=True)
    return bool(row and row.get('falta'))


def run_cycle(force=False):
    if not getattr(settings, 'BEJERMAN_REPUESTOS_SYNC_ENABLED', True):
        return {'disabled': True}
    with stock_lock(blocking=False) as acquired:
        if not acquired:
            return {'running': True}
        state = query("SELECT * FROM repuestos_sync_estado WHERE company_key='SEPID'", one=True) or {}
        force = force or bool(state.get('requested'))
        execute("UPDATE repuestos_sync_estado SET running=TRUE,requested=FALSE,updated_at=NOW() WHERE company_key='SEPID'")
        errors, results = [], {}
        now = timezone.now()
        def due(field, seconds):
            return force or not state.get(field) or (now - state[field]).total_seconds() >= seconds
        tasks = (
            ('catalogo', 'last_catalog_at', getattr(settings, 'BEJERMAN_REPUESTOS_CATALOG_SECONDS', 21600), sync_catalog),
            ('stock', 'last_stock_at', getattr(settings, 'BEJERMAN_REPUESTOS_STOCK_SECONDS', 60), sync_stock),
            ('partidas', 'last_partidas_at', getattr(settings, 'BEJERMAN_REPUESTOS_PARTIDAS_SECONDS', 600), sync_partidas),
            ('compras', 'last_purchases_at', getattr(settings, 'BEJERMAN_REPUESTOS_PURCHASE_SECONDS', 300), sync_repuestos_purchase_history),
        )
        try:
            factor_pending = _factor_backfill_pending()
            for name, field, interval, function in tasks:
                if not due(field, max(10, interval)) and not (name == 'catalogo' and factor_pending):
                    continue
                try:
                    results[name] = function()
                    if name == 'compras':
                        execute("UPDATE repuestos_sync_estado SET last_purchases_at=NOW(),last_history_at=NOW() WHERE company_key='SEPID'")
                except Exception as exc:
                    errors.append(f'{name}: {exc}')
                    logger.exception('repuestos_sync_%s', name)
            results['operaciones'] = process_pending_operations()
        finally:
            execute("UPDATE repuestos_sync_estado SET running=FALSE,last_error=%s,updated_at=NOW() WHERE company_key='SEPID'", ['\n'.join(errors) or None])
        return {**results, 'errors': errors}


def run_loop(interval=10):
    while True:
        try:
            run_cycle()
        except Exception:
            logger.exception('repuestos_worker_failed')
        finally:
            close_old_connections()
        time.sleep(max(5, interval))
