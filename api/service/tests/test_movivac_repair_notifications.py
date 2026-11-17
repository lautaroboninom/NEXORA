from decimal import Decimal
from unittest import skipUnless

from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from service.models import User
from service.movivac_repair_notifications import es_movivac, notify_movivac_reparado


class EsMovivacTest(SimpleTestCase):
    def test_variantes_de_la_marca(self):
        self.assertTrue(es_movivac("Movi-vac", "A-550"))
        self.assertTrue(es_movivac("MOVIVAC", ""))
        self.assertTrue(es_movivac("Movi Vac", "A-220"))

    def test_modelo_cargado_con_otra_marca(self):
        self.assertTrue(es_movivac("Tronik", "Movivac A-550"))

    def test_otros_equipos(self):
        self.assertFalse(es_movivac("Philips", "DreamStation"))
        self.assertFalse(es_movivac(None, None))


@skipUnless(connection.vendor == "postgresql", "Requiere PostgreSQL")
@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND="service.email_backend.EmailBackend",
    EMAIL_DELIVERY_ASYNC=True,
)
class MovivacReparadoNotificationTest(TestCase):
    @classmethod
    def setUpClass(cls):
        with connection.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id BIGSERIAL PRIMARY KEY,
                    nombre TEXT,
                    email VARCHAR(320) UNIQUE,
                    hash_pw TEXT,
                    rol TEXT,
                    activo BOOLEAN DEFAULT TRUE
                )
                """
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS customers (id BIGSERIAL PRIMARY KEY, razon_social TEXT NOT NULL)"
            )
            cur.execute("CREATE TABLE IF NOT EXISTS marcas (id BIGSERIAL PRIMARY KEY, nombre TEXT)")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS models (id BIGSERIAL PRIMARY KEY, marca_id INTEGER NULL, nombre TEXT)"
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    id BIGSERIAL PRIMARY KEY,
                    customer_id INTEGER NULL,
                    marca_id INTEGER NULL,
                    model_id INTEGER NULL,
                    numero_serie TEXT NULL
                )
                """
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS ingresos (id BIGSERIAL PRIMARY KEY, device_id INTEGER NULL, estado TEXT)"
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS quotes (
                    id BIGSERIAL PRIMARY KEY,
                    ingreso_id INTEGER NOT NULL,
                    version_num INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS quote_items (
                    id BIGSERIAL PRIMARY KEY,
                    quote_id INTEGER NOT NULL,
                    tipo TEXT NOT NULL,
                    descripcion TEXT NOT NULL,
                    qty NUMERIC(12,2) NOT NULL DEFAULT 0,
                    precio_u NUMERIC(12,2) NOT NULL DEFAULT 0
                )
                """
            )
            # Las tablas base pueden venir de otro módulo de tests: las columnas
            # que usa el aviso se agregan acá.
            for statement in (
                "ALTER TABLE models ADD COLUMN IF NOT EXISTS tipo_equipo TEXT",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS numero_interno TEXT NULL",
                "ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS asignado_a INTEGER NULL",
                "ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS resolucion TEXT NULL",
                "ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS trabajos_realizados TEXT NULL",
                "ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS repuesto_codigo TEXT NULL",
            ):
                cur.execute(statement)

        call_command("apply_notifications_schema", verbosity=0)
        super().setUpClass()

    @classmethod
    def _last_id(cls, cur, table):
        cur.execute("SELECT currval(pg_get_serial_sequence(%s, 'id'))", [table])
        return int(cur.fetchone()[0])

    def setUp(self):
        super().setUp()
        with connection.cursor() as cur:
            for table in (
                "notification_email_outbox",
                "notifications",
                "notification_user_preferences",
                "notification_email_addresses",
                "quote_items",
                "quotes",
                "ingresos",
                "devices",
                "models",
                "marcas",
                "customers",
            ):
                cur.execute(f"DELETE FROM {table}")

        User.objects.all().delete()
        self.produccion = User.objects.create(
            nombre="Producción", email="produccion@example.com", hash_pw="", rol="tecnico", activo=True
        )
        self.tecnico = User.objects.create(
            nombre="Técnico", email="tecnico@example.com", hash_pw="", rol="tecnico", activo=True
        )
        self.jefe = User.objects.create(
            nombre="Jefe", email="jefe@example.com", hash_pw="", rol="jefe", activo=True
        )

    # ------------------------------------------------------------------ utils

    def _prender(self, user):
        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO notification_user_preferences
                  (user_id, notification_key, enabled, bell_enabled, email_enabled, push_enabled)
                VALUES (%s,'reparacion_movivac',TRUE,TRUE,TRUE,FALSE)
                """,
                [user.id],
            )

    def _seed(self, *, marca="Movi-vac", modelo="A-550", resolucion="reparado"):
        with connection.cursor() as cur:
            cur.execute("INSERT INTO customers (razon_social) VALUES ('ARGENTINA DE GASES S.A.')")
            customer_id = self._last_id(cur, "customers")
            cur.execute("INSERT INTO marcas (nombre) VALUES (%s)", [marca])
            marca_id = self._last_id(cur, "marcas")
            cur.execute(
                "INSERT INTO models (marca_id, nombre, tipo_equipo) VALUES (%s,%s,'Aspirador a baterías')",
                [marca_id, modelo],
            )
            model_id = self._last_id(cur, "models")
            cur.execute(
                "INSERT INTO devices (customer_id, marca_id, model_id, numero_serie) VALUES (%s,%s,%s,'A4-0269')",
                [customer_id, marca_id, model_id],
            )
            device_id = self._last_id(cur, "devices")
            cur.execute(
                """
                INSERT INTO ingresos (device_id, estado, asignado_a, resolucion, trabajos_realizados)
                VALUES (%s,'reparado',%s,%s,'Cambio de compresor')
                """,
                [device_id, self.tecnico.id, resolucion],
            )
            ingreso_id = self._last_id(cur, "ingresos")
            # Dos versiones: el aviso tiene que listar sólo la vigente.
            cur.execute("INSERT INTO quotes (ingreso_id, version_num) VALUES (%s,1)", [ingreso_id])
            vieja = self._last_id(cur, "quotes")
            cur.execute(
                "INSERT INTO quote_items (quote_id, tipo, descripcion, qty) VALUES (%s,'repuesto','FLAPPER VIEJO',1)",
                [vieja],
            )
            cur.execute("INSERT INTO quotes (ingreso_id, version_num) VALUES (%s,2)", [ingreso_id])
            vigente = self._last_id(cur, "quotes")
            cur.executemany(
                """
                INSERT INTO quote_items (quote_id, tipo, descripcion, qty, repuesto_codigo)
                VALUES (%s,%s,%s,%s,%s)
                """,
                [
                    (vigente, "repuesto", "COMPRESOR 12V COMPLETO MOVI VAC", Decimal("1"), "1409040"),
                    (vigente, "repuesto", "FLAPPER BOMBA DE VACIO MOVI VAC", Decimal("2"), ""),
                    (vigente, "mano_obra", "Mano de obra", Decimal("1"), ""),
                ],
            )
        return ingreso_id

    def _rows(self, sql, params=None):
        with connection.cursor() as cur:
            cur.execute(sql, params or [])
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def _campanas(self):
        return self._rows(
            "SELECT user_id, title, body FROM notifications WHERE notification_key='reparacion_movivac' ORDER BY id"
        )

    def _mails(self):
        return self._rows(
            "SELECT recipient, subject, body FROM notification_email_outbox"
            " WHERE notification_key='reparacion_movivac' ORDER BY id"
        )

    # ------------------------------------------------------------------ tests

    def test_avisa_solo_a_quien_lo_tiene_prendido(self):
        self._prender(self.produccion)
        ingreso_id = self._seed()

        notify_movivac_reparado(ingreso_id, actor_user_id=self.tecnico.id)

        campanas = self._campanas()
        self.assertEqual([row["user_id"] for row in campanas], [self.produccion.id])
        self.assertIn("Movi-vac reparado", campanas[0]["title"])
        mails = self._mails()
        self.assertEqual([row["recipient"] for row in mails], ["produccion@example.com"])
        body = mails[0]["body"]
        self.assertIn("1 x [1409040] COMPRESOR 12V COMPLETO MOVI VAC", body)
        self.assertIn("2 x FLAPPER BOMBA DE VACIO MOVI VAC", body)
        self.assertNotIn("FLAPPER VIEJO", body)
        self.assertNotIn("Mano de obra", body)
        self.assertIn("Cambio de compresor", body)

    def test_apagado_por_defecto(self):
        ingreso_id = self._seed()

        result = notify_movivac_reparado(ingreso_id, actor_user_id=self.tecnico.id)

        self.assertEqual(result.get("skipped"), "sin_destinatarios")
        self.assertEqual(self._campanas(), [])
        self.assertEqual(self._mails(), [])

    def test_otro_equipo_no_avisa(self):
        self._prender(self.produccion)
        ingreso_id = self._seed(marca="Philips", modelo="DreamStation")

        result = notify_movivac_reparado(ingreso_id, actor_user_id=self.tecnico.id)

        self.assertEqual(result.get("skipped"), "no_movivac")
        self.assertEqual(self._campanas(), [])

    def test_presupuesto_rechazado_no_avisa(self):
        self._prender(self.produccion)
        ingreso_id = self._seed(resolucion="presupuesto_rechazado")

        result = notify_movivac_reparado(ingreso_id, actor_user_id=self.tecnico.id)

        self.assertEqual(result.get("skipped"), "no_reparado")
        self.assertEqual(self._mails(), [])

    def test_quien_lo_repara_no_se_avisa_a_si_mismo(self):
        self._prender(self.produccion)
        ingreso_id = self._seed()

        result = notify_movivac_reparado(ingreso_id, actor_user_id=self.produccion.id)

        self.assertEqual(result.get("skipped"), "sin_destinatarios")
        self.assertEqual(self._campanas(), [])
