"""Presupuesto cerrado para la lista y la salida, incluso en garantía.

Regresión de la OS 29868 (19/10/2026): aparecía lista con presupuesto pendiente
por tener garantía de reparación. La garantía debe verificarse; si corresponde,
se emite un presupuesto por $0 y se aprueba antes de liberar.

SimpleTestCase impide acceder a bases de datos. La vista se ejecuta sin su
transacción y con sus dependencias simuladas para comprobar que no escriba.
"""

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from service.release_gate import (
    ESTADOS_SALIDA_YA_EMITIDA,
    devolucion_demo_bloquea_salida,
    presupuesto_bloquea_salida,
    retorno_propio_bloquea_salida,
    sql_presupuesto_bloquea_salida,
    sql_retorno_propio_bloquea_salida,
)
from service.views.reportes_views import RemitoSalidaPdfView


def _without_atomic(method):
    while hasattr(method, "__wrapped__"):
        method = method.__wrapped__
    return method


def _request(**query_params):
    return SimpleNamespace(
        data={},
        user=SimpleNamespace(id=7, nombre="Operador"),
        user_id=7,
        query_params=query_params,
        GET=query_params,
    )


class PresupuestoBloqueaSalidaTests(SimpleTestCase):
    def test_ninguna_resolucion_de_taller_sale_con_presupuesto_sin_cerrar(self):
        for estado in ("reparado", "controlado_sin_defecto", "no_se_repara", "reparar"):
            for presupuesto in (None, "", "pendiente", "presupuestado", "emitido", "anulado", "desconocido"):
                with self.subTest(estado=estado, presupuesto=presupuesto):
                    self.assertTrue(presupuesto_bloquea_salida(estado, presupuesto))

    def test_el_presupuesto_cerrado_habilita_las_resoluciones_de_taller(self):
        for estado in ("reparado", "controlado_sin_defecto", "no_se_repara"):
            for presupuesto in ("aprobado", "rechazado", "no_aplica"):
                with self.subTest(estado=estado, presupuesto=presupuesto):
                    self.assertFalse(presupuesto_bloquea_salida(estado, presupuesto))

    def test_las_ordenes_ya_emitidas_se_pueden_reimprimir(self):
        for estado in sorted(ESTADOS_SALIDA_YA_EMITIDA):
            for presupuesto in (None, "pendiente", "presupuestado", "aprobado"):
                with self.subTest(estado=estado, presupuesto=presupuesto):
                    self.assertFalse(presupuesto_bloquea_salida(estado, presupuesto))

    def test_normaliza_mayusculas_y_espacios(self):
        self.assertTrue(presupuesto_bloquea_salida(" Reparado ", " Pendiente "))
        self.assertFalse(presupuesto_bloquea_salida(" Reparado ", " Aprobado "))
        self.assertFalse(presupuesto_bloquea_salida(" Liberado ", " Pendiente "))

    def test_lista_y_contador_comparten_el_filtro_sin_excepciones(self):
        from unittest.mock import MagicMock
        from service.views.colas_views import _sql_listos_para_liberar
        from service.views.ingresos_views import AprobadosYReparadosView

        cursor = MagicMock()
        with (
            patch("service.views.ingresos_views.connection") as database,
            patch("service.views.ingresos_views._set_audit_user"),
            patch("service.views.ingresos_views._mg_list_select_sql", return_value=""),
            patch("service.views.ingresos_views._swap_list_select_sql", return_value=""),
            patch("service.views.ingresos_views._owner_list_select_sql", return_value=""),
            patch("service.views.ingresos_views._fetchall_dicts", return_value=[]),
            patch("service.views.ingresos_views.attach_active_derivations"),
        ):
            database.cursor.return_value.__enter__.return_value = cursor
            response = AprobadosYReparadosView().get(_request())

        self.assertEqual(response.status_code, 200)
        filtro = "AND NOT " + sql_presupuesto_bloquea_salida("t")
        self.assertIn(filtro, cursor.execute.call_args.args[0])
        self.assertIn(filtro, _sql_listos_para_liberar())
        self.assertNotIn("garantia", filtro)
        self.assertNotIn("numero_interno", filtro)
        filtro_propio = "AND NOT " + sql_retorno_propio_bloquea_salida("t")
        self.assertIn(filtro_propio, cursor.execute.call_args.args[0])
        self.assertIn(filtro_propio, _sql_listos_para_liberar())


class OrdenDeSalidaConPresupuestoSinAprobarTests(SimpleTestCase):
    def test_la_garantia_con_presupuesto_cero_aprobado_supera_el_control(self):
        class ControlSuperado(Exception):
            pass

        with (
            patch("service.views.reportes_views.q", return_value={
                "estado": "reparado", "resolucion": "reparado", "presupuesto_estado": "aprobado",
                "garantia_reparacion": True, "total": 0,
            }),
            patch("service.views.reportes_views._set_audit_user"),
            patch("service.views.reportes_views.require_roles"),
            patch("service.views.reportes_views.get_active_derivation", return_value=None),
            patch("service.views.ingresos_views.ingreso_tiene_cambio_de_equipo", side_effect=ControlSuperado),
        ):
            # Se detiene después del control de presupuesto, antes de cualquier efecto.
            with self.assertRaises(ControlSuperado):
                _without_atomic(RemitoSalidaPdfView.get)(RemitoSalidaPdfView(), _request(), 29868)

    def test_la_garantia_no_libera_sin_cerrar_el_presupuesto_ni_produce_efectos(self):
        # Incluye el caso real de SIED y las otras vías que antes salteaban el control.
        excepciones_anteriores = (
            {"garantia_reparacion": True},
            {"garantia_fabrica": True},
            {"garantia": True},
            {"numero_interno": "MG 1234"},
            {"motivo": "reparación alquiler"},
            # La devolución de demo tiene su propio corte, antes que el presupuesto: ver
            # DevolucionDemoNoSeLiberaTests.
        )
        for estado in ("reparado", "controlado_sin_defecto", "no_se_repara"):
            for presupuesto in (None, "pendiente", "presupuestado", "emitido", "anulado"):
                for extra in excepciones_anteriores:
                    with (
                        self.subTest(estado=estado, presupuesto=presupuesto, extra=extra),
                        patch("service.views.reportes_views.q", return_value={
                            "estado": estado,
                            "resolucion": "reparado",
                            "presupuesto_estado": presupuesto,
                            **extra,
                        }),
                        patch("service.views.reportes_views._set_audit_user"),
                        patch("service.views.reportes_views.require_roles"),
                        patch("service.views.reportes_views.get_active_derivation", return_value=None),
                        patch("service.views.reportes_views.exec_void") as escritura,
                        patch("service.views.reportes_views.render_remito_salida_pdf") as pdf,
                        patch("service.views.reportes_views.enqueue_client_ready_transfer_for_ingreso") as stock,
                        patch("service.views.reportes_views.notify_ingreso_liberado") as aviso,
                    ):
                        response = _without_atomic(RemitoSalidaPdfView.get)(
                            RemitoSalidaPdfView(), _request(), 29868,
                        )
                        self.assertEqual(response.status_code, 409)
                        self.assertEqual(response.data["code"], "presupuesto_sin_aprobar")
                        self.assertIn("presupuesto", response.data["detail"])
                        escritura.assert_not_called()
                        pdf.assert_not_called()
                        stock.assert_not_called()
                        aviso.assert_not_called()

    def test_puede_reimprimir_una_salida_existente_con_presupuesto_pendiente(self):
        with (
            patch("service.views.reportes_views.q", return_value={
                "estado": "liberado", "resolucion": "reparado", "presupuesto_estado": "pendiente",
            }),
            patch("service.views.reportes_views._set_audit_user"),
            patch("service.views.reportes_views.require_roles"),
            patch("service.views.reportes_views.exec_void") as escritura,
            patch("service.views.reportes_views.render_remito_salida_pdf", return_value=(b"%PDF", "salida.pdf")),
        ):
            response = _without_atomic(RemitoSalidaPdfView.get)(
                RemitoSalidaPdfView(), _request(reprint="1"), 29868,
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"%PDF")
        escritura.assert_not_called()


class ControladoSinDefectoParidadTests(SimpleTestCase):
    def test_lote_de_ordenes_de_salida_incluye_reparados_y_controlados_sin_defecto(self):
        from service.views.reportes_views import RemitosSalidaBulkPdfView, _HEADER_EMITIDOS

        rows_by_id = {
            30037: {"estado": "reparado", "resolucion": "reparado", "presupuesto_estado": "aprobado", "ingreso_id": 30037},
            30038: {"estado": "reparado", "resolucion": "reparado", "presupuesto_estado": "aprobado", "ingreso_id": 30038},
            30039: {"estado": "controlado_sin_defecto", "resolucion": "", "presupuesto_estado": "aprobado", "ingreso_id": 30039},
            30040: {"estado": "reparado", "resolucion": "reparado", "presupuesto_estado": "aprobado", "ingreso_id": 30040},
        }

        def fake_q(sql, params=None, one=False):
            ingreso_id = params[0] if params else None
            return dict(rows_by_id[ingreso_id])

        unwrapped_get = _without_atomic(RemitoSalidaPdfView.get)

        with (
            patch.object(RemitoSalidaPdfView, "get", unwrapped_get),
            patch("service.views.reportes_views.q", side_effect=fake_q),
            patch("service.views.reportes_views._set_audit_user"),
            patch("service.views.reportes_views.require_roles"),
            patch("service.views.reportes_views.get_active_derivation", return_value=None),
            patch("service.views.ingresos_views.ingreso_tiene_cambio_de_equipo", return_value=False),
            patch("service.views.reportes_views.exec_void") as escritura,
            patch("service.views.reportes_views.transaction.atomic"),
            patch("service.views.reportes_views.ingreso_targets_rental_stock", return_value=False),
            patch("service.views.reportes_views.ingreso_is_demo_return", return_value=False),
            patch("service.views.reportes_views.enqueue_client_ready_transfer_for_ingreso") as stock,
            patch("service.views.reportes_views.notify_ingreso_liberado") as aviso,
            patch("service.views.reportes_views.resolve_remito_pending_notifications"),
            patch("service.views.reportes_views.ensure_service_release_order_for_ingreso"),
            patch("service.views.reportes_views.notify_service_order_ready_to_bill"),
            patch("service.views.reportes_views.render_remito_salida_pdf", return_value=(b"%PDF-1.4", "salida.pdf")),
            # El lote une los PDF con `combine_exit_order_pdfs`; `_merge_pdf_documents` ya no se usa.
            patch("service.views.reportes_views.combine_exit_order_pdfs", return_value=b"%PDF-MERGED"),
        ):
            req = _request(ids="30037,30038,30039,30040", skip_errors="1")
            response = RemitosSalidaBulkPdfView().get(req)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response[_HEADER_EMITIDOS], "30037,30038,30039,30040")
        self.assertEqual(stock.call_count, 4)
        self.assertEqual(aviso.call_count, 4)
        # Verifica que al controlado_sin_defecto sin resolución explícita se le asigne 'no_se_encontro_falla'
        resolucion_updates = [
            call.args[1]
            for call in escritura.call_args_list
            if "SET resolucion" in call.args[0]
        ]
        self.assertEqual(resolucion_updates, [["no_se_encontro_falla", 30039]])

    def test_aprobar_presupuesto_con_equipo_controlado_sin_defecto_avisa_remito_pendiente(self):
        from service.views.quotes_views import AprobarPresupuestoView

        def fake_q(sql, params=None, one=False):
            if "FROM ingresos" in sql and "FOR UPDATE" in sql:
                return {"estado": "controlado_sin_defecto", "motivo": "reparación", "permite_reparacion": True}
            return {}

        with (
            patch("service.views.quotes_views.require_roles_strict"),
            patch("service.views.quotes_views.user_has_permission", return_value=True),
            patch("service.technical_interventions.available", return_value=False),
            patch("service.views.quotes_views.transaction.atomic"),
            patch("service.views.quotes_views._get_current_quote_row", return_value={"id": 91, "estado": "emitido"}),
            patch("service.views.quotes_views._set_audit_user"),
            patch("service.views.quotes_views.exec_void"),
            patch("service.views.quotes_views._ingresos_has_permite_reparacion_col", return_value=True),
            patch("service.views.quotes_views.q", side_effect=fake_q),
            patch("service.views.quotes_views.enqueue_quote_consumption"),
            patch("service.views.quotes_views.notify_repair_ready_for_remito") as aviso_remito,
            patch("service.views.quotes_views.render_quote_pdf", return_value=("quote.pdf", b"%PDF")),
            patch("service.views.quotes_views.notify_quote_mg_approved"),
            patch("service.views.quotes_views._clear_transaction_rollback"),
            patch("service.views.quotes_views._quote_response", return_value=SimpleNamespace(status_code=200)),
        ):
            resp = AprobarPresupuestoView().post(_request(), 30039)

        self.assertEqual(resp.status_code, 200)
        aviso_remito.assert_called_once()
        self.assertEqual(aviso_remito.call_args.args[0], 30039)

    def test_marcar_controlado_sin_defecto_con_presupuesto_aprobado_avisa_remito_pendiente(self):
        from service.views.ingresos_views import MarcarControladoSinDefectoView

        def fake_q(sql, params=None, one=False):
            if "presupuesto_estado" in sql:
                return {"estado": "diagnosticado", "presupuesto_estado": "aprobado"}
            return {"asignado_a": 7, "motivo": "reparación", "permite_reparacion": True}

        with (
            patch("service.views.ingresos_views.require_roles"),
            patch("service.technical_interventions.available", return_value=False),
            patch("service.views.ingresos_views._ingresos_has_permite_reparacion_col", return_value=True),
            patch("service.views.ingresos_views._rol", return_value="jefe"),
            patch("service.views.ingresos_views.q", side_effect=fake_q),
            patch("service.views.ingresos_views._set_audit_user"),
            patch("service.views.ingresos_views._fetch_ingreso_device_mg_context", return_value={"es_propietario_mg": False}),
            patch("service.views.ingresos_views.exec_void"),
            patch("service.views.ingresos_views.registrar_ingreso_event"),
            patch("service.views.ingresos_views.move_ingreso_to_rental_shelf", return_value={"applies": False}),
            patch("service.views.ingresos_views.ingreso_is_demo_return", return_value=False),
            patch("service.views.ingresos_views.notify_repair_ready_for_remito") as aviso_remito,
            patch("service.views.ingresos_views._presupuesto_estado_actual_txt", return_value="aprobado"),
        ):
            resp = MarcarControladoSinDefectoView().post(_request(), 30039)

        self.assertEqual(resp.status_code, 200)
        aviso_remito.assert_called_once()
        self.assertEqual(aviso_remito.call_args.args[0], 30039)

    def test_marcar_controlado_sin_defecto_respeta_bloqueo_de_cotizacion_igual_que_reparado(self):
        from rest_framework.exceptions import ValidationError
        from service.views.ingresos_views import MarcarControladoSinDefectoView

        with (
            patch("service.views.ingresos_views.require_roles"),
            patch("service.views.ingresos_views._ingresos_has_permite_reparacion_col", return_value=True),
            patch("service.views.ingresos_views._rol", return_value="jefe"),
            patch("service.views.ingresos_views.q", return_value={"motivo": "cotización de equipo", "permite_reparacion": False}),
        ):
            with self.assertRaises(ValidationError):
                MarcarControladoSinDefectoView().post(_request(), 30039)


class DevolucionDemoNoSeLiberaTests(SimpleTestCase):
    """OS 29918 (17/11/2026): la devolución de una demo es nuestra y vuelve a VAL.

    Liberarla emitía una orden de entrega con RSS a nombre del cliente que la devolvió y
    avisaba a Cobranzas para facturar.
    """

    def test_la_regla_bloquea_la_demo_salvo_vendida(self):
        for motivo in ("devolución demo", "Devolucion Demo", " devolución demo "):
            for estado in ("reparado", "controlado_sin_defecto", "no_se_repara", "liberado"):
                with self.subTest(motivo=motivo, estado=estado):
                    self.assertTrue(devolucion_demo_bloquea_salida(estado, motivo))
            for estado in ("vendido_pendiente_entrega", "vendido_entregado"):
                with self.subTest(motivo=motivo, estado=estado):
                    self.assertFalse(devolucion_demo_bloquea_salida(estado, motivo))
        for motivo in (None, "", "reparación", "reparación alquiler", "devolución alquiler"):
            with self.subTest(motivo=motivo):
                self.assertFalse(devolucion_demo_bloquea_salida("controlado_sin_defecto", motivo))

    def test_rdn_sin_motivo_demo_tambien_es_propio_hasta_la_venta(self):
        for remito in ("RDN R 00004-00005400", " rdn 00007-747 ", "RDN"):
            self.assertTrue(retorno_propio_bloquea_salida("reparado", "reparación", remito))
            self.assertFalse(retorno_propio_bloquea_salida("vendido_pendiente_entrega", "reparación", remito))
        for remito in (None, "", "RDA R 00004-00005400", "RIS R 00004-00005400", "RDNX"):
            self.assertFalse(retorno_propio_bloquea_salida("reparado", "reparación", remito))

    def test_rdn_no_se_libera_aunque_el_presupuesto_este_cerrado(self):
        with (
            patch("service.views.reportes_views.q", return_value={
                "estado": "reparado", "presupuesto_estado": "aprobado",
                "motivo": "reparación", "remito_ingreso": "RDN R 00004-00005400",
            }),
            patch("service.views.reportes_views._set_audit_user"),
            patch("service.views.reportes_views.require_roles"),
            patch("service.views.reportes_views.get_active_derivation", return_value=None),
            patch("service.views.reportes_views.exec_void") as escritura,
            patch("service.views.reportes_views.render_remito_salida_pdf") as pdf,
            patch("service.views.reportes_views.ensure_service_release_order_for_ingreso") as orden,
        ):
            response = _without_atomic(RemitoSalidaPdfView.get)(RemitoSalidaPdfView(), _request(), 29917)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "equipo_propio")
        escritura.assert_not_called()
        pdf.assert_not_called()
        orden.assert_not_called()

    def test_reparado_demo_conserva_el_presupuesto_pendiente_y_encola_val(self):
        from service.views.ingresos_views import MarcarReparadoView

        def fake_q(sql, params=None, one=False):
            if "presupuesto_estado" in sql:
                return {"estado": "diagnosticado", "presupuesto_estado": "pendiente"}
            return {"asignado_a": 7, "motivo": "devolución demo", "permite_reparacion": True}

        with (
            patch("service.views.ingresos_views.require_roles"),
            patch("service.views.ingresos_views._ingresos_has_permite_reparacion_col", return_value=True),
            patch("service.views.ingresos_views._rol", return_value="jefe"),
            patch("service.views.ingresos_views.q", side_effect=fake_q),
            patch("service.views.ingresos_views._set_audit_user"),
            patch("service.views.ingresos_views.exec_void") as escritura,
            patch("service.views.ingresos_views.registrar_ingreso_event"),
            patch("service.views.ingresos_views.move_ingreso_to_rental_shelf", return_value={"applies": False}),
            patch("service.views.ingresos_views.ingreso_is_demo_return", return_value=True),
            patch("service.views.ingresos_views.enqueue_demo_ready_transfer_for_ingreso") as traslado,
            patch("service.views.ingresos_views.marcar_quote_no_aplica") as no_aplica,
            patch("service.views.ingresos_views.transaction.atomic"),
            patch("service.views.ingresos_views.notify_movivac_reparado"),
        ):
            response = MarcarReparadoView().post(_request(), 29917)
        self.assertEqual(response.status_code, 200)
        traslado.assert_called_once_with(29917, actor_user_id=7)
        no_aplica.assert_not_called()
        self.assertFalse(any("presupuesto_estado=" in call.args[0] for call in escritura.call_args_list))

    def test_la_orden_de_salida_rechaza_la_demo_sin_efectos(self):
        # También con el presupuesto pendiente: el motivo es la demo, no el presupuesto.
        for estado in ("reparado", "controlado_sin_defecto", "no_se_repara"):
            for presupuesto in ("no_aplica", "aprobado", "pendiente", None):
                with (
                    self.subTest(estado=estado, presupuesto=presupuesto),
                    patch("service.views.reportes_views.q", return_value={
                        "estado": estado,
                        "resolucion": "no_se_encontro_falla",
                        "presupuesto_estado": presupuesto,
                        "motivo": "devolución demo",
                    }),
                    patch("service.views.reportes_views._set_audit_user"),
                    patch("service.views.reportes_views.require_roles"),
                    patch("service.views.reportes_views.get_active_derivation", return_value=None),
                    patch("service.views.reportes_views.exec_void") as escritura,
                    patch("service.views.reportes_views.render_remito_salida_pdf") as pdf,
                    patch("service.views.reportes_views.enqueue_client_ready_transfer_for_ingreso") as stock_cliente,
                    patch("service.views.reportes_views.enqueue_demo_ready_transfer_for_ingreso") as stock_demo,
                    patch("service.views.reportes_views.notify_ingreso_liberado") as aviso,
                    patch("service.views.reportes_views.ensure_service_release_order_for_ingreso") as orden_rss,
                    patch("service.views.reportes_views.notify_service_order_ready_to_bill") as aviso_facturar,
                ):
                    response = _without_atomic(RemitoSalidaPdfView.get)(
                        RemitoSalidaPdfView(), _request(), 29918,
                    )
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(response.data["code"], "devolucion_demo")
                    self.assertIn("no se libera", response.data["detail"])
                    escritura.assert_not_called()
                    pdf.assert_not_called()
                    stock_cliente.assert_not_called()
                    stock_demo.assert_not_called()
                    aviso.assert_not_called()
                    orden_rss.assert_not_called()
                    aviso_facturar.assert_not_called()

    def test_la_demo_vendida_pasa_el_corte(self):
        class ControlSuperado(Exception):
            pass

        with (
            patch("service.views.reportes_views.q", return_value={
                "estado": "vendido_pendiente_entrega",
                "resolucion": "no_se_encontro_falla",
                "presupuesto_estado": "no_aplica",
                "motivo": "devolución demo",
            }),
            patch("service.views.reportes_views._set_audit_user"),
            patch("service.views.reportes_views.require_roles"),
            patch("service.views.reportes_views.get_active_derivation", return_value=None),
            patch("service.views.ingresos_views.ingreso_tiene_cambio_de_equipo", side_effect=ControlSuperado),
        ):
            with self.assertRaises(ControlSuperado):
                _without_atomic(RemitoSalidaPdfView.get)(RemitoSalidaPdfView(), _request(), 29918)

    def test_la_reimpresion_no_cambia(self):
        with (
            patch("service.views.reportes_views.q", return_value={
                "estado": "liberado", "resolucion": "no_se_encontro_falla",
                "presupuesto_estado": "no_aplica", "motivo": "devolución demo",
            }),
            patch("service.views.reportes_views._set_audit_user"),
            patch("service.views.reportes_views.require_roles"),
            patch("service.views.reportes_views.exec_void") as escritura,
            patch("service.views.reportes_views.render_remito_salida_pdf", return_value=(b"%PDF", "salida.pdf")),
        ):
            response = _without_atomic(RemitoSalidaPdfView.get)(
                RemitoSalidaPdfView(), _request(reprint="1"), 29918,
            )
        self.assertEqual(response.status_code, 200)
        escritura.assert_not_called()

    def _marcar_controlado(self, *, es_demo, remito_ingreso=None):
        from service.views.ingresos_views import MarcarControladoSinDefectoView

        def fake_q(sql, params=None, one=False):
            if "presupuesto_estado" in sql:
                return {"estado": "diagnosticado", "presupuesto_estado": "pendiente"}
            return {"asignado_a": 7, "motivo": "devolución demo" if es_demo else "reparación", "permite_reparacion": True, "remito_ingreso": remito_ingreso}

        with (
            patch("service.views.ingresos_views.require_roles"),
            patch("service.technical_interventions.available", return_value=False),
            patch("service.views.ingresos_views._ingresos_has_permite_reparacion_col", return_value=True),
            patch("service.views.ingresos_views._rol", return_value="jefe"),
            patch("service.views.ingresos_views.q", side_effect=fake_q),
            patch("service.views.ingresos_views._set_audit_user"),
            # Sin número MG ni dueño MG: como la OS 29918.
            patch("service.views.ingresos_views._fetch_ingreso_device_mg_context", return_value={"es_propietario_mg": False}),
            patch("service.views.ingresos_views.marcar_quote_no_aplica", return_value=True) as no_aplica,
            patch("service.views.ingresos_views.exec_void") as escritura,
            patch("service.views.ingresos_views.registrar_ingreso_event"),
            patch("service.views.ingresos_views.move_ingreso_to_rental_shelf", return_value={"applies": False}),
            patch("service.views.ingresos_views.ingreso_is_demo_return", return_value=es_demo),
            patch("service.views.ingresos_views.enqueue_demo_ready_transfer_for_ingreso"),
            patch("service.views.ingresos_views.notify_repair_ready_for_remito"),
            patch("service.views.ingresos_views._presupuesto_estado_actual_txt", return_value="pendiente"),
        ):
            resp = MarcarControladoSinDefectoView().post(_request(), 29918)
        updates = [call.args[0] for call in escritura.call_args_list if "UPDATE ingresos SET" in call.args[0]]
        return resp, no_aplica, updates

    def test_controlado_sin_defecto_pasa_la_demo_a_no_aplica(self):
        resp, no_aplica, updates = self._marcar_controlado(es_demo=True)
        self.assertEqual(resp.status_code, 200)
        no_aplica.assert_called_once_with(29918)
        self.assertTrue(any("presupuesto_estado='no_aplica'" in sql for sql in updates), updates)

    def test_controlado_sin_defecto_no_toca_el_presupuesto_del_cliente(self):
        resp, no_aplica, updates = self._marcar_controlado(es_demo=False)
        self.assertEqual(resp.status_code, 200)
        no_aplica.assert_not_called()
        self.assertFalse(any("presupuesto_estado" in sql for sql in updates), updates)

    def test_controlado_rdn_sin_numero_mg_tampoco_necesita_presupuesto(self):
        resp, no_aplica, updates = self._marcar_controlado(es_demo=False, remito_ingreso="RDN R 00004-00005400")
        self.assertEqual(resp.status_code, 200)
        no_aplica.assert_called_once_with(29918)
        self.assertTrue(any("presupuesto_estado='no_aplica'" in sql for sql in updates))


