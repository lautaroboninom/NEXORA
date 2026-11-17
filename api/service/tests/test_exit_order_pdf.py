from datetime import datetime, timezone as dt_timezone
from unittest.mock import patch

import fitz
from django.test import SimpleTestCase, override_settings

from decimal import Decimal

from reportlab.lib.units import mm

from service.pdf import (
    _exit_order_date_context,
    _exit_order_net_charge,
    _exit_order_observation_blocks,
    _exit_order_observations,
    _layout_observation_columns,
    combine_exit_order_pdfs,
    render_remito_salida_pdf,
)


class ExitOrderPdfContentTests(SimpleTestCase):
    @override_settings(TIME_ZONE="America/Argentina/Buenos_Aires", USE_TZ=True)
    def test_vendido_entregado_usa_fecha_historica_de_venta(self):
        label, value = _exit_order_date_context(
            {
                "ingreso_estado": "vendido_entregado",
                "fecha_venta": datetime(2026, 7, 21, 15, 30, tzinfo=dt_timezone.utc),
                "mg_venta_fecha": datetime(2026, 7, 22, tzinfo=dt_timezone.utc),
            }
        )

        self.assertEqual(label, "Fecha venta")
        self.assertEqual(value, "21/07/26")

    def test_comprobante_distingue_problema_de_trabajos_realizados(self):
        observations = _exit_order_observations(
            {
                "descripcion_problema": "El equipo no concentraba correctamente.",
                "trabajos_realizados": "Se cambió el kit y se verificó la concentración.",
            }
        )

        self.assertIn("Descripción del problema:\nEl equipo no concentraba correctamente.", observations)
        self.assertIn("Trabajos realizados:\nSe cambió el kit", observations)
        self.assertNotIn("Trabajos a realizar", observations)


class ExitOrderNetChargeTests(SimpleTestCase):
    """La caja "Costo neto" es lo que se cobra, no lo que decia el presupuesto."""

    def test_presupuesto_rechazado_cobra_la_revision_aunque_la_resolucion_sea_otra(self):
        # OS 29471: el presupuesto quedo rechazado pero el equipo salio por "No
        # se repara", asi que la resolucion es `no_reparado`. Se cobra la
        # revision, no los $879.046,95 del presupuesto que el cliente rechazo.
        neto = _exit_order_net_charge(
            {
                "resolucion": "no_reparado",
                "quote_estado": "rechazado",
                "subtotal": Decimal("879046.95"),
            },
            {"presupuesto_rechazado_cobro_neto": Decimal("12800.00")},
        )

        self.assertEqual(neto, Decimal("12800.00"))

    def test_resolucion_presupuesto_rechazado_sigue_cobrando_la_revision(self):
        neto = _exit_order_net_charge(
            {
                "resolucion": "presupuesto_rechazado",
                "quote_estado": "rechazado",
                "subtotal": Decimal("879046.95"),
            },
            {"presupuesto_rechazado_cobro_neto": Decimal("12800.00")},
        )

        self.assertEqual(neto, Decimal("12800.00"))

    def test_presupuesto_vigente_cobra_el_presupuesto(self):
        neto = _exit_order_net_charge(
            {
                "resolucion": "reparado",
                "quote_estado": "aprobado",
                "subtotal": Decimal("173970.00"),
            },
            {"presupuesto_rechazado_cobro_neto": Decimal("12800.00")},
        )

        self.assertEqual(neto, Decimal("173970.00"))

    def test_presupuesto_anulado_y_despues_no_aplica_no_cobra_los_items(self):
        # El cliente decidió no reparar y usar los repuestos en otro equipo: se
        # anuló el presupuesto, la copia nueva (con los mismos ítems) pasó a
        # 'no_aplica' al cerrar como "no se repara", y la orden de salida salía
        # con el importe del presupuesto anulado.
        neto = _exit_order_net_charge(
            {
                "resolucion": "no_reparado",
                "quote_estado": "no_aplica",
                "subtotal": Decimal("250000.00"),
            },
            {"presupuesto_rechazado_cobro_neto": None},
        )

        self.assertEqual(neto, Decimal(0))

    def test_sin_cobro_cargado_la_caja_va_en_blanco(self):
        neto = _exit_order_net_charge(
            {
                "resolucion": "no_reparado",
                "quote_estado": "rechazado",
                "subtotal": Decimal("879046.95"),
            },
            {"presupuesto_rechazado_cobro_neto": None},
        )

        self.assertIsNone(neto)


class ExitOrderObservationsLayoutTests(SimpleTestCase):
    """La caja de Observaciones tiene alto fijo y el texto largo libre.

    Se conserva la cobertura del ajuste de texto en cajas de 174 mm de ancho
    por 35,8 mm de alto.
    """

    BOX_W = 174 * mm
    BOX_H = 35.8 * mm
    BASE_SIZE = 7.4
    BASE_LEADING = 3.6 * mm

    def _layout(self, head):
        return _layout_observation_columns(
            _exit_order_observation_blocks(head),
            self.BOX_W,
            self.BOX_H,
            base_size=self.BASE_SIZE,
            base_leading=self.BASE_LEADING,
        )

    @staticmethod
    def _text(columns):
        return "\n".join(line for column in columns for line, _bold, _indent in column)

    def test_os_29575_imprime_los_tres_trabajos_y_no_solo_el_primero(self):
        # A todo el ancho entraban 9 renglones: las 5 viñetas del diagnóstico y
        # un solo trabajo. Los otros dos se perdían sin dejar rastro.
        head = {
            "descripcion_problema": (
                "- NO ENCIENDE SIN ESTAR ENCHUFADO\n"
                "- SOPORTE DE BATERIAS DESPEGADO\n"
                "- OSCILACION EXCESIVA DEL VACUOMETRO\n"
                "- RUIDO AGUDO DEL MOTOR\n"
                "- CIRCUITO NEUMATICO GASTADO"
            ),
            "trabajos_realizados": (
                "- CAMBIO DE FUSIBLE DE BATERIA\n"
                "- DESMONTAJE DE BATERIAS, MOTOR Y PORTABATERIAS PARA LUEGO PEGADO "
                "DE PORTABATERIAS Y NUEVO MONTAJE\n"
                "- CAMBIO DE CIRCUITO NEUMATICO"
            ),
        }

        columns, size, _leading, _width = self._layout(head)
        rendered = self._text(columns)

        self.assertEqual(len(columns), 2)
        self.assertEqual(size, self.BASE_SIZE)
        self.assertIn("CAMBIO DE CIRCUITO NEUMATICO", rendered)
        self.assertIn("CIRCUITO NEUMATICO GASTADO", rendered)
        self.assertFalse(rendered.rstrip().endswith("..."))

    def test_cada_seccion_va_en_su_columna(self):
        columns, _size, _leading, _width = self._layout(
            {
                "descripcion_problema": "No enciende.",
                "trabajos_realizados": "Se cambió la fuente.",
            }
        )

        self.assertEqual(len(columns), 2)
        self.assertIn("Descripción del problema:", self._text([columns[0]]))
        self.assertIn("Trabajos realizados:", self._text([columns[1]]))
        self.assertNotIn("Trabajos realizados:", self._text([columns[0]]))

    def test_una_sola_seccion_usa_todo_el_ancho(self):
        columns, _size, _leading, width = self._layout(
            {"descripcion_problema": "- NO ENCIENDE\n- PIERDE PRESION", "trabajos_realizados": ""}
        )

        self.assertEqual(len(columns), 1)
        self.assertGreater(width, self.BOX_W / 2)

    def test_la_vineta_que_no_entra_sigue_sangrada(self):
        # Sin sangría, la segunda mitad de un trabajo largo arranca pegada al
        # margen y se lee como si fuera otro ítem de la lista.
        columns, _size, _leading, _width = self._layout(
            {
                "descripcion_problema": "- NO ENCIENDE",
                "trabajos_realizados": (
                    "- DESMONTAJE DE BATERIAS, MOTOR Y PORTABATERIAS PARA LUEGO "
                    "PEGADO DE PORTABATERIAS Y NUEVO MONTAJE"
                ),
            }
        )

        sangrados = [
            indent for column in columns for _line, _bold, indent in column if indent > 0
        ]
        self.assertTrue(sangrados)

    def test_texto_desmedido_avisa_que_quedo_cortado(self):
        # Sólo pasa con datos rotos (importaciones viejas que se comieron un CSV),
        # pero el papel tiene que decir que falta texto en vez de mentir.
        head = {
            "descripcion_problema": "\n".join(
                f"- FALLA {i:03d} DETECTADA EN LA REVISION INICIAL COMPLETA DEL EQUIPO"
                for i in range(60)
            ),
            "trabajos_realizados": "- SE REEMPLAZO EL MODULO",
        }

        columns, _size, _leading, _width = self._layout(head)

        self.assertTrue(self._text(columns).rstrip().endswith("..."))

    def test_sin_diagnostico_ni_trabajos_la_caja_queda_con_el_guion(self):
        columns, _size, _leading, _width = self._layout(
            {"descripcion_problema": "", "trabajos_realizados": ""}
        )

        self.assertEqual(self._text(columns).strip(), "-")


class ExitOrderCopiesTests(SimpleTestCase):
    @staticmethod
    def render_order(ingreso_id=29756, context=None, **changes):
        head = {
            "ingreso_id": ingreso_id,
            "quote_id": 1,
            "cliente": "TMD",
            "equipo": "CPAP",
            "marca": "BMC",
            "modelo": "G2 E-20C-H-O",
            "numero_serie": f"E212360{ingreso_id}",
            "numero_interno": "",
            "resolucion": "reparado",
            "quote_estado": "aprobado",
            "fecha_liberacion": datetime(2026, 11, 4, 12, tzinfo=dt_timezone.utc),
            "accesorios": "Tarjeta SD",
            "trabajos_realizados": "- Cambio de placa\n- Cambio de turbina\n- Limpieza interior y exterior",
        }
        head.update(changes)
        with (
            patch("service.pdf._get_data", return_value=(head, [])),
            patch("service.pdf._q", return_value={"subtotal": Decimal("191520.00")}),
            patch("service.pdf._get_empresa_facturar", return_value="SEPID"),
            patch("service.pdf._logo_path_for_company", return_value=None),
            patch("service.pdf.get_rejected_budget_context", return_value=context or {}),
        ):
            return render_remito_salida_pdf(ingreso_id, printed_by="Recepción")[0]

    def test_una_os_imprime_dos_copias_iguales_y_legibles_en_una_hoja(self):
        with fitz.open(stream=self.render_order(), filetype="pdf") as document:
            self.assertEqual(document.page_count, 1)
            page = document[0]
            self.assertAlmostEqual(page.rect.width, 210 * mm, places=2)
            self.assertAlmostEqual(page.rect.height, 297 * mm, places=2)
            text = page.get_text()
            for value in (
                "OS 29756", "CPAP | BMC | G2 E-20C-H-O", "E21236029756",
                "Reparado", "$ 191.520,00", "Cambio de turbina", "TMD", "Tarjeta SD",
            ):
                self.assertIn(value, text)
            for removed in ("ORIGINAL", "DUPLICADO", "Recibido:", "Firma"):
                self.assertNotIn(removed, text)
            top_half = fitz.Rect(0, 0, page.rect.width, page.rect.height / 2)
            lower_half = fitz.Rect(0, page.rect.height / 2, page.rect.width, page.rect.height)
            self.assertEqual(page.get_text(clip=top_half), page.get_text(clip=lower_half))
            self.assertEqual(text.count("OS 29756"), 2)
            self.assertEqual(text.count("E21236029756"), 2)
            self.assertEqual(text.count("$ 191.520,00"), 2)
            spans = [span for block in page.get_text("dict")["blocks"] if "lines" in block
                     for line in block["lines"] for span in line["spans"]]
            self.assertGreaterEqual(next(s["size"] for s in spans if s["text"] == "OS 29756"), 28)
            self.assertGreaterEqual(next(s["size"] for s in spans if s["text"] == "E21236029756"), 18)

    def test_el_numero_interno_se_conserva_aunque_no_haya_serie(self):
        with fitz.open(stream=self.render_order(numero_serie="", numero_interno="MG 1234"),
                       filetype="pdf") as document:
            self.assertIn("MG 1234", document[0].get_text())

    def test_el_cambio_destaca_la_serie_a_entregar_y_conserva_la_recibida(self):
        pdf = self.render_order(resolucion="cambio", serial_cambio="NS-NUEVO-001", numero_interno="MG 0042")
        with fitz.open(stream=pdf, filetype="pdf") as document:
            page = document[0]
            text = page.get_text()
            self.assertIn("N/S A ENTREGAR", text)
            self.assertIn("NS-NUEVO-001", text)
            self.assertIn("E21236029756 | MG 0042", text)
            self.assertIn("queda en SEPID", text)

    def test_el_costo_rechazado_es_el_cobro_de_revision_y_no_el_presupuesto(self):
        for charge, expected in ((Decimal("12800"), "$ 12.800,00"), (None, "A completar")):
            with self.subTest(charge=charge):
                pdf = self.render_order(
                    resolucion="no_reparado", quote_estado="rechazado",
                    context={"presupuesto_rechazado_cobro_neto": charge},
                )
                with fitz.open(stream=pdf, filetype="pdf") as document:
                    text = document[0].get_text()
                    self.assertIn("No reparado", text)
                    self.assertIn(expected, text)
                    self.assertNotIn("191.520,00", text)

    def test_los_lotes_conservan_una_hoja_por_os_con_sus_dos_copias(self):
        documents = [self.render_order(ingreso_id=30001 + index) for index in range(5)]
        for count in range(1, 6):
            with self.subTest(count=count):
                with fitz.open(stream=combine_exit_order_pdfs(documents[:count]), filetype="pdf") as combined:
                    self.assertEqual(combined.page_count, count)
                    for index, page in enumerate(combined):
                        self.assertAlmostEqual(page.rect.width, 210 * mm, places=2)
                        self.assertAlmostEqual(page.rect.height, 297 * mm, places=2)
                        text = page.get_text()
                        self.assertEqual(text.count(f"OS {30001 + index}"), 2)
                        self.assertEqual(text.count("ORDEN DE SALIDA"), 2)
                        for other in range(count):
                            if other != index:
                                self.assertNotIn(f"OS {30001 + other}", text)
                        for half in range(2):
                            y = half * page.rect.height / 2
                            slot = fitz.Rect(0, y, page.rect.width, y + page.rect.height / 2)
                            self.assertEqual(page.get_text(clip=slot).count(f"OS {30001 + index}"), 1)
                        spans = [span for block in page.get_text("dict")["blocks"] if "lines" in block
                                 for line in block["lines"] for span in line["spans"]
                                 if span["text"] == f"OS {30001 + index}"]
                        self.assertEqual(len(spans), 2)
                        for span in spans:
                            self.assertAlmostEqual(span["size"], 30, places=2)
