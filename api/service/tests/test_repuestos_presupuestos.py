import json
from decimal import Decimal

from django.db import connection
from django.test import TestCase

from service.repuestos_presupuestos import (
    enqueue_quote_consumption,
    get_reservations,
    parse_stock_assignment,
    reverse_quote_consumption,
)


class RepuestosPresupuestosTests(TestCase):
    """Tablas temporales: no modifica el catálogo ni las OS de otros casos."""

    def setUp(self):
        identity = "BIGSERIAL PRIMARY KEY" if connection.vendor == "postgresql" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        json_type = "JSONB" if connection.vendor == "postgresql" else "TEXT"
        definitions = {
            "ingresos": "id INTEGER PRIMARY KEY, estado TEXT",
            "quotes": "id INTEGER PRIMARY KEY, ingreso_id INTEGER, version_num INTEGER, estado TEXT",
            "catalogo_repuestos": "id INTEGER PRIMARY KEY, codigo TEXT, bejerman_codigo TEXT, bejerman_controla_stock BOOLEAN, bejerman_controla_partida BOOLEAN, tipo_articulo TEXT, stock_on_hand NUMERIC(18,4)",
            "repuestos_stock_local": "repuesto_id INTEGER, deposito TEXT, cantidad NUMERIC(18,4), updated_at TIMESTAMP, PRIMARY KEY (repuesto_id, deposito)",
            "repuestos_movimientos": f"id {identity}, repuesto_id INTEGER, tipo TEXT, qty NUMERIC(12,2), stock_prev NUMERIC(12,2), stock_new NUMERIC(12,2), ref_tipo TEXT, ref_id INTEGER, nota TEXT, created_by INTEGER, deposito TEXT",
            "quote_items": "id INTEGER PRIMARY KEY, quote_id INTEGER, tipo TEXT, repuesto_id INTEGER, repuesto_codigo TEXT, qty NUMERIC(10,2), stock_deposito TEXT DEFAULT 'VAL', stock_partida TEXT",
            "repuestos_presupuesto_operaciones": f"""
                id {identity}, ingreso_id INTEGER, quote_id INTEGER, tipo TEXT, estado TEXT,
                origen_operacion_id BIGINT, company_key TEXT, request_payload {json_type},
                response_payload {json_type} DEFAULT '{{}}', last_error TEXT, created_by INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, UNIQUE(quote_id,tipo)
            """,
        }
        with connection.cursor() as cur:
            for name, columns in definitions.items():
                cur.execute(f"CREATE TEMPORARY TABLE {name} ({columns})")
            cur.execute("INSERT INTO ingresos VALUES (1,'diagnosticado'),(2,'diagnosticado'),(3,'entregado')")
            cur.execute("INSERT INTO quotes VALUES (10,1,1,'pendiente'),(20,2,1,'presupuestado'),(30,3,1,'pendiente')")
            cur.execute("INSERT INTO catalogo_repuestos VALUES (1,'1501001','1501001',TRUE,FALSE,'nuevo',0),(2,'LOCAL',NULL,NULL,NULL,'nuevo',0),(3,'SERVICIO','SERVICIO',FALSE,FALSE,'nuevo',0),(4,'NX-USADO',NULL,NULL,NULL,'usado',3)")
            cur.execute("INSERT INTO repuestos_stock_local VALUES (4,'TALLER',3,CURRENT_TIMESTAMP)")
            cur.execute("CREATE UNIQUE INDEX uq_tmp_taller ON repuestos_movimientos(ref_tipo,ref_id,tipo,repuesto_id) WHERE deposito='TALLER' AND ref_tipo='quote'")

    def tearDown(self):
        with connection.cursor() as cur:
            for name in ("repuestos_movimientos", "repuestos_stock_local", "repuestos_presupuesto_operaciones", "quote_items", "catalogo_repuestos", "quotes", "ingresos"):
                cur.execute(f"DROP TABLE {name}")

    def item(self, item_id, quote_id=10, qty="2", repuesto_id=1, deposito="VAL", partida=None):
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO quote_items (id,quote_id,tipo,repuesto_id,repuesto_codigo,qty,stock_deposito,stock_partida) VALUES (%s,%s,'repuesto',%s,'LOCAL',%s,%s,%s)",
                [item_id, quote_id, repuesto_id, qty, deposito, partida],
            )

    def operations(self):
        with connection.cursor() as cur:
            cur.execute("SELECT tipo,estado,request_payload,origen_operacion_id FROM repuestos_presupuesto_operaciones ORDER BY id")
            return [(kind, state, json.loads(payload) if isinstance(payload, str) else payload, origin) for kind, state, payload, origin in cur.fetchall()]

    def test_reserva_positivos_por_deposito_y_omite_descuentos_cerrados_y_sin_control(self):
        self.item(1, qty="2.50")
        self.item(2, qty="-1")
        self.item(3, quote_id=20, qty="3", deposito="SAR")
        self.item(4, quote_id=30, qty="99")
        self.item(5, repuesto_id=3, qty="99")
        self.assertEqual(get_reservations(), {(1, "VAL"): Decimal("2.50"), (1, "SAR"): Decimal("3")})
        self.assertEqual(get_reservations(exclude_quote_id=10), {(1, "SAR"): Decimal("3")})
        self.assertEqual(get_reservations(repuesto_ids=[]), {})

    def test_solo_la_ultima_version_reserva_y_rechazo_libera(self):
        self.item(1, qty="7")
        with connection.cursor() as cur:
            cur.execute("INSERT INTO quotes VALUES (11,1,2,'pendiente')")
        self.item(2, quote_id=11, qty="1")
        self.assertEqual(get_reservations(), {(1, "VAL"): Decimal("1")})
        with connection.cursor() as cur:
            cur.execute("UPDATE quotes SET estado='rechazado' WHERE id=11")
        self.assertEqual(get_reservations(), {})

    def test_cambiar_cantidad_y_deposito_actualiza_reserva_sin_acumular(self):
        self.item(1)
        with connection.cursor() as cur:
            cur.execute("UPDATE quote_items SET qty=4,stock_deposito='SAR' WHERE id=1")
        self.assertEqual(get_reservations(), {(1, "SAR"): Decimal("4")})
        with connection.cursor() as cur:
            cur.execute("DELETE FROM quote_items WHERE id=1")
        self.assertEqual(get_reservations(), {})

    def test_consumo_idempotente_y_snapshot_positivo_con_provisionales(self):
        self.item(1, qty="2")
        self.item(2, qty="-3")
        self.item(3, repuesto_id=2, qty="1", deposito="SAR")
        self.item(4, repuesto_id=3, qty="20")
        enqueue_quote_consumption(10, 1, 7)
        enqueue_quote_consumption(10, 1, 7)
        operations = self.operations()
        self.assertEqual(len(operations), 1)
        items = operations[0][2]["items"]
        self.assertEqual([(item["repuesto_id"], Decimal(item["cantidad"])) for item in items], [(1, Decimal("2")), (2, Decimal("1"))])
        self.assertFalse(items[1]["vinculado"])

    def test_anular_consumo_no_enviado_cancela_y_legado_no_crea_entradas(self):
        self.item(1)
        enqueue_quote_consumption(10, 1)
        reverse_quote_consumption(10, 1)
        reverse_quote_consumption(10, 1)
        reverse_quote_consumption(999, 1)
        self.assertEqual([(row[0], row[1]) for row in self.operations()], [("consumo", "cancelled")])

    def test_anular_confirmado_encola_una_reversion_del_snapshot_original(self):
        self.item(1, qty="2", deposito="SAR", partida="LOTE-1")
        enqueue_quote_consumption(10, 1)
        with connection.cursor() as cur:
            cur.execute("UPDATE repuestos_presupuesto_operaciones SET estado='succeeded'")
            cur.execute("UPDATE quote_items SET qty=99,stock_deposito='VAL'")
        reverse_quote_consumption(10, 1)
        reverse_quote_consumption(10, 1)
        rows = self.operations()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0:2], ("reversion", "pending"))
        self.assertEqual(rows[0][2], rows[1][2])
        self.assertIsNotNone(rows[1][3])

    def test_solo_descuentos_no_genera_consumo(self):
        self.item(1, qty="-1")
        self.assertIsNone(enqueue_quote_consumption(10, 1))
        self.assertEqual(self.operations(), [])

    def test_deposito_predeterminado_y_validacion(self):
        self.assertEqual(parse_stock_assignment({}), ("VAL", None))
        self.assertEqual(parse_stock_assignment({"stock_deposito": " sar ", "stock_partida": " X "}), ("SAR", "X"))
        with self.assertRaisesMessage(Exception, "VAL o SAR"):
            parse_stock_assignment({"stock_deposito": "STC"})

    def taller(self):
        with connection.cursor() as cur:
            cur.execute("SELECT cantidad FROM repuestos_stock_local WHERE repuesto_id=4")
            cantidad = cur.fetchone()[0]
            cur.execute("SELECT tipo,qty,stock_prev,stock_new FROM repuestos_movimientos ORDER BY id")
            return Decimal(str(cantidad)), [tuple(row) for row in cur.fetchall()]

    def test_usado_reserva_en_taller_aunque_el_renglon_diga_val(self):
        self.item(1, repuesto_id=4, qty="2", deposito="VAL")
        self.assertEqual(get_reservations(), {(4, "TALLER"): Decimal("2")})
        self.assertEqual(parse_stock_assignment({"repuesto_id": 4, "stock_deposito": "SAR", "stock_partida": "X"}), ("TALLER", None))
        with self.assertRaisesMessage(Exception, "sólo para repuestos usados"):
            parse_stock_assignment({"repuesto_id": 1, "stock_deposito": "TALLER"})

    def test_usado_se_descuenta_del_taller_al_aprobar_y_vuelve_al_anular_una_sola_vez(self):
        self.item(1, repuesto_id=4, qty="2")
        self.item(2, qty="1")
        enqueue_quote_consumption(10, 1, 7)
        enqueue_quote_consumption(10, 1, 7)
        cantidad, movimientos = self.taller()
        self.assertEqual(cantidad, Decimal("1"))
        self.assertEqual(movimientos, [("consumo", Decimal("-2.00"), Decimal("3.00"), Decimal("1.00"))])
        items = self.operations()[0][2]["items"]
        self.assertEqual([item["repuesto_id"] for item in items], [1])
        reverse_quote_consumption(10, 1, 7)
        reverse_quote_consumption(10, 1, 7)
        cantidad, movimientos = self.taller()
        self.assertEqual(cantidad, Decimal("3"))
        self.assertEqual([row[0] for row in movimientos], ["consumo", "devolucion"])

    def test_solo_usados_no_crea_operacion_en_bejerman(self):
        self.item(1, repuesto_id=4, qty="1")
        self.assertEqual(enqueue_quote_consumption(10, 1)["items"][0]["deposito"], "TALLER")
        self.assertEqual(self.operations(), [])
