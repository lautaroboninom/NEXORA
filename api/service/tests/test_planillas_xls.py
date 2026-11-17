"""Lectura de XLS y permisos efectivos, sin base de datos ni servicios externos."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import xlrd
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from service.planillas import MAX_XLS_BYTES, PlanillaXlsError, leer_planilla_xls
from service.views.planillas_views import PlanillaXlsLeerView


FIXTURE = Path(__file__).parent / "fixtures" / "planilla_identificadores.xls"


def xls_con_modo_de_fechas_invalido():
    """Altera el registro BIFF DATEMODE sin depender de su posición en el archivo."""
    contents = bytearray(FIXTURE.read_bytes())
    registro = b"\x22\x00\x02\x00\x00\x00"
    offset = contents.find(registro)
    if offset < 0:
        raise RuntimeError("El fixture no contiene el registro DATEMODE esperado.")
    contents[offset + 4:offset + 6] = b"\x02\x00"
    return bytes(contents)


def workbook(rows, formats=None):
    formats = formats or ["General"]
    book = Mock(nsheets=1, datemode=0)
    book.xf_list = [SimpleNamespace(format_key=index) for index in range(len(formats))]
    book.format_map = {index: SimpleNamespace(format_str=value) for index, value in enumerate(formats)}
    book.sheet_by_index.return_value = SimpleNamespace(
        nrows=len(rows), ncols=max((len(row) for row in rows), default=0),
        cell=lambda row, col: rows[row][col] if col < len(rows[row]) else cell(""),
    )
    return book


def cell(value, *, kind=None, style=0):
    if kind is None:
        kind = xlrd.XL_CELL_TEXT if isinstance(value, str) else xlrd.XL_CELL_NUMBER
    return SimpleNamespace(value=value, ctype=kind, xf_index=style)


class PlanillasXlsLecturaTests(SimpleTestCase):
    def read_mock(self, book):
        with patch("service.planillas.xlrd.open_workbook", return_value=book):
            return leer_planilla_xls(b"XLS de prueba")

    def test_lee_xls_real_y_conserva_identificadores_y_filas_vacias(self):
        rows = leer_planilla_xls(FIXTURE.read_bytes())
        self.assertEqual(rows[0], ["N/S", "MG"])
        self.assertEqual(rows[1], ["00123", "MG 0001"])
        self.assertEqual(rows[2], ["", ""])
        self.assertEqual(rows[3], ["00123", "Muñoz, José"])
        self.assertEqual(rows[4][0], "12345678901234567890")
        self.assertRegex(rows[4][1], r"e\+\d+$")
        self.assertTrue(all(len(row) == 2 for row in rows))

    def test_no_lee_otras_hojas_y_libera_recursos(self):
        book = workbook([[cell("00123"), cell("MG1"), cell("ignorar")]])
        self.assertEqual(self.read_mock(book), [["00123", "MG1"]])
        book.sheet_by_index.assert_called_once_with(0)
        book.release_resources.assert_called_once()

    def test_conserva_blancos_y_completa_segunda_columna(self):
        book = workbook([[cell("00123")], [cell("", kind=xlrd.XL_CELL_BLANK)]])
        self.assertEqual(self.read_mock(book), [["00123", ""], ["", ""]])

    def test_conserva_ceros_de_mascara_y_no_redondea_silenciosamente_series_largas(self):
        book = workbook([[cell(123.0, style=1), cell(1234567890123456.0)]], ["General", "00000"])
        rows = self.read_mock(book)
        self.assertEqual(rows[0][0], "00123")
        self.assertRegex(rows[0][1], r"e\+\d+$")

    def test_lee_resultado_numerico_cacheado_sin_evaluar_formulas(self):
        # xlrd expone el resultado almacenado de una fórmula como una celda normal.
        book = workbook([[cell(123.0, style=1), cell("resultado almacenado")]], ["General", "00000"])
        self.assertEqual(self.read_mock(book), [["00123", "resultado almacenado"]])

    def test_planilla_sin_hojas_y_hoja_vacia(self):
        book = workbook([])
        self.assertEqual(self.read_mock(book), [])
        book.nsheets = 0
        book.reset_mock()
        self.assertEqual(self.read_mock(book), [])
        book.sheet_by_index.assert_not_called()

    def test_rechaza_mas_de_5000_filas_y_libera_recursos(self):
        book = workbook([])
        book.sheet_by_index.return_value.nrows = 5001
        with self.assertRaisesRegex(PlanillaXlsError, "5.000 filas"):
            self.read_mock(book)
        book.release_resources.assert_called_once()

    def test_admite_exactamente_5000_filas(self):
        book = workbook([])
        book.sheet_by_index.return_value.nrows = 5000
        rows = self.read_mock(book)
        self.assertEqual(len(rows), 5000)
        self.assertEqual(rows[-1], ["", ""])

    def test_rechaza_vacio_excedido_y_archivo_invalido(self):
        with self.assertRaisesRegex(PlanillaXlsError, "vacío"):
            leer_planilla_xls(b"")
        with self.assertRaisesRegex(PlanillaXlsError, "5 MiB") as caught:
            leer_planilla_xls(b"x" * (MAX_XLS_BYTES + 1))
        self.assertEqual(caught.exception.status_code, 413)
        with self.assertRaisesRegex(PlanillaXlsError, "válida|dañado"):
            leer_planilla_xls(b"Esto no es Excel")

    def test_rechaza_cifrado_y_contenedor_corrupto(self):
        for error, message in (
            (xlrd.XLRDError("Workbook is encrypted"), "cifrados"),
            (xlrd.compdoc.CompDocError("bad sector"), "dañado"),
        ):
            with self.subTest(error=type(error).__name__):
                with patch("service.planillas.xlrd.open_workbook", side_effect=error):
                    with self.assertRaisesRegex(PlanillaXlsError, message):
                        leer_planilla_xls(b"contenido")

    def test_registro_biff_invalido_se_informa_como_archivo_danado(self):
        with self.assertRaisesRegex(PlanillaXlsError, "archivo está dañado"):
            leer_planilla_xls(xls_con_modo_de_fechas_invalido())


@override_settings(PERMISSIONS_V2_ENABLED=True)
class PlanillasXlsPermisosTests(SimpleTestCase):
    def post(self, *, role="tecnico", contexto="alta_equipos", overrides=None, contents=None,
             filename="equipos.xls", anonymous=False, extra_files=None):
        body = {"contexto": contexto}
        if contents is not None:
            body["file"] = SimpleUploadedFile(filename, contents)
        body.update(extra_files or {})
        request = APIRequestFactory().post("/api/planillas/xls/leer/", body, format="multipart")
        if not anonymous:
            user = SimpleNamespace(id=42, rol=role, is_authenticated=True)
            force_authenticate(request, user=user)
        with patch("service.permissions._fetch_overrides", return_value=overrides or {}):
            return PlanillaXlsLeerView.as_view()(request)

    def test_autenticacion_es_obligatoria(self):
        response = self.post(anonymous=True)
        self.assertIn(response.status_code, (401, 403))

    def test_override_individual_habilita_alta_a_rol_sin_permiso(self):
        response = self.post(
            contents=FIXTURE.read_bytes(),
            overrides={"action.devices_preventivos.create_own": "allow"},
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["filas"][1], ["00123", "MG 0001"])

    def test_override_individual_deniega_a_administracion(self):
        response = self.post(
            role="admin", contents=FIXTURE.read_bytes(),
            overrides={"action.devices_preventivos.create_own": "deny"},
        )
        self.assertEqual(response.status_code, 403)

    def test_partidas_exige_su_propio_permiso(self):
        content = FIXTURE.read_bytes()
        denied = self.post(
            contexto="partidas", contents=content,
            overrides={"action.devices_preventivos.create_own": "allow",
                       "action.delivery_order.assign_articles": "deny"},
        )
        self.assertEqual(denied.status_code, 403)
        allowed = self.post(
            contexto="partidas", contents=content,
            overrides={"action.delivery_order.assign_articles": "allow"},
        )
        self.assertEqual(allowed.status_code, 200, allowed.data)

    @override_settings(PERMISSIONS_V2_ENABLED=False)
    def test_el_permiso_sigue_siendo_obligatorio_sin_bandera_v2(self):
        response = self.post(contents=FIXTURE.read_bytes(), overrides={
            "action.devices_preventivos.create_own": "deny",
        })
        self.assertEqual(response.status_code, 403)

    def test_rechaza_contexto_invalido_archivo_ausente_y_extension_distinta(self):
        self.assertEqual(self.post(contexto="otro").status_code, 400)
        permission = {"action.devices_preventivos.create_own": "allow"}
        self.assertEqual(self.post(overrides=permission).status_code, 400)
        self.assertEqual(self.post(overrides=permission, contents=b"xlsx", filename="archivo.xlsx").status_code, 400)

    def test_archivo_se_procesa_en_memoria_aunque_supere_umbral_de_django(self):
        permission = {"action.devices_preventivos.create_own": "allow"}
        with override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1):
            with patch("django.core.files.uploadhandler.TemporaryUploadedFile", side_effect=AssertionError("No crear temporales")), \
                    patch("service.views.planillas_views.leer_planilla_xls", return_value=[["00123", ""]]) as read:
                response = self.post(contents=b"xls en memoria", overrides=permission)
        self.assertEqual(response.status_code, 200, response.data)
        read.assert_called_once_with(b"xls en memoria")

    def test_exceso_se_rechaza_antes_de_invocar_el_lector(self):
        permission = {"action.devices_preventivos.create_own": "allow"}
        with patch("service.views.planillas_views.leer_planilla_xls") as read:
            response = self.post(contents=b"x" * (MAX_XLS_BYTES + 1), overrides=permission)
        self.assertEqual(response.status_code, 413, response.data)
        read.assert_not_called()

    def test_admite_archivo_del_tamano_maximo_sin_temporales(self):
        permission = {"action.devices_preventivos.create_own": "allow"}
        with patch("django.core.files.uploadhandler.TemporaryUploadedFile", side_effect=AssertionError("No crear temporales")), \
                patch("service.views.planillas_views.leer_planilla_xls", return_value=[]) as read:
            response = self.post(contents=b"x" * MAX_XLS_BYTES, overrides=permission)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(read.call_args.args[0]), MAX_XLS_BYTES)

    def test_no_admite_multiples_archivos(self):
        response = self.post(
            contents=b"uno", overrides={"action.devices_preventivos.create_own": "allow"},
            extra_files={"otro": SimpleUploadedFile("otro.xls", b"dos")},
        )
        self.assertEqual(response.status_code, 400)

    def test_registro_biff_invalido_devuelve_400(self):
        response = self.post(
            contents=xls_con_modo_de_fechas_invalido(),
            overrides={"action.devices_preventivos.create_own": "allow"},
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("archivo está dañado", response.data["detail"])
