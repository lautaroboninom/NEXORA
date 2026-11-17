"""Aviso patrimonial del alta de equipos propios: el correo para patrimonio y la planilla adjunta.

Módulo sin Django (`service.alta_propios_aviso`): estos tests corren con la suite o con Python
pelado, poniendo un `django.test` falso cuyo `SimpleTestCase` sea `unittest.TestCase`.
"""
from io import BytesIO

from django.test import SimpleTestCase

from service.alta_propios_aviso import (
    asunto,
    cuerpo_html,
    cuerpo_texto,
    lleva_planilla,
    nombre_planilla,
    planilla_xlsx,
)


def _alta(*equipos, **cambios):
    alta = {
        "empresa": "MG BIO",
        "empresa_key": "MGBIO",
        "articulo": "1104011",
        "articulo_descripcion": "BPAP BMC G3 B30VT",
        "tipo_equipo": "BPAP",
        "marca": "BMC",
        "modelo": "G3 B30VT",
        "variante": "",
        "origen": "VAL",
        "destino": "STL",
        "ubicacion": "Estantería de Alquiler",
        "lote_id": 12,
        "lote": "NEXORA-LOTE-12",
        "fecha": "2026-10-21 10:30",
        "registrado_por": "Lautaro (lautaro@sepid.com.ar)",
        "url_equipos": "https://nexora.example/equipos",
        "equipos": list(equipos),
    }
    alta.update(cambios)
    return alta


def _equipo(device_id, serie, mg, accion="transferir"):
    return {"device_id": device_id, "numero_serie": serie, "numero_interno": mg, "accion": accion, "articulo": "1104011"}


DOS = (_equipo(101, "00B3CBE407054", "MG 7981"), _equipo(102, "B3CBE407055", "MG 7982", "ya_en_destino"))


class AsuntoTests(SimpleTestCase):
    def test_un_equipo_se_nombra_por_su_mg(self):
        self.assertEqual(
            asunto(_alta(_equipo(101, "B3CBE407054", "MG 7981"))),
            "Notificación de alta de equipo propio - MG 7981 - MG BIO",
        )

    def test_varios_equipos_dicen_cuantos_y_de_que_modelo(self):
        self.assertEqual(asunto(_alta(*DOS)), "Notificación de alta de 2 equipos propios - MG BIO - BMC G3 B30VT")


class CuerpoTests(SimpleTestCase):
    def test_el_texto_trae_el_detalle_y_las_columnas_separadas_por_tab(self):
        texto = cuerpo_texto(_alta(*DOS), pie="Pie legal")
        self.assertIn("Se dieron de alta 2 equipos propios en NEXORA.", texto)
        self.assertIn("- Empresa: MG BIO", texto)
        self.assertIn("- Artículo de Bejerman: 1104011 - BPAP BMC G3 B30VT", texto)
        self.assertIn("- Stock: pasa de VAL a STL en Bejerman (lote NEXORA-LOTE-12)", texto)
        self.assertIn("N/S\tMG\n00B3CBE407054\tMG 7981\nB3CBE407055\tMG 7982", texto)
        self.assertIn("alta-equipos-propios-mgbio-20261021-lote-12.xlsx", texto)
        self.assertTrue(texto.endswith("Pie legal"))

    def test_un_solo_equipo_no_lleva_planilla(self):
        alta = _alta(_equipo(101, "B3CBE407054", "MG 7981"))
        self.assertFalse(lleva_planilla(alta))
        self.assertNotIn(".xlsx", cuerpo_texto(alta))
        self.assertIn("Se dio de alta un equipo propio en NEXORA.", cuerpo_texto(alta))

    def test_el_html_tiene_la_tabla_y_escapa_lo_que_viene_de_los_datos(self):
        alta = _alta(_equipo(101, "<B3>", "MG 7981"), _equipo(102, "B3&5", "MG 7982"), modelo="G3 <B30VT>")
        contenido = cuerpo_html(alta)
        self.assertIn("&lt;B3&gt;", contenido)
        self.assertIn("B3&amp;5", contenido)
        self.assertIn("G3 &lt;B30VT&gt;", contenido)
        self.assertNotIn("<B3>", contenido)
        self.assertEqual(contenido.split("<tbody>")[1].count("<tr>"), 2)
        self.assertIn(">N/S</th>", contenido)


class PlanillaTests(SimpleTestCase):
    def test_n_s_y_mg_primero_como_texto_y_una_fila_por_equipo(self):
        from openpyxl import load_workbook

        hoja = load_workbook(BytesIO(planilla_xlsx(_alta(*DOS)))).active
        filas = list(hoja.iter_rows(values_only=True))
        self.assertEqual(filas[0][:3], ("N/S", "MG", "Artículo"))
        self.assertEqual(filas[1][:2], ("00B3CBE407054", "MG 7981"))
        self.assertEqual(filas[2][:2], ("B3CBE407055", "MG 7982"))
        self.assertEqual(filas[1][9], "VAL → STL")
        self.assertEqual(filas[2][9], "ya estaba en STL")
        self.assertEqual(filas[1][12], "101")
        self.assertEqual(len(filas), 3)
        # Como texto: Excel no le come los ceros a la izquierda a la serie.
        self.assertEqual(hoja["A2"].number_format, "@")
        self.assertEqual(hoja.freeze_panes, "A2")

    def test_nombre_de_la_planilla(self):
        self.assertEqual(nombre_planilla(_alta(*DOS)), "alta-equipos-propios-mgbio-20261021-lote-12.xlsx")
