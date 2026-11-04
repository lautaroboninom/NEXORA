from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from service.models import User

MOTIVO = "El equipo es propio: la reparación no se le cobra al cliente."


@skipUnless(connection.vendor == "postgresql", "Requiere PostgreSQL")
@override_settings(
    SECURE_SSL_REDIRECT=False,
    # Backend no-inline: el encolado deja la fila en la cola y no dispara el
    # render del PDF, así se puede inspeccionar el adjunto declarado.
    EMAIL_BACKEND="service.email_backend.EmailBackend",
    EMAIL_DELIVERY_ASYNC=True,
)
class QuoteApprovedAnnulledNotificationTest(TestCase):
    """Anular un presupuesto aprobado que Cobranzas ya podía facturar le avisa del error."""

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
                """
                CREATE TABLE IF NOT EXISTS customers (
                    id BIGSERIAL PRIMARY KEY,
                    cod_empresa TEXT NULL,
                    razon_social TEXT NOT NULL
                )
                """
            )
            cur.execute("CREATE TABLE IF NOT EXISTS marcas (id BIGSERIAL PRIMARY KEY, nombre TEXT)")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS models (
                    id BIGSERIAL PRIMARY KEY,
                    marca_id INTEGER NULL,
                    nombre TEXT,
                    tipo_equipo TEXT
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    id BIGSERIAL PRIMARY KEY,
                    customer_id INTEGER NULL,
                    marca_id INTEGER NULL,
                    model_id INTEGER NULL,
                    numero_serie TEXT NULL,
                    numero_interno TEXT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS ingresos (
                    id BIGSERIAL PRIMARY KEY,
                    device_id INTEGER NULL,
                    estado TEXT,
                    motivo TEXT NULL,
                    presupuesto_estado TEXT,
                    permite_reparacion BOOLEAN DEFAULT TRUE,
                    asignado_a INTEGER NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS quotes (
                    id BIGSERIAL PRIMARY KEY,
                    ingreso_id INTEGER NOT NULL,
                    version_num INTEGER NOT NULL DEFAULT 1,
                    estado TEXT NOT NULL DEFAULT 'pendiente'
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
            # A propósito no se crean catalogo_repuestos ni repuestos_movimientos: los
            # presupuestos de este módulo no llevan repuestos.

            # Las tablas base pueden venir de otro módulo de tests: los CREATE de arriba
            # son no-op y las columnas que faltan se agregan acá.
            for statement in (
                "ALTER TABLE customers ADD COLUMN IF NOT EXISTS cod_empresa TEXT NULL",
                "ALTER TABLE models ADD COLUMN IF NOT EXISTS tipo_equipo TEXT",
                "ALTER TABLE models ADD COLUMN IF NOT EXISTS variante TEXT",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS variante TEXT",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS n_de_control TEXT NULL",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_estado TEXT NOT NULL DEFAULT 'activo'",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_fecha TIMESTAMPTZ NULL",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_factura_numero TEXT NULL",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_remito_numero TEXT NULL",
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS mg_venta_customer_id INTEGER NULL",
                "ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS equipo_variante TEXT",
                "ALTER TABLE ingresos ADD COLUMN IF NOT EXISTS factura_numero TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS origen_quote_id INTEGER NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS moneda TEXT NOT NULL DEFAULT 'ARS'",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS subtotal NUMERIC(12,2) NOT NULL DEFAULT 0",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS iva_21 NUMERIC(12,2) NOT NULL DEFAULT 0",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS total NUMERIC(12,2) NOT NULL DEFAULT 0",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS autorizado_por TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS forma_pago TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS plazo_entrega_txt TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS garantia_txt TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS mant_oferta_txt TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_emitido TIMESTAMPTZ NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_aprobado TIMESTAMPTZ NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_rechazado TIMESTAMPTZ NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS rechazo_comentario TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS pdf_url TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS anulacion_motivo TEXT NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS fecha_anulado TIMESTAMPTZ NULL",
                "ALTER TABLE quotes ADD COLUMN IF NOT EXISTS anulado_por INTEGER NULL",
                "ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS repuesto_id INTEGER NULL",
                "ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS repuesto_codigo TEXT NULL",
                "ALTER TABLE quote_items ADD COLUMN IF NOT EXISTS costo_u_neto NUMERIC(12,2) NULL",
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

        # Sólo los usuarios propios: la base de tests puede traer usuarios demo
        # referenciados por otras tablas, y ninguno tiene rol cobranzas.
        User.objects.filter(email__in=["cobranzas-anulacion@example.com", "jefe-anulacion@example.com"]).delete()
        self.cobranzas_user = User.objects.create(
            nombre="Cobranzas",
            email="cobranzas-anulacion@example.com",
            hash_pw="",
            rol="cobranzas",
            activo=True,
        )
        self.jefe_user = User.objects.create(
            nombre="Jefe Taller",
            email="jefe-anulacion@example.com",
            hash_pw="",
            rol="jefe",
            activo=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.jefe_user)

    # ------------------------------------------------------------------ utils

    def _seed(self, *, estado="entregado", numero_interno="", factura_numero=None):
        now = timezone.now()
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO customers (cod_empresa, razon_social) VALUES (%s,%s)",
                ["DIA", "DIAGNOSTIC MEDIC S.A."],
            )
            customer_id = self._last_id(cur, "customers")
            cur.execute("INSERT INTO marcas (nombre) VALUES (%s)", ["Philips Respironics"])
            marca_id = self._last_id(cur, "marcas")
            cur.execute(
                "INSERT INTO models (marca_id, nombre, tipo_equipo) VALUES (%s,%s,%s)",
                [marca_id, "Resmart Serie M", "BPAP"],
            )
            model_id = self._last_id(cur, "models")
            cur.execute(
                """
                INSERT INTO devices (customer_id, marca_id, model_id, numero_serie, numero_interno)
                VALUES (%s,%s,%s,%s,%s)
                """,
                [customer_id, marca_id, model_id, "NS-ANUL-001", numero_interno],
            )
            device_id = self._last_id(cur, "devices")
            cur.execute(
                """
                INSERT INTO ingresos (device_id, estado, motivo, presupuesto_estado, factura_numero)
                VALUES (%s,%s,'reparación','aprobado',%s)
                """,
                [device_id, estado, factura_numero],
            )
            ingreso_id = self._last_id(cur, "ingresos")
            cur.execute(
                """
                INSERT INTO quotes
                  (ingreso_id, version_num, estado, moneda, subtotal, fecha_emitido, fecha_aprobado)
                VALUES (%s,1,'aprobado','ARS',%s,%s,%s)
                """,
                [ingreso_id, Decimal("100.00"), now, now],
            )
            quote_id = self._last_id(cur, "quotes")
            cur.execute(
                """
                INSERT INTO quote_items (quote_id, tipo, descripcion, qty, precio_u)
                VALUES (%s,'mano_obra','Control de funcionamiento',%s,%s)
                """,
                [quote_id, Decimal("2"), Decimal("50.00")],
            )
        return ingreso_id, quote_id

    def _anular(self, ingreso_id, motivo=MOTIVO):
        return self.client.post(f"/api/quotes/{ingreso_id}/anular/", {"motivo": motivo}, format="json")

    def _outbox(self):
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT recipient, subject, body, attachment_kind, attachment_reference
                  FROM notification_email_outbox
                 WHERE notification_key='presupuesto_aprobado_anulado'
                 ORDER BY id
                """
            )
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def _bell(self):
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, title, body, href, severity
                  FROM notifications
                 WHERE notification_key='presupuesto_aprobado_anulado'
                 ORDER BY id
                """
            )
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    # ------------------------------------------------------------------ tests

    def test_os_entregada_avisa_que_no_se_facture_con_el_motivo(self):
        ingreso_id, quote_id = self._seed(estado="entregado")

        resp = self._anular(ingreso_id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data["aviso_cobranzas"]["notified"])
        self.assertEqual(resp.data["aviso_cobranzas"]["reason"], "os_cerrada")

        rows = self._outbox()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["recipient"], "cobranzas-anulacion@example.com")
        self.assertIn(f"OS {str(ingreso_id).zfill(6)}", row["subject"])
        self.assertIn("No facturar", row["subject"])
        self.assertIn(MOTIVO, row["body"])
        self.assertIn("No facturar este presupuesto", row["body"])
        self.assertIn("DIAGNOSTIC MEDIC S.A.", row["body"])
        # Los importes son los de la versión anulada, recalculados desde sus ítems.
        self.assertIn("$ 121,00", row["body"])
        self.assertIn("Anulado por: Jefe Taller", row["body"])
        # El adjunto es el PDF de la versión anulada, no el de la copia nueva.
        self.assertEqual(row["attachment_kind"], "quote_pdf")
        self.assertEqual(row["attachment_reference"], f"{ingreso_id}:{quote_id}")

        bell = self._bell()
        self.assertEqual([item["user_id"] for item in bell], [self.cobranzas_user.id])
        self.assertEqual(bell[0]["href"], f"/ingresos/{ingreso_id}")
        self.assertEqual(bell[0]["severity"], "critical")
        self.assertIn(MOTIVO, bell[0]["body"])

    def test_factura_registrada_pide_nota_de_credito(self):
        ingreso_id, _ = self._seed(estado="entregado", factura_numero="A 0003-00012345")

        resp = self._anular(ingreso_id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["aviso_cobranzas"]["reason"], "factura_registrada")

        row = self._outbox()[0]
        self.assertIn("Emitir nota de crédito", row["subject"])
        self.assertIn("A 0003-00012345", row["body"])
        self.assertIn("emitir una nota de crédito", row["body"])

    def test_os_liberada_avisa(self):
        ingreso_id, _ = self._seed(estado="liberado")

        self.assertEqual(self._anular(ingreso_id).status_code, 200)
        self.assertEqual(len(self._outbox()), 1)

    def test_os_de_cliente_en_taller_no_avisa(self):
        # Cobranzas todavía no recibió nada para facturar: no hay error que avisar.
        ingreso_id, _ = self._seed(estado="reparar")

        resp = self._anular(ingreso_id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(resp.data["aviso_cobranzas"]["notified"])
        self.assertEqual(resp.data["aviso_cobranzas"]["skipped"], "sin_facturacion")
        self.assertEqual(self._outbox(), [])
        self.assertEqual(self._bell(), [])

    def test_mg_propio_en_taller_avisa(self):
        # Del MG propio Cobranzas recibe el PDF apenas se aprueba, aunque siga en el taller.
        ingreso_id, _ = self._seed(estado="reparar", numero_interno="MG 0062")

        resp = self._anular(ingreso_id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["aviso_cobranzas"]["reason"], "mg_propio")
        rows = self._outbox()
        self.assertEqual(len(rows), 1)
        self.assertIn("(MG 0062)", rows[0]["subject"])

    def test_sin_destinatarios_lo_informa(self):
        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO notification_user_preferences
                  (user_id, notification_key, bell_enabled, email_enabled)
                VALUES (%s,'presupuesto_aprobado_anulado',FALSE,FALSE)
                """,
                [self.cobranzas_user.id],
            )
        ingreso_id, _ = self._seed(estado="entregado")

        resp = self._anular(ingreso_id)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(resp.data["aviso_cobranzas"]["notified"])
        self.assertEqual(resp.data["aviso_cobranzas"]["skipped"], "sin_destinatarios")
        self.assertEqual(self._outbox(), [])

    def test_jefe_no_recibe_por_defecto(self):
        ingreso_id, _ = self._seed(estado="entregado")

        self.assertEqual(self._anular(ingreso_id).status_code, 200)
        self.assertEqual({row["recipient"] for row in self._outbox()}, {"cobranzas-anulacion@example.com"})

    @patch("service.quote_annulment_notifications.queue_notification_email", side_effect=RuntimeError("cola caída"))
    def test_si_el_aviso_falla_la_anulacion_igual_queda(self, _mock_queue):
        ingreso_id, quote_id = self._seed(estado="entregado")

        resp = self._anular(ingreso_id)

        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["aviso_cobranzas"]["skipped"], "error")
        with connection.cursor() as cur:
            cur.execute("SELECT estado, anulacion_motivo FROM quotes WHERE id=%s", [quote_id])
            self.assertEqual(cur.fetchone(), ("anulado", MOTIVO))
            # La campana se escribió en el mismo savepoint que el correo: se deshace junta.
            cur.execute("SELECT COUNT(*) FROM notifications WHERE notification_key='presupuesto_aprobado_anulado'")
            self.assertEqual(cur.fetchone()[0], 0)
