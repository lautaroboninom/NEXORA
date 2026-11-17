import datetime as dt
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from service.views.devices_views import DeviceIdentificadoresView
from service.views.preventivos_views import (
    PreventivoClientesListView,
    PreventivoRevisionCerrarView,
    PreventivoRevisionDetailView,
    PreventivoRevisionItemsView,
    _institution_devices,
    _present_revision_item,
    _revision_editable,
    _seed_customer_revision_items,
)


class PreventivoInstitucionesListTests(SimpleTestCase):
    def request(self, **params):
        return SimpleNamespace(GET=params)

    def row(self, **values):
        return {
            "customer_id": 7, "razon_social": "Clínica ALCLA", "alias_interno": "Rehabilitación",
            "cod_empresa": "", "cuit": "30-12345678-9", "telefono": "1234", "email": "",
            "preventivo_plan_id": None, **values,
        }

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q")
    def test_incluye_clientes_sin_codigo_y_sin_plan_para_el_buscador(self, query, require_roles):
        query.return_value = [self.row()]
        response = PreventivoClientesListView().get(self.request())
        row = response.data["items"][0]
        self.assertEqual(row["customer_id"], 7)
        self.assertEqual(row["alias_interno"], "Rehabilitación")
        self.assertEqual(row["cuit"], "30-12345678-9")
        self.assertEqual(row["cod_empresa"], "")
        self.assertIsNone(row["plan"])
        self.assertEqual(row["preventivo_estado"], "sin_plan")
        require_roles.assert_called_once()

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q", return_value=[])
    def test_busqueda_parametrizada_incluye_alias_y_cuit(self, query, _roles):
        PreventivoClientesListView().get(self.request(q="Rehabilitación"))
        sql, params = query.call_args.args
        self.assertIn("c.alias_interno", sql)
        self.assertIn("c.cuit", sql)
        self.assertNotIn("Rehabilitación", sql)
        self.assertEqual(params, ["%Rehabilitación%"] * 5)

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q", return_value=[])
    def test_busca_cuit_sin_formato_sin_confundir_nombres_con_numeros(self, query, _roles):
        PreventivoClientesListView().get(self.request(q="30-12345678-9"))
        self.assertEqual(query.call_args.args[1][-1], "%30123456789%")
        PreventivoClientesListView().get(self.request(q="Clínica 2"))
        self.assertEqual(query.call_args.args[1][-1], "%Clínica 2%")

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q")
    def test_conserva_plan_borrador_y_filtrado_por_estado(self, query, _roles):
        query.return_value = [self.row(preventivo_plan_id=9, periodicidad_valor=6, periodicidad_unidad="meses",
                                       aviso_anticipacion_dias=30, activa=True, proxima_revision_fecha=dt.date(2000, 1, 1),
                                       borrador_revision_id=12), self.row(customer_id=8)]
        result = PreventivoClientesListView().get(self.request(preventivo_estado="vencido")).data
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["plan"]["customer_id"], 7)
        self.assertEqual(result["items"][0]["borrador_revision_id"], 12)

    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views.q")
    def test_rechaza_estado_invalido_sin_consultar_datos(self, query, _roles):
        with self.assertRaises(ValidationError):
            PreventivoClientesListView().get(self.request(preventivo_estado="inventado"))
        query.assert_not_called()


@patch("service.views.preventivos_views._set_audit_user")
@patch("service.views.preventivos_views.require_roles")
class PreventivoRevisionCorreccionTests(SimpleTestCase):
    def request(self, data=None):
        return SimpleNamespace(data=data or {}, user=SimpleNamespace(id=5))

    def rev(self, **values):
        return {
            "id": 30, "plan_id": 9, "estado": "cerrada", "scope_type": "customer", "plan_customer_id": 7,
            "fecha_realizada": dt.date(2026, 11, 1), "resumen": "", "periodicidad_valor": 6,
            "periodicidad_unidad": "meses", "ultima_revision_fecha": dt.date(2026, 11, 1), **values,
        }

    def patch_revision(self, data, rev, latest):
        with (
            patch("service.views.preventivos_views._fetch_revision", return_value=rev),
            patch("service.views.preventivos_views._latest_closed_revision", side_effect=latest),
            patch("service.views.preventivos_views._revision_detail_payload", return_value={}),
            patch("service.views.preventivos_views.exec_void") as exec_void,
            patch("service.views.preventivos_views._set_plan_last_revision") as set_plan,
        ):
            response = PreventivoRevisionDetailView.patch.__wrapped__(PreventivoRevisionDetailView(), self.request(data), revision_id=30)
        return response, exec_void, set_plan

    def test_solo_las_revisiones_de_institucion_se_corrigen_cerradas(self, _roles, _audit):
        self.assertTrue(_revision_editable({"estado": "borrador", "scope_type": "device"}))
        self.assertTrue(_revision_editable({"estado": "cerrada", "scope_type": "customer"}))
        self.assertFalse(_revision_editable({"estado": "cerrada", "scope_type": "device"}))

    def test_corregir_la_fecha_de_la_ultima_recalcula_el_plan(self, _roles, _audit):
        rev = self.rev()
        response, exec_void, set_plan = self.patch_revision(
            {"fecha_realizada": "2026-10-15"}, rev,
            [{"id": 30, "fecha_realizada": dt.date(2026, 11, 1)}, {"id": 30, "fecha_realizada": dt.date(2026, 10, 15)}],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(exec_void.call_args.args[1], [dt.date(2026, 10, 15), None, 5, 30])
        set_plan.assert_called_once_with(rev, dt.date(2026, 10, 15), 5)

    def test_corregir_una_revision_anterior_a_la_ultima_no_toca_el_plan(self, _roles, _audit):
        rev = self.rev(fecha_realizada=dt.date(2026, 5, 1), ultima_revision_fecha=dt.date(2026, 11, 1))
        latest = {"id": 31, "fecha_realizada": dt.date(2026, 11, 1)}
        _response, _exec, set_plan = self.patch_revision({"fecha_realizada": "2026-05-02"}, rev, [latest, latest])
        set_plan.assert_not_called()

    def test_no_pisa_la_ultima_revision_cargada_a_mano_en_el_plan(self, _roles, _audit):
        rev = self.rev(fecha_realizada=dt.date(2026, 6, 1), ultima_revision_fecha=dt.date(2026, 8, 1))
        _response, _exec, set_plan = self.patch_revision(
            {"fecha_realizada": "2026-06-02"}, rev,
            [{"id": 30, "fecha_realizada": dt.date(2026, 6, 1)}, {"id": 30, "fecha_realizada": dt.date(2026, 6, 2)}],
        )
        set_plan.assert_not_called()

    def test_corregir_solo_el_resumen_no_toca_el_plan(self, _roles, _audit):
        rev = self.rev()
        latest = {"id": 30, "fecha_realizada": dt.date(2026, 11, 1)}
        _response, exec_void, set_plan = self.patch_revision({"resumen": "  Revisado  "}, rev, [latest, latest])
        self.assertEqual(exec_void.call_args.args[1][1], "Revisado")
        set_plan.assert_not_called()

    def test_una_cerrada_no_admite_fecha_vacia(self, _roles, _audit):
        with self.assertRaises(ValidationError):
            self.patch_revision({"fecha_realizada": ""}, self.rev(), [None, None])

    def test_la_revision_de_un_equipo_cerrada_no_se_corrige(self, _roles, _audit):
        response, exec_void, _set_plan = self.patch_revision({"resumen": "x"}, self.rev(scope_type="device"), [None])
        self.assertEqual(response.status_code, 409)
        exec_void.assert_not_called()

    def test_cerrar_una_visita_mas_vieja_no_hace_retroceder_el_plan(self, _roles, _audit):
        rev = self.rev(estado="borrador", fecha_realizada=None, ultima_revision_fecha=dt.date(2026, 10, 15))
        for latest, expected in (({"id": 31}, False), ({"id": 30}, False)):
            with (
                patch("service.views.preventivos_views._fetch_revision", return_value=rev),
                patch("service.views.preventivos_views._latest_closed_revision", return_value=latest),
                patch("service.views.preventivos_views._fetch_revision_items", return_value=[]),
                patch("service.views.preventivos_views._fetch_active_plan", return_value=None),
                patch("service.views.preventivos_views.exec_void"),
                patch("service.views.preventivos_views._set_plan_last_revision") as set_plan,
            ):
                PreventivoRevisionCerrarView.post.__wrapped__(
                    PreventivoRevisionCerrarView(), self.request({"fecha_realizada": "2026-09-01"}), revision_id=30,
                )
            self.assertEqual(set_plan.called, expected, latest)

    def test_cerrar_la_visita_mas_reciente_mueve_el_plan(self, _roles, _audit):
        rev = self.rev(estado="borrador", fecha_realizada=None, ultima_revision_fecha=dt.date(2026, 10, 15))
        with (
            patch("service.views.preventivos_views._fetch_revision", return_value=rev),
            patch("service.views.preventivos_views._latest_closed_revision", return_value={"id": 30}),
            patch("service.views.preventivos_views._fetch_revision_items", return_value=[]),
            patch("service.views.preventivos_views._fetch_active_plan", return_value=None),
            patch("service.views.preventivos_views.exec_void"),
            patch("service.views.preventivos_views._set_plan_last_revision") as set_plan,
        ):
            PreventivoRevisionCerrarView.post.__wrapped__(
                PreventivoRevisionCerrarView(), self.request({"fecha_realizada": "2026-11-02"}), revision_id=30,
            )
        set_plan.assert_called_once_with(rev, dt.date(2026, 11, 2), 5)

    def test_no_se_agrega_dos_veces_el_mismo_equipo(self, _roles, _audit):
        with (
            patch("service.views.preventivos_views._fetch_revision", return_value=self.rev()),
            patch("service.views.preventivos_views.q", return_value={"?column?": 1}),
            patch("service.views.preventivos_views.exec_returning") as insert,
        ):
            response = PreventivoRevisionItemsView.post.__wrapped__(PreventivoRevisionItemsView(), self.request({"device_id": 4}), revision_id=30)
        self.assertEqual(response.status_code, 409)
        insert.assert_not_called()


class PreventivoSiembraRevisionTests(SimpleTestCase):
    @patch("service.views.preventivos_views._institution_devices")
    @patch("service.views.preventivos_views.exec_void")
    @patch("service.views.preventivos_views.q")
    def test_la_revision_nueva_arranca_sin_revisar_y_respeta_los_excluidos(self, query, exec_void, devices):
        query.side_effect = [
            [{"device_id": 1, "equipo_snapshot": "Monitor", "serie_snapshot": "A1", "interno_snapshot": "", "ubicacion_detalle": " UTI "}],
            [{"device_id": 3}],
        ]
        devices.return_value = [
            {"id": 1, "numero_serie": "A1", "numero_interno": "", "tipo_equipo": "Monitor", "marca": "", "modelo": "", "variante": ""},
            {"id": 2, "numero_serie": "B2", "numero_interno": "", "tipo_equipo": "Bomba", "marca": "", "modelo": "", "variante": ""},
            {"id": 3, "numero_serie": "C3", "numero_interno": "", "tipo_equipo": "Oxímetro", "marca": "", "modelo": "", "variante": ""},
        ]
        _seed_customer_revision_items(revision_id=40, customer_id=7, plan_id=9, last_closed_revision_id=39)
        inserts = [call.args for call in exec_void.call_args_list]
        self.assertEqual([params[2] for _sql, params in inserts], [1, 2])
        heredado_sql, heredado = inserts[0]
        self.assertIn("'pendiente', NULL, %s, false, NULL, NULL, true", heredado_sql)
        self.assertEqual(heredado[-1], "UTI")
        self.assertEqual(query.call_args_list[1].args[1], [9])



class PreventivoLiveItemPresentationTests(SimpleTestCase):
    def test_present_revision_item_refleja_numero_serie_vivo_del_equipo(self):
        # Caso Philips Respironics CA-300 MG 3797: la revisión se creó cuando el equipo
        # no tenía N/S (serie_snapshot vacía). Cuando luego se le carga el N/S en la ficha,
        # la presentación debe reflejar el N/S vivo sin requerir recrear la revisión.
        raw_row = {
            "id": 20,
            "revision_id": 9,
            "device_id": 18381,
            "equipo_snapshot": "Philips Respironics | CA-300",
            "serie_snapshot": None,
            "interno_snapshot": "MG 3797",
            "estado_item": "pendiente",
            "dev_id": 18381,
            "dev_numero_serie": "10023489",
            "dev_numero_interno": "MG 3797",
            "dev_tipo_equipo": "Concentrador de oxígeno",
            "dev_marca": "Philips Respironics",
            "dev_modelo": "CA-300",
            "dev_variante": "",
        }
        presented = _present_revision_item(raw_row)
        self.assertEqual(presented["serie_snapshot"], "10023489")
        self.assertEqual(presented["interno_snapshot"], "MG 3797")
        self.assertIn("Philips Respironics", presented["equipo_snapshot"])
        self.assertNotIn("dev_id", presented)

    def test_present_revision_item_mantiene_snapshot_para_items_a_mano(self):
        manual_row = {
            "id": 21,
            "revision_id": 9,
            "device_id": None,
            "equipo_snapshot": "Flujómetro de pared",
            "serie_snapshot": "SN-MANUAL-1",
            "interno_snapshot": "",
            "estado_item": "ok",
            "dev_id": None,
            "dev_numero_serie": None,
            "dev_numero_interno": None,
            "dev_tipo_equipo": None,
            "dev_marca": None,
            "dev_modelo": None,
            "dev_variante": None,
        }
        presented = _present_revision_item(manual_row)
        self.assertEqual(presented["equipo_snapshot"], "Flujómetro de pared")
        self.assertEqual(presented["serie_snapshot"], "SN-MANUAL-1")


class PreventivoDeviceHoldersTests(SimpleTestCase):
    @patch("service.views.preventivos_views.q")
    def test_institution_devices_consulta_tenedores_vigentes(self, mock_q):
        mock_q.return_value = [
            {"id": 27470, "numero_serie": "MA23050810004", "numero_interno": "MG 7206", "tipo_equipo": "Monitor", "marca": "Konsung", "modelo": "Aurora 8", "variante": ""},
        ]
        devices = _institution_devices(customer_id=9)
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["numero_serie"], "MA23050810004")
        sql, params = mock_q.call_args.args
        self.assertIn("WITH holders AS", sql)
        self.assertIn("h.customer_id = %s", sql)
        self.assertEqual(params, [9])


class PreventivoDeviceIdentificadoresPatchTests(SimpleTestCase):
    @patch("service.views.devices_views.require_roles")
    @patch("service.views.devices_views._set_audit_user")
    @patch("service.views.devices_views._fetch_device_editable")
    @patch("service.views.devices_views._has_table_column", return_value=False)
    @patch("service.views.devices_views.q")
    @patch("service.views.devices_views.exec_void")
    def test_patch_identificadores_actualiza_snapshots_en_borradores(
        self, mock_exec_void, mock_q, mock_has_col, mock_fetch, mock_audit, mock_roles
    ):
        mock_fetch.side_effect = [
            {"id": 18381, "customer_id": 9, "numero_serie": "", "numero_interno": "MG 3797", "alquilado": False, "alquiler_a": ""},
            {"id": 18381, "customer_id": 9, "numero_serie": "10023489", "numero_interno": "MG 3797", "alquilado": False, "alquiler_a": ""},
        ]
        mock_q.side_effect = [
            {"id": 9},  # customer exists
            [],         # no duplicate NS candidates
        ]
        request = SimpleNamespace(
            data={"numero_serie": "10023489"},
            user=SimpleNamespace(id=1, username="admin"),
        )
        response = DeviceIdentificadoresView.patch.__wrapped__(
            DeviceIdentificadoresView(), request, device_id=18381
        )
        self.assertEqual(response.status_code, 200)
        sql_calls = [call.args[0] for call in mock_exec_void.call_args_list]
        sync_sql = next((sql for sql in sql_calls if "UPDATE preventivo_revision_items" in sql), "")
        self.assertTrue(bool(sync_sql and "r.estado = 'borrador'" in sync_sql), "No se ejecutó la sincronización de snapshots en preventivo_revision_items")
        self.assertNotIn("JOIN preventivo_revisiones r ON r.id = i.revision_id", sync_sql, "No debe usar JOIN lateral contra la tabla de destino en UPDATE")
        self.assertIn("r.id = i.revision_id", sync_sql)


    @patch("service.views.preventivos_views._set_audit_user")
    @patch("service.views.preventivos_views.require_roles")
    @patch("service.views.preventivos_views._fetch_revision")
    @patch("service.views.preventivos_views.q")
    def test_rechaza_agregar_equipo_propiedad_del_cliente_a_institucion(self, mock_q, mock_fetch, _roles, _audit):
        mock_fetch.return_value = {
            "id": 9,
            "estado": "borrador",
            "scope_type": "customer",
            "plan_customer_id": 9,
        }
        # 1) Duplicado check -> None (no está en revisión)
        # 2) Dispositivo no alquilado (propiedad del cliente) -> alquilado=False
        mock_q.side_effect = [
            None,
            {"id": 1234, "alquilado": False, "mg_estado": "activo"},
        ]
        response = PreventivoRevisionItemsView.post.__wrapped__(
            PreventivoRevisionItemsView(),
            SimpleNamespace(data={"device_id": 1234}),
            revision_id=9,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("propiedad del cliente", response.data["detail"])
