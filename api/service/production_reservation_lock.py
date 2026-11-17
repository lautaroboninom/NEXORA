"""Bloqueo de lectura coherente para el circuito de fabricación.

Los cambios de reservas toman el mismo identificador en modo compartido y
transaccional mediante triggers. La fabricación lo toma de forma exclusiva
antes del bloqueo de sincronización de stock y lo conserva hasta conciliar.
"""
from contextlib import contextmanager

from django.db import connection
from rest_framework.exceptions import APIException


PRODUCTION_RESERVATION_LOCK = 726498302
RESERVATION_LOCK_SQLSTATE = "NXP01"


class ProductionReservationBusy(APIException):
    status_code = 409
    default_code = "production_reservation_busy"
    default_detail = "Hay cambios de stock o presupuestos en curso. Volvé a intentarlo."


@contextmanager
def production_reservation_lock():
    """No espera mientras otra transacción ya modificó reservas."""
    if connection.vendor != "postgresql":
        raise RuntimeError("La producción requiere PostgreSQL.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [PRODUCTION_RESERVATION_LOCK])
        acquired = cursor.fetchone()[0]
    if not acquired:
        raise ProductionReservationBusy()
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [PRODUCTION_RESERVATION_LOCK])



def _owns_production_lock():
    with connection.cursor() as cursor:
        cursor.execute("""SELECT EXISTS(SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid()
            AND locktype='advisory' AND classid=0 AND objid=%s AND objsubid=1
            AND mode='ExclusiveLock' AND granted)""", [PRODUCTION_RESERVATION_LOCK])
        return bool(cursor.fetchone()[0])


@contextmanager
def production_guard_owner(order_id):
    """Vincula la sesión al reconciliador; nunca recupera un bloqueo perdido."""
    if not _owns_production_lock():
        raise RuntimeError("Se perdió el bloqueo de producción; la orden requiere revisión.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('nexora.production_guard_order_id', %s, false)", [str(int(order_id))])
    try:
        yield
    finally:
        if connection.connection is not None:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('nexora.production_guard_order_id', '', false)")
            except Exception:
                # Una conexión perdida ya no conserva el valor de sesión ni el bloqueo.
                pass


def require_production_guard_owner(order_id):
    """Falla cerrado si se reconectó la base mientras se llamaba al SDK."""
    with connection.cursor() as cursor:
        cursor.execute("""SELECT current_setting('nexora.production_guard_order_id', true),
            EXISTS(SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'
              AND classid=0 AND objid=%s AND objsubid=1 AND mode='ExclusiveLock' AND granted)""",
            [PRODUCTION_RESERVATION_LOCK])
        owner, acquired = cursor.fetchone()
    if owner != str(int(order_id)) or not acquired:
        raise RuntimeError("Se perdió el bloqueo de producción; la orden requiere revisión.")
