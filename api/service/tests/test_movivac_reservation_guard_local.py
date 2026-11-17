"""Pruebas de concurrencia contra PostgreSQL temporal local, nunca producción.

Ejecutar en el espacio de red del contenedor temporal de PostgreSQL:
    python -m service.tests.test_movivac_reservation_guard_local
"""
import ipaddress
import os
import time
import unittest
from unittest.mock import patch

import django
import psycopg

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
django.setup()

from django.db import DatabaseError
from service.exceptions import handler
from service.production_reservation_lock import ProductionReservationBusy, production_reservation_lock

HOST = "127.0.0.1"
DB = "nexora_release_dev"
USER = "nexora_release"
PASSWORD = "nexora_release_dev_only"
GUARD = 726498302
STOCK = 726498301
CASES = {
    "quote_items": "qty",
    "quotes": "estado",
    "ingresos": "estado",
    "catalogo_repuestos": "activo",
    "repuestos_presupuesto_operaciones": "request_payload",
    "repuestos_stock_bejerman": "stock_real",
    "repuestos_partidas_bejerman": "fecha_vto_ingreso",
    "repuestos_stock_local": "cantidad",
    "production_orders": "status",
    "production_order_components": "requerido",
}


class GuardConcurrencyTest(unittest.TestCase):
    def setUp(self):
        self.connections = [
            psycopg.connect(host=HOST, port=5432, dbname=DB, user=USER, password=PASSWORD)
            for _ in range(3)
        ]
        for conn in self.connections:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database(),current_user,inet_server_addr()")
                db, user, host = cur.fetchone()
                self.assertEqual((db, user), (DB, USER))
                self.assertTrue(ipaddress.ip_address(host).is_loopback or ipaddress.ip_address(host).is_private)
                cur.execute("SET statement_timeout='2s'")
            conn.commit()

    def tearDown(self):
        for conn in self.connections:
            if not conn.closed:
                conn.rollback()
                conn.close()

    def execute(self, i, sql, params=None):
        with self.connections[i].cursor() as cur:
            cur.execute(sql) if params is None else cur.execute(sql, params)
            return cur.fetchone() if cur.description else None

    def test_twenty_guards_installed_and_enabled(self):
        result = self.execute(0, """SELECT count(*) FROM pg_trigger
            WHERE tgname LIKE 'trg_movi_res_%' AND NOT tgisinternal
              AND tgenabled IN ('O','A')""")
        self.assertEqual(result[0], 20)

    def test_unrelated_writers_share_guard_and_production_fails_fast(self):
        self.execute(0, "UPDATE quote_items SET qty=qty WHERE false")
        self.execute(1, "UPDATE quotes SET estado=estado WHERE false")
        self.assertEqual(self.execute(2, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (False,))
        self.connections[0].commit()
        self.assertEqual(self.execute(2, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (False,))
        self.connections[1].rollback()
        self.assertEqual(self.execute(2, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (True,))
        self.assertEqual(self.execute(2, "SELECT pg_advisory_unlock(%s)", (GUARD,)), (True,))

    def test_production_freezes_every_relevant_table_and_retry_succeeds(self):
        self.assertEqual(self.execute(0, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (True,))
        for table, column in CASES.items():
            for verb in (f"UPDATE {table} SET {column}={column} WHERE false", f"DELETE FROM {table} WHERE false", f"INSERT INTO {table} DEFAULT VALUES"):
                with self.subTest(table=table, command=verb.split()[0]):
                    started = time.monotonic()
                    with self.assertRaises(psycopg.Error) as raised:
                        self.execute(1, verb)
                    self.assertEqual(raised.exception.sqlstate, "NXP01")
                    self.assertLess(time.monotonic() - started, 1.5)
                    self.connections[1].rollback()
        # Un cambio sin efecto sobre reservas no queda bloqueado.
        self.execute(1, "UPDATE ingresos SET presupuesto_estado=presupuesto_estado WHERE false")
        self.connections[1].commit()
        self.assertEqual(self.execute(0, "SELECT pg_advisory_unlock(%s)", (GUARD,)), (True,))
        self.execute(1, "UPDATE quote_items SET qty=qty WHERE false")
        self.connections[1].commit()

    def test_exclusive_holder_can_publish_and_exclusive_outlives_transaction(self):
        self.assertEqual(self.execute(0, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (True,))
        self.execute(0, "UPDATE production_orders SET status=status WHERE false")
        self.connections[0].commit()
        with self.assertRaises(psycopg.Error) as raised:
            self.execute(1, "UPDATE quote_items SET qty=qty WHERE false")
        self.assertEqual(raised.exception.sqlstate, "NXP01")
        self.connections[1].rollback()
        self.assertEqual(self.execute(0, "SELECT pg_advisory_unlock(%s)", (GUARD,)), (True,))

    def test_opposite_lock_order_fails_instead_of_deadlocking(self):
        self.assertEqual(self.execute(0, "SELECT pg_try_advisory_lock(%s)", (STOCK,)), (True,))
        self.assertEqual(self.execute(1, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (True,))
        started = time.monotonic()
        with self.assertRaises(psycopg.Error) as raised:
            self.execute(0, "UPDATE quote_items SET qty=qty WHERE false")
        self.assertEqual(raised.exception.sqlstate, "NXP01")
        self.assertLess(time.monotonic() - started, 1.5)
        self.connections[0].rollback()
        self.assertEqual(self.execute(0, "SELECT pg_advisory_unlock(%s)", (STOCK,)), (True,))
        self.assertEqual(self.execute(1, "SELECT pg_try_advisory_lock(%s)", (STOCK,)), (True,))
        self.assertEqual(self.execute(1, "SELECT pg_advisory_unlock(%s)", (STOCK,)), (True,))
        self.assertEqual(self.execute(1, "SELECT pg_advisory_unlock(%s)", (GUARD,)), (True,))

    def test_context_manager_releases_after_exception_and_fails_before_entry(self):
        self.execute(0, "UPDATE quote_items SET qty=qty WHERE false")
        with self.assertRaises(ProductionReservationBusy):
            with production_reservation_lock():
                self.fail("No debe entrar mientras una reserva está en curso.")
        self.connections[0].rollback()
        with self.assertRaisesRegex(RuntimeError, "interrupción simulada"):
            with production_reservation_lock():
                self.assertEqual(self.execute(1, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (False,))
                raise RuntimeError("interrupción simulada")
        self.assertEqual(self.execute(1, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (True,))
        self.assertEqual(self.execute(1, "SELECT pg_advisory_unlock(%s)", (GUARD,)), (True,))

    def test_session_lock_alone_does_not_survive_a_disconnect(self):
        self.assertEqual(self.execute(0, "SELECT pg_try_advisory_lock(%s)", (GUARD,)), (True,))
        self.connections[0].close()
        # Documenta el bloqueo: un guard solo de sesión deja pasar la escritura.
        self.execute(1, "UPDATE quote_items SET qty=qty WHERE false")
        self.connections[1].commit()

    def test_only_guard_error_maps_to_http_conflict_and_rollback(self):
        with self.assertRaises(psycopg.Error) as raised:
            self.execute(0, "DO $$ BEGIN RAISE EXCEPTION USING ERRCODE='NXP01'; END $$")
        wrapped = DatabaseError("guard")
        wrapped.__cause__ = raised.exception
        with patch("service.exceptions.set_rollback") as rollback:
            response = handler(wrapped, {})
        rollback.assert_called_once_with()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "production_reservation_busy")
        self.assertIsNone(handler(DatabaseError("otro error"), {}))


class DurableBarrierProbe(GuardConcurrencyTest):
    """Experimento aislado: no modifica tablas del esquema de la aplicación."""

    def setUp(self):
        super().setUp()
        self.execute(0, "DROP TABLE IF EXISTS movivac_guard_isolation_probe")
        self.execute(0, """CREATE TABLE movivac_guard_isolation_probe
            (id integer PRIMARY KEY, version bigint UNIQUE NOT NULL, busy boolean NOT NULL)""")
        self.execute(0, "INSERT INTO movivac_guard_isolation_probe VALUES (1,0,false)")
        self.connections[0].commit()

    def tearDown(self):
        for conn in self.connections:
            if not conn.closed:
                conn.rollback()
        conn = next(conn for conn in self.connections if not conn.closed)
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS movivac_guard_isolation_probe")
        conn.commit()
        super().tearDown()

    def test_marker_survives_emitter_disconnect_and_old_snapshot_fails_closed(self):
        self.execute(1, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        self.assertEqual(self.execute(1, "SELECT busy FROM movivac_guard_isolation_probe"), (False,))
        self.execute(0, "UPDATE movivac_guard_isolation_probe SET version=version+1,busy=true WHERE id=1")
        self.connections[0].commit()
        self.connections[0].close()
        with self.assertRaises(psycopg.Error) as raised:
            self.execute(1, "SELECT version,busy FROM movivac_guard_isolation_probe FOR KEY SHARE")
        self.assertEqual(raised.exception.sqlstate, "40001")
        self.connections[1].rollback()
        self.assertEqual(self.execute(2, "SELECT busy FROM movivac_guard_isolation_probe FOR KEY SHARE"), (True,))

    def test_read_committed_sees_durable_marker_in_a_preexisting_transaction(self):
        self.assertEqual(self.execute(1, "SELECT busy FROM movivac_guard_isolation_probe"), (False,))
        self.execute(0, "UPDATE movivac_guard_isolation_probe SET version=version+1,busy=true WHERE id=1")
        self.connections[0].commit()
        self.assertEqual(self.execute(1, "SELECT busy FROM movivac_guard_isolation_probe FOR KEY SHARE"), (True,))

    def test_two_writers_share_marker_but_emitter_cannot_overtake_them(self):
        self.execute(0, "SELECT busy FROM movivac_guard_isolation_probe FOR KEY SHARE")
        self.execute(1, "SELECT busy FROM movivac_guard_isolation_probe FOR KEY SHARE")
        with self.assertRaises(psycopg.Error) as raised:
            self.execute(2, "SELECT * FROM movivac_guard_isolation_probe FOR UPDATE NOWAIT")
        self.assertEqual(raised.exception.sqlstate, "55P03")
        self.connections[2].rollback()
        self.connections[0].commit()
        self.connections[1].commit()
        self.execute(2, "UPDATE movivac_guard_isolation_probe SET version=version+1,busy=true WHERE id=1")
        self.connections[2].commit()


if __name__ == "__main__":
    unittest.main(verbosity=2)
