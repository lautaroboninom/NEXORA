import datetime as dt
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from service.models import User
from service.views import repuestos_views


class RepuestosCompraMovimientoAPITest(TestCase):
    @classmethod
    def setUpClass(cls):
        vendor = connection.vendor
        auto_inc = "BIGSERIAL PRIMARY KEY" if vendor == "postgresql" else "INT AUTO_INCREMENT PRIMARY KEY" if vendor != "sqlite" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        bool_type = "BOOLEAN" if vendor != "sqlite" else "INTEGER"
        datetime_type = "TIMESTAMPTZ" if vendor == "postgresql" else "DATETIME"
        engine_suffix = "" if vendor in {"sqlite", "postgresql"} else " ENGINE=InnoDB"

        users_sql = f"""
            CREATE TABLE IF NOT EXISTS users (
                id {auto_inc},
                nombre TEXT,
                email VARCHAR(320) UNIQUE,
                hash_pw TEXT,
                rol TEXT,
                activo {bool_type} DEFAULT {'TRUE' if vendor == 'postgresql' else '1'},
                bejerman_seller_code TEXT NULL,
                bejerman_seller_code_confirmed_at {datetime_type} NULL
            ){engine_suffix}
        """

        catalogo_repuestos_sql = f"""
            CREATE TABLE IF NOT EXISTS catalogo_repuestos (
                id {auto_inc},
                codigo VARCHAR(64) UNIQUE,
                nombre TEXT,
                costo_neto NUMERIC(12,2) NOT NULL DEFAULT 0,
                costo_usd NUMERIC(12,2) NULL,
                costo_moneda VARCHAR(3) DEFAULT 'USD',
                multiplicador NUMERIC(10,4) NULL,
                stock_on_hand NUMERIC(12,2) NOT NULL DEFAULT 0,
                stock_min NUMERIC(12,2) NOT NULL DEFAULT 0,
                tipo_articulo TEXT NULL,
                categoria TEXT NULL,
                unidad_medida TEXT NULL,
                marca_fabricante TEXT NULL,
                nro_parte TEXT NULL,
                ubicacion_deposito TEXT NULL,
                estado TEXT NULL,
                notas TEXT NULL,
                fecha_ultima_compra DATE NULL,
                fecha_ultimo_conteo DATE NULL,
                fecha_vencimiento DATE NULL,
                activo {bool_type} DEFAULT {'TRUE' if vendor == 'postgresql' else '1'},
                updated_at {datetime_type} DEFAULT CURRENT_TIMESTAMP
            ){engine_suffix}
        """

        proveedores_sql = f"""
            CREATE TABLE IF NOT EXISTS proveedores_externos (
                id {auto_inc},
                nombre VARCHAR(255) UNIQUE,
                contacto TEXT NULL,
                telefono TEXT NULL,
                email TEXT NULL,
                direccion TEXT NULL,
                notas TEXT NULL
            ){engine_suffix}
        """

        repuestos_proveedores_sql = f"""
            CREATE TABLE IF NOT EXISTS repuestos_proveedores (
                id {auto_inc},
                repuesto_id INT NOT NULL,
                proveedor_id INT NOT NULL,
                sku_proveedor TEXT NULL,
                lead_time_dias INT NULL,
                prioridad INT NULL,
                ultima_compra DATE NULL,
                created_at {datetime_type} DEFAULT CURRENT_TIMESTAMP,
                updated_at {datetime_type} DEFAULT CURRENT_TIMESTAMP
            ){engine_suffix}
        """

        repuestos_movimientos_sql = f"""
            CREATE TABLE IF NOT EXISTS repuestos_movimientos (
                id {auto_inc},
                repuesto_id INT NOT NULL,
                tipo TEXT NOT NULL,
                qty NUMERIC(12,2) NOT NULL,
                stock_prev NUMERIC(12,2) NULL,
                stock_new NUMERIC(12,2) NULL,
                ref_tipo TEXT NULL,
                ref_id INT NULL,
                nota TEXT NULL,
                fecha_compra DATE NULL,
                created_at {datetime_type} DEFAULT CURRENT_TIMESTAMP,
                created_by INT NULL
            ){engine_suffix}
        """

        repuestos_stock_permisos_sql = f"""
            CREATE TABLE IF NOT EXISTS repuestos_stock_permisos (
                id {auto_inc},
                tecnico_id INT NOT NULL,
                enabled_by INT NULL,
                created_at {datetime_type} DEFAULT CURRENT_TIMESTAMP,
                expires_at {datetime_type} NOT NULL,
                revoked_at {datetime_type} NULL,
                revoked_by INT NULL,
                nota TEXT NULL
            ){engine_suffix}
        """

        repuestos_config_sql = f"""
            CREATE TABLE IF NOT EXISTS repuestos_config (
                id {auto_inc},
                dolar_ars NUMERIC(12,4) NOT NULL DEFAULT 0,
                multiplicador_general NUMERIC(10,4) NOT NULL DEFAULT 1
            ){engine_suffix}
        """

        with connection.cursor() as cur:
            cur.execute(users_sql)
            if vendor == "postgresql":
                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS bejerman_seller_code TEXT NULL")
                cur.execute(
                    "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                    "bejerman_seller_code_confirmed_at TIMESTAMPTZ NULL"
                )
            cur.execute(catalogo_repuestos_sql)
            cur.execute(proveedores_sql)
            cur.execute(repuestos_proveedores_sql)
            cur.execute(repuestos_movimientos_sql)
            cur.execute(repuestos_stock_permisos_sql)
            cur.execute(repuestos_config_sql)
        call_command("apply_user_permissions_schema", verbosity=0)
        super().setUpClass()

    @classmethod
    def _last_insert_id(cls, cur, table):
        if connection.vendor == "sqlite":
            cur.execute("SELECT last_insert_rowid()")
        elif connection.vendor == "postgresql":
            cur.execute("SELECT currval(pg_get_serial_sequence(%s, 'id'))", [table])
        else:
            cur.execute("SELECT LAST_INSERT_ID()")
        return cur.fetchone()[0]

    @classmethod
    def setUpTestData(cls):
        with connection.cursor() as cur:
            cur.execute("DELETE FROM repuestos_movimientos")
            cur.execute("DELETE FROM repuestos_proveedores")
            cur.execute("DELETE FROM repuestos_stock_permisos")
            cur.execute("DELETE FROM catalogo_repuestos")
            cur.execute("DELETE FROM proveedores_externos")
            cur.execute("DELETE FROM repuestos_config")
            # Los modelos operativos son unmanaged. El collector del ORM intenta
            # borrar relaciones de tablas que este fixture reducido no crea.
            cur.execute("DELETE FROM user_permission_overrides")
            cur.execute("DELETE FROM users")

        cls.jefe_user = User.objects.create(
            nombre="Jefe",
            email="jefe-repuestos@example.com",
            hash_pw="",
            rol="jefe",
            activo=True,
        )
        cls.tech_perm_user = User.objects.create(
            nombre="Tech Perm",
            email="tech-perm@example.com",
            hash_pw="",
            rol="tecnico",
            activo=True,
        )
        cls.tech_no_perm_user = User.objects.create(
            nombre="Tech Sin Perm",
            email="tech-no-perm@example.com",
            hash_pw="",
            rol="tecnico",
            activo=True,
        )

        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO catalogo_repuestos
                  (codigo, nombre, stock_on_hand, stock_min, activo, updated_at, fecha_ultima_compra)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,
                ["1517001", "Valvula test", 10, 2, True, timezone.now(), None],
            )
            cls.repuesto_id = cls._last_insert_id(cur, "catalogo_repuestos")
            cur.execute(
                """
                INSERT INTO proveedores_externos (nombre)
                VALUES (%s)
                """,
                ["Proveedor Base"],
            )
            cls.proveedor_id = cls._last_insert_id(cur, "proveedores_externos")
            cur.execute(
                """
                INSERT INTO repuestos_config (dolar_ars, multiplicador_general)
                VALUES (%s,%s)
                """,
                [1, 1],
            )
            cur.execute(
                """
                INSERT INTO repuestos_stock_permisos
                  (tecnico_id, enabled_by, created_at, expires_at, nota)
                VALUES (%s,%s,%s,%s,%s)
                """,
                [
                    cls.tech_perm_user.id,
                    cls.jefe_user.id,
                    timezone.now(),
                    timezone.now() + dt.timedelta(hours=24),
                    "permiso de test",
                ],
            )

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        with connection.cursor() as cur:
            cur.execute("DELETE FROM repuestos_movimientos")
            cur.execute("DELETE FROM repuestos_proveedores")
            cur.execute(
                """
                UPDATE catalogo_repuestos
                   SET stock_on_hand=%s,
                       fecha_ultima_compra=%s,
                       updated_at=%s
                 WHERE id=%s
                """,
                [10, None, timezone.now(), self.repuesto_id],
            )

    def _url_compra(self):
        return "/api/repuestos/movimientos/compra/"

    def _url_movimientos(self):
        return "/api/repuestos/movimientos/"

    def _post_compra(self, user, payload):
        self.client.force_authenticate(user=user)
        return self.client.post(self._url_compra(), payload, format="json")

    def _snapshot_compra(self):
        with connection.cursor() as cur:
            cur.execute("SELECT stock_on_hand,fecha_ultima_compra,updated_at FROM catalogo_repuestos WHERE id=%s", [self.repuesto_id])
            state = cur.fetchone()
            counts = []
            for table in ("repuestos_movimientos", "repuestos_proveedores", "proveedores_externos"):
                cur.execute(f"SELECT COUNT(*) FROM {table}")
                counts.append(cur.fetchone()[0])
            cur.execute("SELECT proveedor_id,ultima_compra FROM repuestos_proveedores WHERE repuesto_id=%s ORDER BY proveedor_id", [self.repuesto_id])
            return state, tuple(counts), cur.fetchall()

    def _assert_compra_legacy_rechazada(self, user, payload, expected_status=400):
        previous = self._snapshot_compra()
        response = self._post_compra(user, payload)
        self.assertEqual(response.status_code, expected_status)
        if expected_status == 400:
            self.assertIn("Registrar compra", str(response.data))
        self.assertEqual(self._snapshot_compra(), previous)
        return response

    def test_compra_local_con_proveedor_existente_se_rechaza_sin_mutar_stock(self):
        self._assert_compra_legacy_rechazada(self.jefe_user, {
            "repuesto_id": self.repuesto_id, "cantidad": 5,
            "fecha_compra": "2026-02-13", "proveedor_id": self.proveedor_id,
            "nota": "Factura A-0001",
        })

    def test_tecnico_sin_permiso_no_puede_registrar_compra(self):
        self._assert_compra_legacy_rechazada(self.tech_no_perm_user, {
            "repuesto_id": self.repuesto_id, "cantidad": 2, "fecha_compra": "2026-02-13",
        }, expected_status=403)

    def test_permiso_temporal_no_habilita_compras_locales_ni_crea_proveedor(self):
        self._assert_compra_legacy_rechazada(self.tech_perm_user, {
            "repuesto_id": self.repuesto_id, "cantidad": 3,
            "fecha_compra": "2026-02-10", "proveedor_nombre": "Proveedor Nuevo Test",
        })

    @skipUnless(connection.vendor == "postgresql", "La carrera afecta transacciones PostgreSQL")
    def test_carrera_al_crear_proveedor_recupera_el_existente_sin_abortar(self):
        original_q = repuestos_views.q
        first_lookup = True

        def simulate_race(sql, params=None, one=False):
            nonlocal first_lookup
            if first_lookup:
                first_lookup = False
                # La primera lectura no vio todavía la inserción concurrente.
                return None
            return original_q(sql, params, one=one)

        with transaction.atomic():
            with patch.object(repuestos_views, "q", side_effect=simulate_race):
                proveedor_id = repuestos_views._get_or_create_proveedor("Proveedor Base")

            self.assertEqual(int(proveedor_id), int(self.proveedor_id))
            with connection.cursor() as cur:
                cur.execute("SELECT 1")
                self.assertEqual(cur.fetchone()[0], 1)

    def test_compra_local_sin_proveedor_tambien_se_rechaza_sin_mutaciones(self):
        self._assert_compra_legacy_rechazada(self.jefe_user, {
            "repuesto_id": self.repuesto_id, "cantidad": 1, "fecha_compra": "2026-02-11",
        })

    def test_rechazo_conserva_fecha_ultima_compra_y_relacion_historica(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE catalogo_repuestos SET fecha_ultima_compra=%s WHERE id=%s", ["2026-02-12", self.repuesto_id])
            cur.execute("INSERT INTO repuestos_proveedores (repuesto_id,proveedor_id,ultima_compra) VALUES (%s,%s,%s)",
                        [self.repuesto_id,self.proveedor_id,"2026-02-11"])
        self._assert_compra_legacy_rechazada(self.jefe_user, {
            "repuesto_id": self.repuesto_id, "cantidad": 2,
            "fecha_compra": "2026-02-10", "proveedor_id": self.proveedor_id,
        })

    def test_get_movimientos_conserva_proveedor_y_fecha_de_compra_historica(self):
        # Un movimiento previo a la conciliación sigue siendo consultable; el
        # fixture no utiliza el endpoint retirado ni cambia el saldo legal.
        with connection.cursor() as cur:
            cur.execute("""
                INSERT INTO repuestos_movimientos
                  (repuesto_id,tipo,qty,stock_prev,stock_new,ref_tipo,ref_id,nota,fecha_compra,created_by)
                VALUES (%s,'ingreso_compra',4,6,10,'proveedor_externo',%s,'ingreso histórico',%s,%s)
            """, [self.repuesto_id,self.proveedor_id,"2026-02-09",self.jefe_user.id])
        self.client.force_authenticate(user=self.jefe_user)
        response = self.client.get(f"{self._url_movimientos()}?repuesto_id={self.repuesto_id}&limit=10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        first = response.data[0]
        self.assertEqual(first.get("tipo"), "ingreso_compra")
        self.assertEqual(response.json()[0].get("fecha_compra"), "2026-02-09")
        self.assertEqual(first.get("proveedor_nombre"), "Proveedor Base")
        self.assertEqual(first.get("created_by"), self.jefe_user.id)
