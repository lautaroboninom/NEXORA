from pathlib import Path
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase

from service.bejerman_purchase_entries import BejermanPurchaseError, create_purchase_entry, _request_repuestos_refresh
from service.repuestos_compras import (
    build_purchase_history_query, lookup_repuestos_stock_document,
    sync_repuestos_purchase_history,
)
from service.views.bejerman_purchase_views import (
    BejermanPurchaseEntryDetailView, BejermanPurchaseEntriesView,
    BejermanPurchaseScopedPermission,
)


def purchase_row(**overrides):
    return {
        "remote_company": "SEP", "remote_branch": "", "remote_document_id": 19,
        "remote_line_id": 22, "document_type": "RT", "document_letter": "R",
        "point_of_sale": "00001", "document_number": "00001234", "supplier_code": "1",
        "supplier_name": "Proveedor de prueba", "issue_date": "2022-01-01",
        "remote_modified_at": "2026-10-21 09:00:00.000", "article_code": "THIST001",
        "article_description": "Repuesto de prueba", "deposit_code": "SAR", "partida": "",
        "quantity": "2", "unit_value": "10", "total_value": "20", "stock_sign": "1",
        "updates_stock": True, **overrides,
    }


class RepuestosPurchaseReaderTests(SimpleTestCase):
    def test_confirmed_purchase_requests_refresh_without_assuming_stock(self):
        with patch("service.bejerman_purchase_entries.transaction.atomic", side_effect=lambda: nullcontext()), \
             patch("service.bejerman_purchase_entries._execute") as execute:
            _request_repuestos_refresh("SEPID")
            _request_repuestos_refresh("MGBIO")
        execute.assert_called_once()
        sql = execute.call_args.args[0]
        self.assertIn("UPDATE repuestos_sync_estado", sql)
        self.assertIn("requested=TRUE", sql)
        self.assertNotIn("stock_on_hand", sql)

    def test_history_query_uses_remote_identity_without_emission_date_limit(self):
        sql = build_purchase_history_query(["1501001", "AB'C"])
        self.assertTrue(sql.startswith("SELECT"))
        self.assertIn("{database}.dbo.SegCabC", sql)
        self.assertIn("scc_FecMod", sql)
        self.assertIn("sdc_ID AS remote_line_id", sql)
        self.assertIn("N'AB''C'", sql)
        self.assertNotIn("scc_FEmision>", sql)

    def test_stock_document_lookup_keeps_every_row_for_exact_verification(self):
        rows = [{"remote_document_id": 1, "quantity": -2}]
        calls = []
        def reader(sql, **kwargs):
            calls.append((sql, kwargs))
            return rows
        self.assertEqual(lookup_repuestos_stock_document("NEXORA-REP-1", reader=reader), rows)
        self.assertIn("{database}.dbo.CabMovSImport", calls[0][0])
        self.assertIn("mst_CantStockUM1", calls[0][0])
        self.assertIn("N'NEXORA-REP-1'", calls[0][0])
        self.assertEqual(calls[0][1], {"company_key": "SEPID"})

    def test_scoped_permission_cannot_modify_general_merchandise(self):
        view = BejermanPurchaseEntryDetailView()
        view.kwargs = {"entry_id": "bpe-other"}
        request = SimpleNamespace(method="PATCH", data={}, query_params={}, user=SimpleNamespace(rol="jefe_veedor"))
        guard = BejermanPurchaseScopedPermission()
        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=False), \
             patch("service.views.bejerman_purchase_views.user_has_permission", return_value=True), \
             patch("service.views.bejerman_purchase_views.is_repuestos_purchase_entry", return_value=False):
            self.assertFalse(guard.has_permission(request, view))
        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=False), \
             patch("service.views.bejerman_purchase_views.user_has_permission", return_value=True), \
             patch("service.views.bejerman_purchase_views.is_repuestos_purchase_entry", return_value=True):
            self.assertTrue(guard.has_permission(request, view))

    def test_scoped_create_requires_origin_and_sepid(self):
        view = BejermanPurchaseEntriesView()
        guard = BejermanPurchaseScopedPermission()
        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=False), \
             patch("service.views.bejerman_purchase_views.user_has_permission", return_value=True):
            for data, expected in (({}, False), ({"origin": "repuestos", "companyKey": "MGBIO"}, False),
                                   ({"origin": "repuestos", "companyKey": "SEPID"}, True)):
                request = SimpleNamespace(method="POST", data=data, query_params={}, user=SimpleNamespace(rol="jefe_veedor"))
                self.assertEqual(guard.has_permission(request, view), expected)

    def test_technician_manage_permission_does_not_grant_fiscal_purchase_emission(self):
        request = SimpleNamespace(method="POST", data={"origin": "repuestos", "companyKey": "SEPID"},
                                  query_params={}, user=SimpleNamespace(id=9, rol="tecnico"))
        view = BejermanPurchaseEntriesView()
        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=False), \
             patch("service.views.bejerman_purchase_views.user_has_permission", return_value=True), \
             patch("service.views.repuestos_views.user_has_permission", return_value=False), \
             patch("service.views.repuestos_views._get_active_stock_perm", return_value=None):
            self.assertFalse(BejermanPurchaseScopedPermission().has_permission(request, view))
        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=True):
            self.assertTrue(BejermanPurchaseScopedPermission().has_permission(request, view))

    def test_technician_enabled_for_24h_registers_repuestos_purchases_like_jefe(self):
        view = BejermanPurchaseEntriesView()
        request = SimpleNamespace(method="POST", data={"origin": "repuestos", "companyKey": "SEPID"},
                                  query_params={}, user=SimpleNamespace(id=9, rol="tecnico"))
        with patch("service.views.bejerman_purchase_views.MappedPermissionGuard.has_permission", return_value=False), \
             patch("service.views.bejerman_purchase_views.user_has_permission", return_value=True), \
             patch("service.views.repuestos_views.user_has_permission", return_value=False), \
             patch("service.views.repuestos_views._get_active_stock_perm", return_value={"id": 1}):
            self.assertTrue(BejermanPurchaseScopedPermission().has_permission(request, view))
            # El permiso de 24 h es de Repuestos: no abre el ingreso de mercadería general.
            general = SimpleNamespace(method="POST", data={"companyKey": "SEPID"},
                                      query_params={}, user=SimpleNamespace(id=9, rol="tecnico"))
            self.assertFalse(BejermanPurchaseScopedPermission().has_permission(general, view))


@skipUnless(connection.vendor == "postgresql", "Requiere PostgreSQL de desarrollo")
class RepuestosPurchaseHistoryTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with connection.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    nombre TEXT,email VARCHAR(320) UNIQUE,hash_pw TEXT,rol TEXT,activo BOOLEAN DEFAULT TRUE
                );
                CREATE TABLE IF NOT EXISTS catalogo_repuestos (
                    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,codigo TEXT UNIQUE NOT NULL,
                    nombre TEXT NOT NULL,bejerman_codigo TEXT,stock_on_hand NUMERIC(12,2) DEFAULT 0,
                    costo_neto NUMERIC(12,2) DEFAULT 0,costo_usd NUMERIC(12,2),precio_venta NUMERIC(12,2)
                )
            """)
        call_command("apply_bejerman_purchase_entries_schema", verbosity=0)
        schema = Path(__file__).resolve().parents[1] / "sql" / "repuestos_compras.sql"
        with connection.cursor() as cur:
            cur.execute(schema.read_text(encoding="utf-8"))

    def setUp(self):
        with connection.cursor() as cur:
            cur.execute("DELETE FROM repuestos_compras_historial")
            cur.execute("DELETE FROM bejerman_purchase_entry_events")
            cur.execute("DELETE FROM bejerman_purchase_entries")
            cur.execute("DELETE FROM catalogo_repuestos WHERE codigo='THIST001'")
            cur.execute("""
                INSERT INTO catalogo_repuestos(codigo,bejerman_codigo,nombre,stock_on_hand,costo_neto,costo_usd,precio_venta)
                VALUES ('THIST001','THIST001','Repuesto de prueba',99,31,7,80) RETURNING id
            """)
            self.repuesto_id = cur.fetchone()[0]

    def _read(self, *rows):
        return lambda sql, **kwargs: list(rows)

    def _history(self):
        with connection.cursor() as cur:
            cur.execute("SELECT quantity,active,nexora_entry_id FROM repuestos_compras_historial ORDER BY remote_line_id")
            return cur.fetchall()

    def test_duplicate_import_updates_history_and_links_original_without_stock_or_cost_changes(self):
        entry = create_purchase_entry({"supplierCode": "1", "comprobantePtoVenta": "1", "comprobanteNumero": "1234"}, None)
        for _ in range(2):
            result = sync_repuestos_purchase_history(reader=self._read(purchase_row()))
            self.assertEqual(result["documents"], 1)
        self.assertEqual(len(self._history()), 1)
        self.assertEqual(self._history()[0][2], entry["id"])
        with connection.cursor() as cur:
            cur.execute("SELECT stock_on_hand,costo_neto,costo_usd,precio_venta FROM catalogo_repuestos WHERE id=%s", [self.repuesto_id])
            self.assertEqual(tuple(map(float, cur.fetchone())), (99,31,7,80))

    def test_scoped_purchase_and_history_use_official_code_when_local_code_differs(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE catalogo_repuestos SET bejerman_codigo='1501001' WHERE id=%s", [self.repuesto_id])
        entry = create_purchase_entry({"origin": "repuestos", "lines": [
            {"articleCode": "1501001", "quantity": 1, "unitValue": 10},
        ]}, None)
        self.assertEqual(entry["lines"][0]["articleCode"], "1501001")
        with self.assertRaises(BejermanPurchaseError) as invalid:
            create_purchase_entry({"origin": "repuestos", "lines": [
                {"articleCode": "THIST001", "quantity": 1, "unitValue": 10},
            ]}, None)
        self.assertEqual(invalid.exception.code, "PURCHASE_REPUESTO_NOT_FOUND")
        sync_repuestos_purchase_history(reader=self._read(purchase_row(article_code="1501001")))
        with connection.cursor() as cur:
            cur.execute("SELECT repuesto_id,article_code FROM repuestos_compras_historial")
            self.assertEqual(cur.fetchone(), (self.repuesto_id,"1501001"))

    def test_retrodated_modified_row_replaces_same_identity(self):
        sync_repuestos_purchase_history(reader=self._read(purchase_row()))
        sync_repuestos_purchase_history(reader=self._read(purchase_row(quantity="3", total_value="30")))
        self.assertEqual(len(self._history()), 1)
        self.assertEqual(float(self._history()[0][0]), 3)

    def test_complete_snapshot_deactivates_deleted_row_and_can_restore_it(self):
        sync_repuestos_purchase_history(reader=self._read(purchase_row()))
        result = sync_repuestos_purchase_history(reader=self._read())
        self.assertEqual(result["deactivated"], 1)
        self.assertFalse(self._history()[0][1])
        sync_repuestos_purchase_history(reader=self._read(purchase_row()))
        self.assertTrue(self._history()[0][1])

    def test_read_failure_or_invalid_identity_preserves_last_good_history(self):
        sync_repuestos_purchase_history(reader=self._read(purchase_row()))
        def unavailable(sql, **kwargs):
            raise RuntimeError("Lectura incompleta")
        with self.assertRaises(RuntimeError):
            sync_repuestos_purchase_history(reader=unavailable)
        with self.assertRaises(ValueError):
            sync_repuestos_purchase_history(reader=self._read(purchase_row(remote_line_id="")))
        with self.assertRaises(ValueError):
            sync_repuestos_purchase_history(reader=self._read(purchase_row(), purchase_row()))
        self.assertTrue(self._history()[0][1])
