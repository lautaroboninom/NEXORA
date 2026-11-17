"""Regresiones de unificación con SQL simulado y sin conexiones de base de datos."""

from copy import deepcopy
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.parsers import JSONParser
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from service.views.devices_views import DevicesMergeView


class DevicesMergeIdentityTest(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.target = {
            "id": 17095,
            "numero_serie": "M15B11090004",
            "numero_interno": "MG 3358",
            "tipo_equipo": "Monitor multiparamétrico",
        }
        self.source = {
            "id": 29368,
            "numero_serie": "M15B11090004",
            "numero_interno": None,
            "tipo_equipo": "Monitor multiparametrico",
        }

    def _merge(
        self, *, target=None, source=None, candidates=None, references=(), plans=None, job_conflict=None,
        payload=None, write_effect=None,
    ):
        target = deepcopy(target or self.target)
        source = deepcopy(source or self.source)
        queries = []

        def fake_q(sql, params=None, one=False):
            statement = " ".join(str(sql).split())
            queries.append((statement, params))
            if "WHERE d.id IN (%s, %s)" in statement:
                self.assertFalse(one)
                self.assertIn("LEFT JOIN models m ON m.id=d.model_id", statement)
                self.assertIn("NULLIF(TRIM(m.tipo_equipo),'')", statement)
                self.assertIn("ORDER BY d.id FOR UPDATE OF d", statement)
                return [target, source]
            if "REPLACE(REPLACE(UPPER(d.numero_serie)" in statement:
                self.assertFalse(one)
                self.assertIn("NULLIF(TRIM(m.tipo_equipo),'')", statement)
                return candidates or []
            if "FROM preventivo_planes" in statement:
                return plans or []
            if "FROM bejerman_sync_jobs s" in statement:
                return job_conflict
            if "numero_interno" in statement and " ~* " in statement:
                return None
            raise AssertionError(f"Consulta inesperada: {statement}")

        request = Request(
            self.factory.post("/api/devices/merge/", {
                "target_id": target["id"],
                "source_id": source["id"],
                **({"numero_serie": "M15B11090004"} if payload is None else payload),
            }, format="json"),
            parsers=[JSONParser()],
        )
        request.user = type("Usuario", (), {"id": 1})()
        with (
            patch("service.views.devices_views.require_roles"),
            patch("service.views.devices_views._set_audit_user"),
            patch(
                "service.views.devices_views._has_table_column",
                side_effect=lambda table, column, **kwargs: (table, column) in references,
            ),
            patch("service.views.devices_views.q", side_effect=fake_q),
            patch("service.views.devices_views.exec_void", side_effect=write_effect) as write,
            patch("service.views.devices_views.transaction.set_rollback") as rollback,
        ):
            # Se evita el decorador transaccional: estas pruebas no abren conexiones.
            view = DevicesMergeView()
            response = type(view).post.__wrapped__(view, request)
        self.rollback = rollback
        return response, queries, write

    def test_tildes_mayusculas_y_espacios_no_impiden_unificar(self):
        source = {**self.source, "tipo_equipo": "  MONITOR   MULTIPARAMETRICO  "}
        response, _, write = self._merge(source=source)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["ok"])
        self.assertEqual(response.data["applied_numero_interno"], "MG 3358")
        self.assertIn(
            ("UPDATE ingresos SET device_id=%s WHERE device_id=%s", [17095, 29368]),
            [call.args for call in write.call_args_list],
        )

    def test_tipos_realmente_distintos_siguen_bloqueados(self):
        target = {**self.target, "tipo_equipo": "CPAP"}
        source = {**self.source, "tipo_equipo": "Calentador humidificador"}
        response, queries, write = self._merge(target=target, source=source)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "TIPO_MISMATCH")
        self.assertEqual(len(queries), 1)
        write.assert_not_called()

    def test_tercer_equipo_con_tipo_equivalente_impide_unificar(self):
        response, queries, write = self._merge(candidates=[
            {"id": 31000, "tipo_equipo": "Desfibrilador"},
            {"id": 31001, "tipo_equipo": " MONITOR   MULTIPARAMETRICO "},
        ])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "NS_DUPLICATE")
        self.assertEqual(response.data["conflict_device_id"], 31001)
        self.assertEqual(queries[-1][1], ["M15B11090004", 17095, 29368])
        write.assert_not_called()

    def test_tercer_equipo_de_otro_tipo_puede_compartir_serie(self):
        response, _, write = self._merge(candidates=[
            {"id": 31000, "tipo_equipo": "Calentador humidificador"},
        ])
        self.assertEqual(response.status_code, 200)
        write.assert_called()

    def test_tipo_solo_en_fuente_se_conserva_en_destino(self):
        response, _, write = self._merge(target={**self.target, "tipo_equipo": ""})
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            ("UPDATE devices SET tipo_equipo = %s WHERE id=%s", ["Monitor multiparametrico", 17095]),
            [call.args for call in write.call_args_list],
        )

    def test_unificar_preserva_documentos_y_revisiones_antes_de_eliminar_fuente(self):
        references = [
            ("ingresos", "device_cambio_id"),
            ("bejerman_sync_jobs", "device_id"),
            ("device_mg_events", "device_id"),
            ("delivery_orders", "device_id"),
            ("delivery_order_items", "device_id"),
            ("delivery_order_item_partidas", "device_id"),
            ("preventivo_planes", "device_id"),
            ("preventivo_revision_items", "device_id"),
        ]
        response, _, write = self._merge(
            references=references, plans=[{"id": 8, "device_id": self.source["id"], "activa": True}],
        )
        self.assertEqual(response.status_code, 200)
        writes = [call.args for call in write.call_args_list]
        deletion = ("DELETE FROM devices WHERE id=%s", [self.source["id"]])
        for table, column in references:
            update = (f"UPDATE {table} SET {column}=%s WHERE {column}=%s", [17095, 29368])
            self.assertIn(update, writes)
            self.assertLess(writes.index(update), writes.index(deletion))

    def test_planes_activos_en_ambas_fichas_bloquean_antes_de_cualquier_cambio(self):
        response, _, write = self._merge(
            references=[("preventivo_planes", "device_id")],
            plans=[
                {"id": 8, "device_id": 17095, "activa": True},
                {"id": 9, "device_id": 29368, "activa": True},
            ],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "PREVENTIVO_PLAN_CONFLICT")
        self.assertEqual(response.data["target_plan_ids"], [8])
        self.assertEqual(response.data["source_plan_ids"], [9])
        write.assert_not_called()

    def test_planes_historicos_en_ambas_fichas_se_conservan_sin_bloquear(self):
        response, _, write = self._merge(
            references=[("preventivo_planes", "device_id")],
            plans=[
                {"id": 8, "device_id": 17095, "activa": True},
                {"id": 9, "device_id": 29368, "activa": False},
            ],
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            ("UPDATE preventivo_planes SET device_id=%s WHERE device_id=%s", [17095, 29368]),
            [call.args for call in write.call_args_list],
        )

    def test_sincronizaciones_incompatibles_bloquean_antes_de_cualquier_cambio(self):
        response, _, write = self._merge(
            references=[("bejerman_sync_jobs", "device_id")],
            job_conflict={"target_job_id": 1, "source_job_id": 2, "sync_type": "alta_propio"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "BEJERMAN_JOB_CONFLICT")
        self.assertEqual(response.data["source_job_id"], 2)
        write.assert_not_called()

    def test_heredar_tipo_sin_nueva_serie_libera_fuente_antes_de_asignarlo(self):
        response, queries, write = self._merge(
            target={**self.target, "tipo_equipo": ""}, payload={},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(queries[1][1], ["M15B11090004", 17095, 29368])
        writes = [call.args for call in write.call_args_list]
        self.assertLess(
            writes.index(("UPDATE devices SET numero_serie = NULL WHERE id=%s", [29368])),
            writes.index(("UPDATE devices SET tipo_equipo = %s WHERE id=%s", ["Monitor multiparametrico", 17095])),
        )

    def test_error_al_mover_mg_marca_rollback_de_toda_la_unificacion(self):
        def fail_target_mg(sql, params):
            if sql == "UPDATE devices SET numero_interno = %s WHERE id=%s":
                raise RuntimeError("Asignación rechazada")

        response, _, write = self._merge(
            target={**self.target, "numero_interno": None},
            source={**self.source, "numero_interno": "MG 3358"},
            payload={"numero_interno": "MG 3358"}, write_effect=fail_target_mg,
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "MG_UNIQUE_CONSTRAINT")
        self.rollback.assert_called_once_with(True)
        self.assertNotIn(
            ("DELETE FROM devices WHERE id=%s", [29368]),
            [call.args for call in write.call_args_list],
        )

    def test_serie_enviada_vacia_se_borra_si_queda_mg(self):
        response, queries, write = self._merge(payload={"numero_serie": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["applied_numero_serie"], "")
        self.assertEqual(response.data["applied_numero_interno"], "MG 3358")
        self.assertEqual(len(queries), 1)
        self.assertIn(
            ("UPDATE devices SET numero_serie = NULLIF(%s,'') WHERE id=%s", ["", 17095]),
            [call.args for call in write.call_args_list],
        )

    def test_serie_omitida_conserva_destino_y_permite_mg_vacio(self):
        response, queries, write = self._merge(
            target={**self.target, "numero_interno": None}, payload={},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["applied_numero_serie"], self.target["numero_serie"])
        self.assertIsNone(response.data["applied_numero_interno"])
        self.assertEqual(queries[1][1], [self.target["numero_serie"], 17095, 29368])
        self.assertFalse(any(
            call.args[0].startswith("UPDATE devices SET numero_serie") and call.args[1][-1] == 17095
            for call in write.call_args_list
        ))

    def test_borrar_serie_y_mg_se_rechaza_sin_modificar_fichas(self):
        response, queries, write = self._merge(payload={"numero_serie": "", "numero_interno": ""})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Se requiere N/S o número interno", response.data["detail"])
        self.assertEqual(len(queries), 1)
        write.assert_not_called()

    def test_serie_omitida_valida_duplicados_con_serie_destino(self):
        response, queries, write = self._merge(
            payload={}, candidates=[{"id": 31001, "tipo_equipo": "Monitor multiparametrico"}],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["conflict_type"], "NS_DUPLICATE")
        self.assertEqual(queries[1][1], [self.target["numero_serie"], 17095, 29368])
        write.assert_not_called()

