import json
from decimal import Decimal
from unittest import skipUnless

from django.db import connection
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from service.repuestos_historial import list_repuestos_inventory_movements


@skipUnless(connection.vendor == "postgresql", "Requiere PostgreSQL de desarrollo")
class RepuestosInventoryHistoryTests(TestCase):
    """Tablas temporales aisladas: el historial no necesita emitir comprobantes."""
    def setUp(self):
        self.tables = {
            "users": "id INTEGER,nombre TEXT",
            "catalogo_repuestos": "id INTEGER,codigo TEXT,nombre TEXT",
            "proveedores_externos": "id INTEGER,nombre TEXT",
            "quotes": "id INTEGER,ingreso_id INTEGER",
            "repuestos_movimientos": "id INTEGER,repuesto_id INTEGER,tipo TEXT,qty NUMERIC,stock_prev NUMERIC,stock_new NUMERIC,ref_tipo TEXT,ref_id INTEGER,nota TEXT,fecha_compra DATE,created_at TIMESTAMPTZ,created_by INTEGER,deposito TEXT",
            "bejerman_purchase_entries": "id TEXT,created_by_user_id INTEGER",
            "repuestos_compras_historial": "remote_company TEXT,remote_branch TEXT,remote_document_id INTEGER,remote_line_id INTEGER,repuesto_id INTEGER,document_type TEXT,document_letter TEXT,point_of_sale TEXT,document_number TEXT,quantity NUMERIC,stock_sign INTEGER,deposit_code TEXT,partida TEXT,issue_date DATE,imported_at TIMESTAMPTZ,nexora_entry_id TEXT,supplier_name TEXT,active BOOLEAN,updates_stock BOOLEAN",
            "repuestos_presupuesto_operaciones": "id INTEGER,quote_id INTEGER,ingreso_id INTEGER,tipo TEXT,estado TEXT,request_payload JSONB,response_payload JSONB,last_error TEXT,created_at TIMESTAMPTZ,created_by INTEGER",
            "repuestos_conteos": "id BIGINT,repuesto_id INTEGER,deposito TEXT,partida TEXT,cantidad NUMERIC,stock_bejerman NUMERIC,esperado NUMERIC,diferencia NUMERIC,resultado TEXT,nota TEXT,created_at TIMESTAMPTZ,created_by INTEGER",
        }
        with connection.cursor() as cur:
            for name, definition in self.tables.items():
                cur.execute(f"CREATE TEMPORARY TABLE {name} ({definition})")
            cur.execute("INSERT INTO users VALUES (7,'Jefatura')")
            cur.execute("INSERT INTO catalogo_repuestos VALUES (1,'1501001','Turbina'),(2,'1502001','Placa'),(3,'NX-USADO','Placa usada')")
            cur.execute("INSERT INTO proveedores_externos VALUES (8,'Proveedor anterior')")
            cur.execute("INSERT INTO quotes VALUES (1,300)")
            cur.execute("""
                INSERT INTO repuestos_movimientos VALUES
                (1,1,'egreso_aprobado',-1,5,4,'quote',1,'Usado antes de la sincronización',NULL,'2026-01-01 12:00:00+00',7,NULL),
                (2,1,'ajuste',1,4,5,NULL,NULL,'Ajuste anterior',NULL,'2026-01-02 12:00:00+00',7,NULL),
                (3,3,'ajuste_conteo',2,0,2,'conteo',20,NULL,NULL,'2026-01-09 12:00:00+00',7,'TALLER');
                INSERT INTO bejerman_purchase_entries VALUES ('bpe-original',7);
                INSERT INTO repuestos_compras_historial VALUES
                ('SEP','',3,31,1,'RT','R','00001','00000123',4,1,'SAR','','2026-01-03','2026-01-03 12:00:00+00','bpe-original','Proveedor Bejerman',TRUE,TRUE),
                ('SEP','',4,41,1,'FC','A','00001','00000124',4,1,'SAR','','2026-01-04','2026-01-04 12:00:00+00',NULL,'Proveedor Bejerman',TRUE,FALSE),
                ('SEP','',5,51,1,'RT','R','00001','00000125',9,1,'VAL','','2026-01-04','2026-01-04 12:00:00+00',NULL,'Proveedor Bejerman',FALSE,TRUE);
                INSERT INTO repuestos_conteos VALUES
                (13,1,'VAL','',9,5,NULL,4,'observacion','Recuento en estante','2026-01-07 12:00:00+00',7),
                (14,1,'VAL','',20,0,0,20,'ajuste',NULL,'2026-01-10 12:00:00+00',7),
                (15,1,'SAR','',3,3,3,0,'sin_diferencia',NULL,'2026-01-11 12:00:00+00',7)
            """)
            operations = (
                (10, "consumo", "succeeded", "2026-01-05", {"items": [{"repuesto_id": 1, "cantidad": 2, "deposito": "SAR", "partida": "LOTE-1"},
                                                                     {"repuesto_id": 1, "cantidad": 99, "deposito": "VAL"}]},
                 {"SAR": {"status": "confirmed", "evidence": [{"document_type": "SAL", "document_number": "90000001"}]},
                  "VAL": {"status": "blocked"}}, None),
                (11, "reversion", "succeeded", "2026-01-06", {"items": [{"repuesto_id": 1, "cantidad": 2, "deposito": "SAR", "partida": "LOTE-1"}]},
                 {"SAR": {"status": "confirmed"}}, None),
                (12, "ajuste_entrada", "blocked", "2026-01-10", {"items": [{"repuesto_id": 1, "cantidad": "20", "deposito": "VAL",
                                                                           "contado": "20", "esperado": "0", "conteo_id": 14}], "causa": "DS"},
                 {}, "La emisión de ajustes por conteo está deshabilitada en este entorno."),
                (16, "consumo", "cancelled", "2026-01-12", {"items": [{"repuesto_id": 1, "cantidad": 1, "deposito": "VAL"}]}, {}, None),
            )
            for op_id, kind, state, date, request, documents, error in operations:
                quote = None if kind.startswith("ajuste") else 100
                ingreso = None if kind.startswith("ajuste") else 200
                cur.execute("INSERT INTO repuestos_presupuesto_operaciones VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,7)",
                            [op_id, quote, ingreso, kind, state, json.dumps(request), json.dumps({"documents": documents}), error, date])

    def tearDown(self):
        with connection.cursor() as cur:
            for name in reversed(self.tables):
                cur.execute(f"DROP TABLE {name}")

    def test_consolida_confirmados_pendientes_taller_y_conteos(self):
        rows = list_repuestos_inventory_movements({"repuesto_id": "1"})
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(set(by_id), {"local:1", "local:2", "bejerman-compra:SEP::3:31", "operacion:10:1",
                                      "operacion:11:1", "operacion:12:1", "conteo:13", "conteo:15"})
        self.assertEqual(by_id["local:1"]["referencia"], "OS 300")
        self.assertEqual(by_id["local:2"]["estado"], "historico_local")
        purchase = by_id["bejerman-compra:SEP::3:31"]
        self.assertEqual((purchase["tipo"], purchase["cantidad"], purchase["estado"]), ("compra", 4, "confirmado"))
        self.assertEqual(purchase["referencia"], "Proveedor Bejerman")
        consumo = by_id["operacion:10:1"]
        self.assertEqual((consumo["cantidad"], consumo["deposito"], consumo["partida"]), (-2, "SAR", "LOTE-1"))
        self.assertEqual(consumo["comprobante"], "SAL 90000001")
        self.assertEqual(consumo["referencia"], "OS 200")
        self.assertEqual(by_id["operacion:11:1"]["cantidad"], 2)
        ajuste = by_id["operacion:12:1"]
        self.assertEqual((ajuste["tipo"], ajuste["cantidad"], ajuste["estado"]), ("ajuste_conteo", 20, "bloqueado"))
        self.assertIn("deshabilitada", ajuste["error"])
        self.assertIn("Contado 20", ajuste["nota"])
        self.assertIn("Causa DS", ajuste["nota"])
        self.assertEqual(by_id["conteo:13"]["estado"], "observacion")
        self.assertIn("Diferencia 4", by_id["conteo:13"]["nota"])
        self.assertEqual((by_id["conteo:15"]["estado"], by_id["conteo:15"]["cantidad"]), ("sin_movimiento", 0))

    def test_taller_filtros_orden_y_limite(self):
        taller = list_repuestos_inventory_movements({"deposito": "TALLER"})
        self.assertEqual([row["id"] for row in taller], ["local:3"])
        self.assertEqual((taller[0]["estado"], taller[0]["stock_new"]), ("local", Decimal("2")))
        rows = list_repuestos_inventory_movements({"limit": 2})
        self.assertEqual([row["id"] for row in rows], ["conteo:15", "operacion:12:1"])
        ajustes = list_repuestos_inventory_movements({"tipo": "ajuste_conteo"})
        self.assertEqual({row["id"] for row in ajustes}, {"operacion:12:1", "local:3"})
        self.assertEqual(list_repuestos_inventory_movements({"repuesto_id": 2}), [])
        for params in ({"repuesto_id": "incorrecto"}, {"deposito": "STC"}, {"tipo": "otro"}):
            with self.subTest(params=params), self.assertRaises(ValidationError):
                list_repuestos_inventory_movements(params)
