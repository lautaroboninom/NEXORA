"""Regresiones de conciliación y permisos, con ERP y persistencia simulados."""
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.db import connection
import json
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from service import repuestos_bejerman_sync as sync
from service import repuestos_stock as stock
from service.views import repuestos_unificados_views as views
from service.views import repuestos_views as repuestos_views


def article(code="001-ABC", **fields):
    return {"codigo": code, "nombre": "Repuesto", "rubro": "15", "subrubro": "1501",
            "elemento1": "", "elemento2": "", "elemento3": "", "controla_stock": "1",
            "controla_partida": "0", **fields}


def response(rows):
    return {"DatosJSON": rows}


def stock_row(code="001-ABC", deposit="VAL", real="10.25", **fields):
    return {"Art_CodGen": code, "Art_CodDeposito": deposit, "Art_RealUM1": real,
            "Art_CompUM1": "0", "Art_DispUM1": real, **fields}


class RepuestosCodigoProvisionalTests(SimpleTestCase):
    def alta(self, ocupados=None, numeros_side_effect=None):
        request = SimpleNamespace(data={"subrubro_codigo": "1501", "nombre": "Placa"},
                                  user=SimpleNamespace(id=9))
        numeros = patch.object(repuestos_views, "_numeros_bejerman", return_value=ocupados or [],
                               side_effect=numeros_side_effect)
        with patch.object(repuestos_views, "require_roles"), \
                patch.object(repuestos_views, "user_has_permission", return_value=True), \
                patch.object(repuestos_views, "_can_manage_repuestos", return_value=True), \
                patch.object(repuestos_views, "_parse_repuesto_cost_input", return_value=None), \
                patch.object(repuestos_views, "stock_lock", return_value=nullcontext()), \
                patch.object(repuestos_views.transaction, "atomic", return_value=nullcontext()), \
                patch.object(repuestos_views, "_lock_subrubro", return_value={"codigo": "1501"}), \
                numeros as leer, \
                patch.object(repuestos_views, "_get_next_subrubro_num", return_value=3) as siguiente, \
                patch.object(repuestos_views, "exec_returning", return_value=42) as insert, \
                patch.object(repuestos_views, "exec_void"), \
                patch.object(repuestos_views, "_log_repuesto_cambio") as log, \
                patch.object(repuestos_views, "_load_repuesto_detail", return_value={"id": 42}):
            result = repuestos_views.RepuestosView().post(request)
        return result, leer, siguiente, insert, log

    def test_alta_asigna_codigo_por_subrubro_y_registra_origen(self):
        result, _, _, insert, log = self.alta()
        self.assertEqual(result.status_code, 201)
        self.assertEqual(insert.call_args.args[1][0], "1501003")
        self.assertEqual(log.call_args.args[:6], (42, "1501003", "alta_provisoria", None, "Placa", 9))

    def test_alta_saltea_los_numeros_que_ya_usa_bejerman(self):
        result, leer, siguiente, _, _ = self.alta(ocupados=[1, 2, 4])
        self.assertEqual(result.status_code, 201)
        leer.assert_called_once_with("1501")
        siguiente.assert_called_once_with("1501", [1, 2, 4])

    def test_sin_maestro_de_bejerman_no_se_inventa_un_codigo(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.alta(numeros_side_effect=ValidationError("No se pudo leer el maestro de artículos de Bejerman: sin conexión"))

    def test_numeros_de_bejerman_son_los_del_subrubro(self):
        articulos = [{"codigo": "1208002"}, {"codigo": " 1208062 "}, {"codigo": "1209001"}, {"codigo": "120800"},
                     {"codigo": "ME061"}, {"codigo": "1208-01"}, {"codigo": None}]
        with patch("service.repuestos_vinculo.maestro_reciente", return_value=(articulos, [])):
            self.assertEqual(repuestos_views._numeros_bejerman("1208"), [2, 62])

    def test_el_siguiente_numero_tambien_descarta_los_de_bejerman(self):
        with patch.object(repuestos_views, "q", return_value={"num": 19}) as consulta:
            self.assertEqual(repuestos_views._get_next_subrubro_num("1208", [2, 62]), 19)
        sql, params = consulta.call_args.args[:2]
        self.assertIn("UNNEST", sql)
        self.assertEqual(params, ["1208", [2, 62]])


class RepuestosCatalogoSeguroTests(SimpleTestCase):
    def preview(self, local, remote):
        with patch.object(sync, "fetch_catalog", return_value=(remote, [{"codigo": "1501", "nombre": "Turbina"}])), \
                patch.object(sync, "query", return_value=local), \
                patch.object(sync, "stock_lock", side_effect=lambda: nullcontext(True)), \
                patch.object(sync, "execute") as execute:
            report = sync.sync_catalog(dry_run=True)
            execute.assert_not_called()
            return report

    def test_codigo_con_ceros_y_guion_se_vincula_sin_conversion_numerica(self):
        local = [{"id": 7, "codigo": "001-abc", "bejerman_codigo": None}]
        report = self.preview(local, [article()])
        self.assertEqual(report["vinculados"][0]["id"], 7)
        self.assertEqual(report["vinculados"][0]["bejerman_codigo"], "001-ABC")
        self.assertFalse(report["nuevos"])
        self.assertEqual(sync.code_key(" 00012 "), "00012")
        self.assertEqual(sync.code_key("AB-01"), "AB-01")

    def test_codigos_locales_ambiguos_y_variantes_no_se_fusionan(self):
        local = [{"id": 1, "codigo": "001-ABC", "bejerman_codigo": None},
                 {"id": 2, "codigo": "001-abc", "bejerman_codigo": None}]
        report = self.preview(local, [article()])
        self.assertEqual(len(report["conflictos"]), 1)
        self.assertFalse(report["vinculados"])
        report = self.preview([], [article(elemento1="AZUL")])
        self.assertEqual(len(report["conflictos"]), 1)
        self.assertFalse(report["nuevos"])

    def test_codigo_local_ya_vinculado_a_otro_articulo_no_se_reasigna(self):
        local = [{"id": 1, "codigo": "001-ABC", "bejerman_codigo": "OTRO"}]
        report = self.preview(local, [article()])
        self.assertTrue(report["conflictos"])
        self.assertFalse(report["vinculados"])
        self.assertFalse(report["nuevos"])

    def test_alta_provisoria_con_codigo_coincidente_exige_revision(self):
        local = [{"id": 1, "codigo": "1501001", "bejerman_codigo": None,
                  "alta_provisoria": True, "tipo_articulo": "nuevo"}]
        report = self.preview(local, [article("1501001")])
        self.assertFalse(report["vinculados"])
        self.assertFalse(report["nuevos"])
        self.assertIn("vinculación explícita", report["conflictos"][0]["motivo"])

    def test_ficha_provisoria_ya_vinculada_se_sincroniza(self):
        local = [{"id": 1, "codigo": "1501001", "bejerman_codigo": "1501001",
                  "alta_provisoria": True, "tipo_articulo": "nuevo"}]
        report = self.preview(local, [article("1501001")])
        self.assertEqual(report["vinculados"][0]["id"], 1)
        self.assertFalse(report["conflictos"])

    def test_importa_rubro_completo_y_conserva_vinculables_de_otro_rubro(self):
        local = [{"id": 8, "codigo": "1208001", "bejerman_codigo": None}]
        report = self.preview(local, [article(), article("1208001", rubro="12"), article("OTRO", rubro="11")])
        self.assertEqual([item["codigo"] for item in report["nuevos"]], ["001-ABC"])
        self.assertEqual([item["id"] for item in report["vinculados"]], [8])

    def test_preview_detecta_subrubro_ausente(self):
        report = self.preview([], [article(subrubro="INEXISTENTE")])
        self.assertFalse(report["nuevos"])
        self.assertEqual(report["conflictos"][0]["motivo"], "Subrubro ausente del maestro.")


class RepuestosLecturaStockTests(SimpleTestCase):
    def test_un_renglon_malformado_no_se_descarta_para_publicar_lectura_parcial(self):
        client = Mock()
        for rows in ([stock_row(), {}], [stock_row(), "error"], [stock_row(real=None)]):
            client.obtener_stock_deposito.return_value = response(rows)
            with self.assertRaises(ValueError):
                sync.fetch_stock(client, "VAL")

    def test_stock_decimal_preserva_cuatro_decimales_y_codigo(self):
        client = Mock()
        client.obtener_stock_deposito.return_value = {
            "DatosJSON": '[{"Art_CodGen":"00012","Art_CodDeposito":"VAL","Art_RealUM1":123456789.1234}]'
        }
        rows = sync.fetch_stock(client, "VAL")
        self.assertEqual(rows[0]["articleCode"], "00012")
        self.assertEqual(rows[0]["realQuantity"], Decimal("123456789.1234"))

    def test_fallo_del_segundo_deposito_no_publica_ningun_snapshot(self):
        client = Mock()
        client.obtener_stock_deposito.side_effect = [response([stock_row()]), RuntimeError("ERP no disponible")]
        with patch.object(sync, "stock_lock", side_effect=lambda: nullcontext(True)), \
                patch.object(sync, "publish_stock") as publish, patch.object(sync, "execute") as execute:
            with self.assertRaisesMessage(RuntimeError, "ERP no disponible"):
                sync.sync_stock(client=client)
        publish.assert_not_called()
        execute.assert_not_called()

    def test_deposito_equivocado_y_cantidad_no_finita_se_rechazan(self):
        client = Mock()
        for rows in ([stock_row(deposit="SAR")], [stock_row(real="NaN")]):
            client.obtener_stock_deposito.return_value = response(rows)
            with self.assertRaises(ValueError):
                sync.fetch_stock(client, "VAL")

    def test_agregado_y_partidas_no_suman_existencias_dos_veces(self):
        rows = [{"articleCode": "001-ABC", "partida": "", "realQuantity": "10", "committedQuantity": "0"},
                {"articleCode": "001-ABC", "partida": "A", "realQuantity": "4", "committedQuantity": "0"},
                {"articleCode": "001-ABC", "partida": "B", "realQuantity": "6", "committedQuantity": "0"}]
        with patch.object(sync, "query", side_effect=[[{"id": 1, "bejerman_codigo": "001-ABC", "stock_on_hand": 99}], None]), \
                patch.object(sync, "execute") as execute:
            sync.publish_stock({"VAL": rows}, skip_keys=set())
        inserts = [call for call in execute.call_args_list if "INSERT INTO repuestos_stock_bejerman" in call.args[0]]
        self.assertEqual(len(inserts), 3)
        self.assertEqual(inserts[0].args[1][3], Decimal("10"))


class RepuestosDisponibilidadTests(SimpleTestCase):
    def fixtures(self, *, date=True):
        now = timezone.now() if date else None
        rows = [{"repuesto_id": 1, "bejerman_codigo": "001", "bejerman_controla_stock": True,
                 "bejerman_controla_partida": True, "deposito": deposit, "partida": "",
                 "stock_real": Decimal(quantity), "stock_comprometido": Decimal(0),
                 "stock_disponible": Decimal(quantity), "sincronizado_at": now,
                 "reservado_nexora": Decimal(3) if deposit == "VAL" else Decimal(0),
                 "consumo_pendiente": Decimal(2) if deposit == "SAR" else Decimal(0)}
                for deposit, quantity in (("VAL", "20"), ("SAR", "5"))]
        rows.append({**rows[0], "partida": "LOTE", "stock_real": Decimal("20")})
        return rows

    def test_disponible_resta_reservas_y_pendientes_sin_restar_otra_vez_confirmados(self):
        with patch.object(stock, "query", return_value=self.fixtures()) as query:
            result = stock.get_stock_summary([1])[1]
        query.assert_called_once()
        self.assertEqual(result["stock_bejerman"], Decimal(25))
        self.assertEqual(result["reservado_nexora"], Decimal(3))
        self.assertEqual(result["consumo_pendiente"], Decimal(2))
        self.assertEqual(result["disponible"], Decimal(20))
        self.assertEqual(result["estado_sync"], "pendiente")

    def test_fecha_ausente_no_se_presenta_como_lectura_confirmada_reciente(self):
        with patch.object(stock, "query", return_value=self.fixtures(date=False)) as query:
            self.assertEqual(stock.get_stock_summary([1])[1]["estado_sync"], "sin_datos")
        query.assert_called_once()

    def test_ajuste_por_conteo_pendiente_suma_al_disponible(self):
        rows = self.fixtures()
        for row in rows:
            if row["deposito"] == "VAL":
                row["ajuste_pendiente"] = Decimal("5")
        with patch.object(stock, "query", return_value=rows):
            result = stock.get_stock_summary([1])[1]
        self.assertEqual(result["ajuste_pendiente"], Decimal(5))
        self.assertEqual(result["disponible"], Decimal(25))
        self.assertEqual(result["estado_sync"], "pendiente")

    def test_lotes_ordenados_del_mas_viejo_al_mas_nuevo(self):
        import datetime as dt
        rows = self.fixtures()
        base = rows[0]
        rows = [row for row in rows if row["partida"] == ""] + [
            {**base, "partida": "NUEVO", "stock_disponible": Decimal(1), "fecha_vto_ingreso": dt.date(2025, 2, 27)},
            {**base, "partida": "SIN-FECHA", "stock_disponible": Decimal(1), "fecha_vto_ingreso": None},
            {**base, "partida": "VIEJO-VACIO", "stock_disponible": Decimal(0), "fecha_vto_ingreso": dt.date(2022, 10, 5)},
            {**base, "partida": "VIEJO", "stock_disponible": Decimal(1), "fecha_vto_ingreso": dt.date(2023, 12, 5)},
        ]
        with patch.object(stock, "query", return_value=rows):
            result = stock.get_stock_summary([1])[1]
        lots = result["stock_depositos"][0]["partidas"]
        self.assertEqual([lot["partida"] for lot in lots], ["VIEJO-VACIO", "VIEJO", "NUEVO", "SIN-FECHA"])
        self.assertEqual([lot["partida"] for lot in lots if lot["usar_primero"]], ["VIEJO"])
        self.assertEqual(result["lote_mas_antiguo"]["partida"], "VIEJO")

    def test_usado_tiene_un_solo_deposito_taller_sin_bejerman(self):
        rows = [{"repuesto_id": 2, "bejerman_codigo": None, "bejerman_controla_stock": None,
                 "bejerman_controla_partida": None, "tipo_articulo": "usado", "deposito": "TALLER",
                 "partida": None, "stock_real": None, "stock_comprometido": None, "stock_disponible": None,
                 "sincronizado_at": None, "stock_local": Decimal("4"), "stock_local_at": timezone.now(),
                 "reservado_nexora": Decimal("1"), "consumo_pendiente": Decimal(0), "ajuste_pendiente": Decimal(0)}]
        with patch.object(stock, "query", return_value=rows):
            result = stock.get_stock_summary([2])[2]
            filtered = stock.get_stock_summary([2], deposito="VAL")[2]
        self.assertEqual([row["deposito"] for row in result["stock_depositos"]], ["TALLER"])
        self.assertEqual((result["stock_local"], result["disponible"], result["estado_sync"]), (Decimal(4), Decimal(3), "local"))
        self.assertIsNone(result["stock_bejerman"])
        self.assertIsNone(filtered["disponible"])


class RepuestosSummarySnapshotTests(TestCase):
    """Intercalaciones al devolver el SELECT, con tablas TEMP de la base test_."""

    def setUp(self):
        if connection.vendor != "postgresql":
            self.fail("La proyección de stock requiere PostgreSQL en la base de pruebas.")
        definitions = {
            "ingresos": "id INTEGER PRIMARY KEY,estado TEXT",
            "quotes": "id INTEGER PRIMARY KEY,ingreso_id INTEGER,version_num INTEGER,estado TEXT",
            "catalogo_repuestos": "id INTEGER PRIMARY KEY,bejerman_codigo TEXT,bejerman_controla_stock BOOLEAN,bejerman_controla_partida BOOLEAN,tipo_articulo TEXT,bejerman_factor_conversion NUMERIC",
            "quote_items": "id INTEGER PRIMARY KEY,quote_id INTEGER,tipo TEXT,repuesto_id INTEGER,qty NUMERIC(10,2),stock_deposito TEXT",
            "repuestos_stock_bejerman": "repuesto_id INTEGER,company_key TEXT,deposito TEXT,partida TEXT,stock_real NUMERIC(18,4),stock_comprometido NUMERIC(18,4),stock_disponible NUMERIC(18,4),sincronizado_at TIMESTAMPTZ",
            "repuestos_presupuesto_operaciones": "id INTEGER PRIMARY KEY,tipo TEXT,estado TEXT,request_payload JSONB,response_payload JSONB",
            "repuestos_partidas_bejerman": "repuesto_id INTEGER,deposito TEXT,partida TEXT,fecha_vto_ingreso DATE",
            "repuestos_stock_local": "repuesto_id INTEGER,deposito TEXT,cantidad NUMERIC(18,4),updated_at TIMESTAMPTZ",
        }
        with connection.cursor() as cur:
            for name, columns in definitions.items():
                cur.execute(f"CREATE TEMPORARY TABLE {name} ({columns})")
            cur.execute("INSERT INTO ingresos VALUES (1,'diagnosticado')")
            cur.execute("INSERT INTO quotes VALUES (10,1,1,'pendiente')")
            cur.execute("INSERT INTO catalogo_repuestos VALUES (1,'00012',TRUE,FALSE,'nuevo',1)")
            cur.execute("INSERT INTO quote_items VALUES (1,10,'repuesto',1,2,'VAL')")
            cur.execute("""INSERT INTO repuestos_stock_bejerman VALUES
                (1,'SEPID','VAL','',10.1234,0,10.1234,CURRENT_TIMESTAMP),
                (1,'SEPID','SAR','',0,0,0,CURRENT_TIMESTAMP)
            """)

    def tearDown(self):
        with connection.cursor() as cur:
            for name in ("repuestos_stock_local", "repuestos_partidas_bejerman", "repuestos_presupuesto_operaciones",
                         "repuestos_stock_bejerman", "quote_items", "catalogo_repuestos", "quotes", "ingresos"):
                cur.execute(f"DROP TABLE {name}")

    def approve(self):
        payload = json.dumps({"items": [{"repuesto_id": 1, "cantidad": "2", "deposito": "VAL"}]})
        with connection.cursor() as cur:
            cur.execute("UPDATE quotes SET estado='aprobado' WHERE id=10")
            cur.execute("INSERT INTO repuestos_presupuesto_operaciones VALUES (1,'consumo','pending',%s::jsonb,'{}'::jsonb)", [payload])

    def confirm(self):
        with connection.cursor() as cur:
            cur.execute("UPDATE repuestos_stock_bejerman SET stock_real=8.1234,stock_disponible=8.1234 WHERE deposito='VAL'")
            cur.execute("""UPDATE repuestos_presupuesto_operaciones
                SET estado='succeeded',response_payload='{"documents":{"VAL":{"status":"confirmed"}}}'::jsonb WHERE id=1
            """)

    def read_during(self, change):
        fired = False

        def interleave(execute, sql, params, many, context):
            nonlocal fired
            result = execute(sql, params, many, context)
            if not fired and "WITH selected_catalog" in sql:
                fired = True
                # El servidor ya tomó la foto del SELECT; esta escritura sucede
                # antes de fetchall. Una siguiente consulta vería el estado nuevo.
                change()
            return result

        with connection.execute_wrapper(interleave):
            result = stock.get_stock_summary([1])[1]
        self.assertTrue(fired)
        return result

    def test_proyeccion_usa_un_select_y_conserva_precision_y_exclusion_propia(self):
        with self.assertNumQueries(1):
            result = stock.get_stock_summary([1])[1]
        self.assertEqual(result["disponible"], Decimal("8.1234"))
        with self.assertNumQueries(1):
            own = stock.get_stock_summary([1], exclude_quote_id=10, deposito="VAL")[1]
        self.assertEqual(own["disponible"], Decimal("10.1234"))
        self.assertEqual(own["reservado_nexora"], 0)

    def test_aprobacion_entre_execute_y_fetch_no_duplica_reserva_y_consumo(self):
        before = self.read_during(self.approve)
        after = stock.get_stock_summary([1])[1]
        self.assertEqual(before["reservado_nexora"], Decimal("2"))
        self.assertEqual(before["consumo_pendiente"], 0)
        self.assertEqual(after["reservado_nexora"], 0)
        self.assertEqual(after["consumo_pendiente"], Decimal("2"))
        self.assertEqual(before["disponible"], Decimal("8.1234"))
        self.assertEqual(after["disponible"], before["disponible"])

    def test_confirmacion_entre_execute_y_fetch_no_mezcla_saldo_viejo_y_cola_nueva(self):
        self.approve()
        before = self.read_during(self.confirm)
        after = stock.get_stock_summary([1])[1]
        self.assertEqual(before["stock_bejerman"], Decimal("10.1234"))
        self.assertEqual(before["consumo_pendiente"], Decimal("2"))
        self.assertEqual(after["stock_bejerman"], Decimal("8.1234"))
        self.assertEqual(after["consumo_pendiente"], 0)
        self.assertEqual(before["disponible"], Decimal("8.1234"))
        self.assertEqual(after["disponible"], before["disponible"])

    def test_documento_confirmado_se_excluye_aunque_otro_deposito_siga_bloqueado(self):
        self.approve()
        payload = json.dumps({"items": [
            {"repuesto_id": 1, "cantidad": "2", "deposito": "VAL"},
            {"repuesto_id": 1, "cantidad": "1.5000", "deposito": "SAR"},
        ]})
        with connection.cursor() as cur:
            cur.execute("UPDATE repuestos_stock_bejerman SET stock_real=8.1234,stock_disponible=8.1234 WHERE deposito='VAL'")
            cur.execute("UPDATE repuestos_stock_bejerman SET stock_real=5,stock_disponible=5 WHERE deposito='SAR'")
            cur.execute("""UPDATE repuestos_presupuesto_operaciones
                SET estado='blocked',request_payload=%s::jsonb,
                    response_payload='{"documents":{"VAL":{"status":"confirmed"}}}'::jsonb WHERE id=1
            """, [payload])
        with self.assertNumQueries(1):
            result = stock.get_stock_summary([1])[1]
        self.assertEqual(result["consumo_pendiente"], Decimal("1.5000"))
        self.assertEqual(result["stock_bejerman"], Decimal("13.1234"))
        self.assertEqual(result["disponible"], Decimal("11.6234"))


@override_settings(PERMISSIONS_V2_ENABLED=True)
class RepuestosPermisosYConteoTests(SimpleTestCase):
    def request(self, view, *, method="post", data=None, allowed=None, **kwargs):
        factory = APIRequestFactory()
        request = getattr(factory, method)("/api/repuestos/", data or {}, format="json")
        force_authenticate(request, user=SimpleNamespace(id=7, rol="jefe_veedor", is_authenticated=True))
        with patch("service.permissions.get_request_effective_permissions", return_value=allowed or {}):
            return view.as_view()(request, **kwargs)

    def test_permiso_de_lectura_no_autoriza_sincronizar_vincular_o_reasignar(self):
        with patch.object(views, "execute") as execute, patch.object(views, "fetch_catalog") as fetch:
            for view, kwargs in (
                (views.RepuestosSincronizacionView, {}),
                (views.RepuestoVinculoBejermanView, {"repuesto_id": 1}),
                (views.RepuestoOperacionResolverView, {"operacion_id": 1}),
            ):
                result = self.request(view, allowed={"page.spare_parts": True}, **kwargs)
                self.assertEqual(result.status_code, 403)
        execute.assert_not_called()
        fetch.assert_not_called()

    def test_conteo_requiere_permiso_temporal_o_de_gestion(self):
        with patch("service.views.repuestos_views._can_manage_repuestos", return_value=False), patch.object(views, "execute") as execute:
            result = self.request(views.RepuestoConteoView, data={"cantidad": 3},
                                  allowed={"page.spare_parts": True}, repuesto_id=1)
        self.assertEqual(result.status_code, 403)
        execute.assert_not_called()

    def test_conteo_delega_el_ajuste_y_no_toca_el_saldo_legal(self):
        resultado = {"ok": True, "resultado": "ajuste", "diferencia": Decimal("-2.5")}
        with patch("service.views.repuestos_views._can_manage_repuestos", return_value=True), \
                patch.object(views, "registrar_conteo", return_value=resultado) as registrar, \
                patch.object(views, "execute") as execute:
            result = self.request(views.RepuestoConteoView, data={"cantidad": "7.5", "deposito": "VAL"},
                                  allowed={"page.spare_parts": True}, repuesto_id=1)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data["diferencia"], Decimal("-2.5"))
        self.assertEqual(registrar.call_args.args[:2], (1, {"cantidad": "7.5", "deposito": "VAL"}))
        execute.assert_not_called()

    def test_descartar_ajuste_requiere_gestion(self):
        with patch.object(views, "descartar_ajuste") as descartar:
            result = self.request(views.RepuestoOperacionDescartarView, allowed={"page.spare_parts": True}, operacion_id=1)
        self.assertEqual(result.status_code, 403)
        descartar.assert_not_called()
