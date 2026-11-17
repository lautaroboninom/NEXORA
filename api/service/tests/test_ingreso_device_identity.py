"""Recepción reutiliza el inventario sin reescribir sus datos conocidos.

SimpleTestCase prohíbe conexiones. Se ejecuta la vista sin su decorador atómico y
se inyectan SQL, locks, transacciones y preflight; no se usa ninguna base real.
"""

from contextlib import ExitStack, nullcontext
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from service.tests.test_device_identity import device
from service.views.ingresos_views import NuevoIngresoLoteView, NuevoIngresoView


class NuevoIngresoDeviceIdentityTests(SimpleTestCase):
    def _post(self, rows, *, equipment=None, model_type="Monitor multiparametrico", open_ingreso=None):
        payload = {
            "cliente": {"id": 12},
            "equipo": {
                "marca_id": 5,
                "modelo_id": 88,
                "tipo_equipo": model_type,
                "numero_serie": "M15B11090004",
                **(equipment or {}),
            },
            "motivo": "reparación",
            "ubicacion_id": 3,
        }
        request = SimpleNamespace(data=payload, user=SimpleNamespace(id=7), user_id=7)
        queries, inserts, writes, events = [], [], [], []

        def query(sql, params=None, one=False):
            statement = " ".join(sql.split())
            queries.append((statement, params))
            if "pg_advisory_xact_lock" in statement:
                events.append(("lock", params[0]))
                return None
            if "SELECT d.*" in statement:
                events.append(("resolve", None))
                return deepcopy(rows)
            if "FROM customers WHERE id=" in statement:
                return {"id": 12, "cod_empresa": "ALCLA", "razon_social": "ALCLA"}
            if "SELECT id FROM marcas" in statement or "SELECT id FROM models" in statement:
                return {"id": params[0]}
            if "SELECT COALESCE(tipo_equipo" in statement and "FROM models" in statement:
                return {"tipo_equipo": model_type}
            if "t.estado NOT IN" in statement:
                return [{
                    "device_id": rows[0]["id"],
                    "tipo_equipo": model_type,
                    **open_ingreso,
                }] if open_ingreso else []
            if "SELECT MAX(" in statement:
                return None
            raise AssertionError(f"Consulta inesperada: {statement}")

        def insert(sql, params=None):
            statement = " ".join(sql.split())
            inserts.append((statement, params))
            events.append(("insert", statement))
            if "INSERT INTO devices" in statement:
                return 50001
            if "INSERT INTO ingresos" in statement:
                return 40001
            raise AssertionError(f"Inserción inesperada: {statement}")

        def write(sql, params=None):
            writes.append((" ".join(sql.split()), params))

        mocks = {
            "require_any_permission": None,
            "_map_motivo_to_db_label": "reparación",
            "_get_motivo_enum_values_raw": [],
            "_mg_owner_customer_id": 7,
            "_has_table_column": False,
            "_compute_factory_warranty_from_bejerman_sale": {"garantia": False},
            "_salida_taller_expr": "t.fecha_entrega",
            "_salida_taller_lateral_sql": "",
            "_ingresos_has_permite_reparacion_col": False,
            "_set_audit_user": None,
        }
        with ExitStack() as stack:
            for name, value in mocks.items():
                stack.enter_context(patch(f"service.views.ingresos_views.{name}", return_value=value))
            stack.enter_context(patch("service.views.helpers_impl.repair_pk_sequence"))
            stack.enter_context(patch("service.views.ingresos_views.connection", SimpleNamespace(vendor="postgresql", in_atomic_block=True)))
            stack.enter_context(patch("service.views.ingresos_views.transaction.atomic", side_effect=lambda *args, **kwargs: nullcontext()))
            stack.enter_context(patch("service.views.ingresos_views.q", side_effect=query))
            stack.enter_context(patch("service.views.ingresos_views.exec_returning", side_effect=insert))
            stack.enter_context(patch("service.views.ingresos_views.exec_void", side_effect=write))
            preflight = stack.enter_context(patch("service.views.ingresos_views.preflight_ris_for_request_payload", return_value={"can_emit": True}))
            view = NuevoIngresoView()
            response = type(view).post.__wrapped__(view, request)
        return response, queries, inserts, writes, events, preflight

    def test_serie_y_tipo_sin_tilde_reutilizan_la_ficha_y_su_historial(self):
        response, _, inserts, writes, _, preflight = self._post([device()])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(inserts), 1)
        self.assertIn("INSERT INTO ingresos", inserts[0][0])
        self.assertEqual(inserts[0][1][0], 17095)
        self.assertEqual(preflight.call_args.args[0]["equipo"]["device_id"], 17095)
        self.assertFalse(any("marca_id=" in sql or "model_id=" in sql or "tipo_equipo=" in sql for sql, _ in writes))

    def test_el_id_elegido_no_se_pierde_entre_dos_fichas_equivalentes(self):
        response, _, inserts, _, _, _ = self._post(
            [device(), device(id=29368, numero_interno="")], equipment={"device_id": 17095},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(inserts[0][1][0], 17095)

    def test_modelo_incompatible_no_actualiza_ni_emite_el_preflight(self):
        response, _, inserts, writes, _, preflight = self._post([device()], equipment={"modelo_id": 99})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["conflict_type"], "DEVICE_DATA_MISMATCH")
        self.assertEqual(response.data["device_id"], 17095)
        self.assertEqual(inserts, [])
        self.assertEqual(writes, [])
        preflight.assert_not_called()

    def test_no_normaliza_mg_ni_tipo_historicos_al_ingresar_de_nuevo(self):
        historical = device(
            tipo_equipo="MONITOR  MULTIPARAMETRICO",
            tipo_equipo_efectivo="MONITOR  MULTIPARAMETRICO",
            numero_interno="mg003358",
        )
        response, _, _, writes, _, _ = self._post([historical], equipment={"numero_interno": "MG 3358"})
        self.assertEqual(response.status_code, 201)
        self.assertFalse(any("tipo_equipo=" in sql or "numero_interno =" in sql for sql, _ in writes))

    def test_lock_de_serie_se_toma_antes_de_resolver_y_crear(self):
        response, _, inserts, _, events, _ = self._post([])
        self.assertEqual(response.status_code, 201)
        lock_pos = events.index(("lock", "nexora.device.ns:M15B11090004"))
        resolve_pos = events.index(("resolve", None))
        insert_pos = next(index for index, event in enumerate(events) if event[0] == "insert")
        self.assertLess(lock_pos, resolve_pos)
        self.assertLess(resolve_pos, insert_pos)
        self.assertIn("INSERT INTO devices", inserts[0][0])

    def test_equipo_de_otro_tipo_crea_su_ficha_sin_tocar_el_existente(self):
        for tipo_existente, tipo_ingresado in (
            ("CPAP", "Calentador humidificador"),
            ("Monitor multiparamétrico", "Bomba de infusión"),
            ("Concentrador de oxígeno", "Ventilador"),
        ):
            with self.subTest(existente=tipo_existente, ingresado=tipo_ingresado):
                existing = device(tipo_equipo=tipo_existente, tipo_equipo_efectivo=tipo_existente)
                response, _, inserts, writes, _, _ = self._post(
                    [existing], model_type=tipo_ingresado,
                )
                self.assertEqual(response.status_code, 201)
                self.assertIn("INSERT INTO devices", inserts[0][0])
                self.assertEqual(inserts[0][1][-1], tipo_ingresado)
                self.assertFalse(any(params and params[-1] == 17095 for _, params in writes))

    def test_completa_serie_vacia_y_conserva_mg_existente(self):
        response, _, inserts, writes, _, _ = self._post(
            [device(numero_serie="")], equipment={"device_id": 17095, "numero_interno": "3358"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(inserts[0][1][0], 17095)
        self.assertIn(("UPDATE devices SET numero_serie=%s WHERE id=%s", ["M15B11090004", 17095]), writes)
        self.assertFalse(any("numero_interno =" in sql for sql, _ in writes))

    def test_completa_mg_vacio_sin_cambiar_la_serie(self):
        response, _, _, writes, _, _ = self._post(
            [device(numero_interno="")], equipment={"device_id": 17095, "numero_interno": "3358"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertIn(("UPDATE devices SET numero_interno = NULLIF(%s,'') WHERE id=%s", ["MG 3358", 17095]), writes)
        self.assertFalse(any("numero_serie=" in sql for sql, _ in writes))

    def test_os_abierta_se_busca_sin_comparacion_textual_de_tildes(self):
        now = timezone.now()
        open_ingreso = {"id": 29900, "fecha_ingreso": now, "fecha_creacion": now, "estado": "ingresado"}
        response, queries, inserts, writes, _, _ = self._post([device()], open_ingreso=open_ingreso)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["conflict_type"], "INGRESO_DUPLICADO")
        os_query = next((sql, params) for sql, params in queries if "t.estado NOT IN" in sql)
        self.assertEqual(os_query[1], [17095, "M15B11090004"])
        self.assertIn("WHERE (d.id=%s OR", os_query[0])
        self.assertNotIn("AND LOWER", os_query[0])
        self.assertEqual(inserts, [])
        self.assertEqual(writes, [])

    def test_os_de_duplicado_historico_de_la_misma_identidad_tambien_bloquea(self):
        now = timezone.now()
        open_ingreso = {
            "id": 29900, "device_id": 29368, "tipo_equipo": "MONITOR  MULTIPARAMETRICO",
            "fecha_ingreso": now, "fecha_creacion": now, "estado": "ingresado",
        }
        response, _, inserts, writes, _, _ = self._post(
            [device(), device(id=29368, numero_interno="")],
            equipment={"device_id": 17095}, open_ingreso=open_ingreso,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["conflict_type"], "INGRESO_DUPLICADO")
        self.assertEqual(inserts, [])
        self.assertEqual(writes, [])

    def test_os_del_principal_no_bloquea_su_accesorio_de_otro_tipo(self):
        now = timezone.now()
        open_ingreso = {
            "id": 29900, "device_id": 29368, "tipo_equipo": "CPAP",
            "fecha_ingreso": now, "fecha_creacion": now, "estado": "ingresado",
        }
        accessory = device(tipo_equipo="Calentador humidificador", tipo_equipo_efectivo="Calentador humidificador")
        response, _, inserts, _, _, _ = self._post(
            [accessory], model_type="Calentador humidificador", open_ingreso=open_ingreso,
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(inserts[0][1][0], 17095)


class NuevoIngresoBatchIdentityLocksTests(SimpleTestCase):
    def test_lotes_invertidos_adquieren_todas_las_claves_en_el_mismo_orden(self):
        equipment_a = {"numero_serie": "SERIE A", "numero_interno": "3358", "device_id": 17095}
        equipment_b = {"numero_serie": "SERIE B", "numero_interno": "3359", "device_id": 29368}
        orders = []
        for equipments in ([equipment_a, equipment_b], [equipment_b, equipment_a]):
            locks = []
            request = SimpleNamespace(
                data={"items": [{"equipo": equipment} for equipment in equipments]},
                user=SimpleNamespace(id=7),
            )
            failure = SimpleNamespace(status_code=409, data={"detail": "Interrumpir después de reservar todas las claves."})
            with (
                patch("service.views.ingresos_views.require_any_permission"),
                patch("service.views.ingresos_views.connection", SimpleNamespace(vendor="postgresql")),
                patch("service.views.ingresos_views.transaction.atomic", side_effect=lambda *args, **kwargs: nullcontext()),
                patch("service.views.ingresos_views.preflight_ris_for_request_payload", return_value={"can_emit": True}),
                patch("service.views.ingresos_views.q", side_effect=lambda sql, params, **kwargs: locks.append(params[0])),
                patch("service.views.ingresos_views.NuevoIngresoView.post", return_value=failure) as child,
            ):
                response = NuevoIngresoLoteView().post(request)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(child.call_count, 1)
            self.assertEqual(len(locks), 6)
            self.assertEqual(locks, sorted(set(locks)))
            orders.append(locks)
        self.assertEqual(orders[0], orders[1])
