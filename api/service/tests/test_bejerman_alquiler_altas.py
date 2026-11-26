"""Qué descripción copia una baja de alquiler (RDA) de su alta en Bejerman.

Sin base ni Django: el módulo bajo prueba es puro y estos tests corren también con
`unittest` pelado (ver la memoria del proyecto sobre no correr la suite en la PC).
"""
import sys
import types
from unittest.mock import patch

from django.test import SimpleTestCase

from service.bejerman_alquiler_altas import (
    RESPONSE_MARKER,
    RentalAltaLookupError,
    alta_key,
    build_open_alta_sql,
    choose_alta_descriptions,
    open_alta_descriptions,
    validate_alta_description,
)

MARKER_ROW = {"articulo": RESPONSE_MARKER, "partida": "", "descripcion": "", "saldo": "0", "ultima_alta": "", "ultimo_alta_id": ""}


def row(descripcion, saldo, ultima_alta="", ultimo_alta_id="", articulo="1111003", partida="D9#1806"):
    return {
        "articulo": articulo,
        "partida": partida,
        "descripcion": descripcion,
        "saldo": saldo,
        "ultima_alta": ultima_alta,
        "ultimo_alta_id": ultimo_alta_id,
    }


class ChooseAltaDescriptionTests(SimpleTestCase):
    def test_copia_la_descripcion_del_alta_abierta(self):
        # Caso BRAHIM (RDA 00001-00026573): el alta dice MARBEL C-500-A y el rótulo de
        # NEXORA decía Marbel C-500A. La baja tiene que caer en la fila del alta.
        chosen = choose_alta_descriptions([
            row("Calentador humidificador MARBEL C-500-A", "1", "2026-07-30T00:00:00", "18365"),
        ])
        self.assertEqual(chosen, {("1111003", "D9#1806"): "Calentador humidificador MARBEL C-500-A"})

    def test_el_grupo_abierto_gana_aunque_otro_tenga_un_alta_mas_nueva(self):
        chosen = choose_alta_descriptions([
            row("Texto viejo abierto", "1", "2024-05-01T00:00:00", "6640"),
            row("Texto nuevo ya saldado", "0", "2026-01-10T00:00:00", "15000"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Texto viejo abierto")

    def test_con_dos_abiertos_gana_el_alta_mas_reciente(self):
        chosen = choose_alta_descriptions([
            row("Alta 2024", "1", "2024-05-01T00:00:00", "6640"),
            row("Alta 2026", "1", "2026-08-24T00:00:00", "18866"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Alta 2026")

    def test_misma_fecha_desempata_por_id_de_comprobante(self):
        chosen = choose_alta_descriptions([
            row("Primero", "1", "2026-08-24T00:00:00", "9"),
            row("Segundo", "1", "2026-08-24T00:00:00", "10"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Segundo")

    def test_sin_ninguno_abierto_usa_el_alta_mas_reciente(self):
        chosen = choose_alta_descriptions([
            row("Alta vieja", "0", "2024-05-01T00:00:00", "6640"),
            row("Alta nueva", "0", "2026-03-01T00:00:00", "15000"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Alta nueva")

    def test_un_grupo_sin_alta_no_se_copia(self):
        # Sólo bajas (el -1 que dejó el error): no es un texto de alta.
        chosen = choose_alta_descriptions([
            row("Rótulo de NEXORA", "-1"),
            row("Texto del alta", "1", "2026-07-30T00:00:00", "18365"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Texto del alta")
        self.assertEqual(choose_alta_descriptions([row("Rótulo de NEXORA", "-1")]), {})

    def test_cada_articulo_y_partida_por_separado(self):
        # CPAP y humidificador comparten número de serie: son dos altas distintas.
        chosen = choose_alta_descriptions([
            row("CPAP RESmart BMC GI", "1", "2024-05-01T00:00:00", "6555", articulo="1103004", partida="CSX1881K184"),
            row("Humidificador BMC", "1", "2024-05-01T00:00:00", "6556", articulo="1111001", partida="CSX1881K184"),
        ])
        self.assertEqual(chosen[("1103004", "CSX1881K184")], "CPAP RESmart BMC GI")
        self.assertEqual(chosen[("1111001", "CSX1881K184")], "Humidificador BMC")

    def test_conserva_el_texto_literal_salvo_los_blancos_finales(self):
        chosen = choose_alta_descriptions([
            row("Bomba de alimentación KANGAROO 324   ", "1", "2024-10-18T00:00:00", "8540"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Bomba de alimentación KANGAROO 324")

    def test_saldo_con_coma_decimal(self):
        chosen = choose_alta_descriptions([
            row("Abierto", "1,0", "2024-05-01T00:00:00", "1"),
            row("Cerrado", "0,0", "2026-05-01T00:00:00", "2"),
        ])
        self.assertEqual(chosen[("1111003", "D9#1806")], "Abierto")

    def test_la_clave_no_distingue_mayusculas_ni_blancos(self):
        chosen = choose_alta_descriptions([
            row("Texto", "1", "2024-05-01T00:00:00", "1", articulo=" 1111003 ", partida="d9#1806 "),
        ])
        self.assertIn(alta_key("1111003", "D9#1806"), chosen)


class BuildOpenAltaSqlTests(SimpleTestCase):
    def test_filtra_por_cliente_operacion_y_partidas_sin_repetir(self):
        sql = build_open_alta_sql("BRAHIM", ["D9#1806", "d9#1806", " D1-1450 ", ""], "alq")
        self.assertIn("LTRIM(RTRIM(c.scvtop_Cod)) = N'ALQ'", sql)
        self.assertIn("LTRIM(RTRIM(c.scvcli_Cod)) = N'BRAHIM'", sql)
        self.assertIn("IN (N'D9#1806', N'D1-1450')", sql)

    def test_escapa_las_comillas(self):
        sql = build_open_alta_sql("O'HARA", ["A'1"])
        self.assertIn("N'O''HARA'", sql)
        self.assertIn("N'A''1'", sql)

    def test_agrupa_como_la_consulta_de_cobranzas(self):
        sql = build_open_alta_sql("X", ["P"])
        self.assertIn("GROUP BY UPPER(LTRIM(RTRIM(d.sdvart_CodGen))), UPPER(LTRIM(RTRIM(d.sdvstp_Partida))), RTRIM(d.sdv_Desc)", sql)
        self.assertIn("d.sdv_TipoIt = 'A'", sql)

    def test_solo_cuenta_comprobantes_con_stock_como_cobranzas(self):
        # La consulta del ERP filtra scv_ActStock = 1 (reproducida contra consEspec7520).
        self.assertIn("c.scv_ActStock = 1", build_open_alta_sql("X", ["P"]))

    def test_termina_con_la_fila_de_cierre(self):
        self.assertIn(f"SELECT '{RESPONSE_MARKER}'", build_open_alta_sql("X", ["P"]))


class OpenAltaDescriptionsTests(SimpleTestCase):
    """El canal real es SSH + PowerShell: acá se reemplaza el módulo que lo expone."""

    def _lookup(self, rows, status="success", **kwargs):
        calls = []

        def fake_remote(sql, *, company_key=None, outcome=None, **_):
            calls.append({"sql": sql, "company_key": company_key})
            outcome.update({"status": status})
            return rows

        fake_module = types.SimpleNamespace(_remote_bejerman_sql_csv=fake_remote)
        with patch.dict(sys.modules, {"service.bejerman_delivery": fake_module}):
            result = open_alta_descriptions("SEPID", kwargs.get("customer", "OXIHC"), kwargs.get("partidas", ["B3CBE407167"]))
        return result, calls

    def test_respuesta_completa(self):
        alta = row("BPAP BMC G3 B30VT", "1", "2026-08-24T00:00:00", "18866", articulo="1104011", partida="B3CBE407167")
        result, calls = self._lookup([alta, MARKER_ROW])
        self.assertEqual(result, {("1104011", "B3CBE407167"): "BPAP BMC G3 B30VT"})
        self.assertEqual(calls[0]["company_key"], "SEPID")

    def test_sin_altas_pero_completa_devuelve_vacio(self):
        result, _ = self._lookup([MARKER_ROW])
        self.assertEqual(result, {})

    def test_sin_fila_de_cierre_es_falla_no_ausencia_de_alta(self):
        # rc=0 con el error en stderr: el canal dice "success" y no trae filas.
        with self.assertRaises(RentalAltaLookupError):
            self._lookup([])

    def test_canal_no_configurado_devuelve_none(self):
        for status in ("disabled", "credentials_missing", "dependency_missing"):
            with self.subTest(status=status):
                result, _ = self._lookup([], status=status)
                self.assertIsNone(result)

    def test_canal_caido_es_falla(self):
        for status in ("connection_failed", "sql_failed"):
            with self.subTest(status=status):
                with self.assertRaises(RentalAltaLookupError):
                    self._lookup([], status=status)

    def test_texto_danado_es_falla(self):
        alta = row("Bomba de alimentaci�n KANGAROO 324", "1", "2024-10-18T00:00:00", "8540")
        with self.assertRaises(RentalAltaLookupError):
            self._lookup([alta, MARKER_ROW])

    def test_sin_cliente_o_sin_partida_no_consulta(self):
        for kwargs in ({"customer": ""}, {"partidas": ["", "  "]}):
            with self.subTest(**kwargs):
                result, calls = self._lookup([MARKER_ROW], **kwargs)
                self.assertEqual(result, {})
                self.assertEqual(calls, [])


class ValidateAltaDescriptionTests(SimpleTestCase):
    def test_rechaza_caracteres_danados(self):
        with self.assertRaises(RentalAltaLookupError):
            validate_alta_description("Bomba de alimentaci�n KANGAROO 324")

    def test_rechaza_lo_que_no_entra_en_la_columna(self):
        with self.assertRaises(RentalAltaLookupError):
            validate_alta_description("A" * 51)

    def test_acepta_acentos(self):
        validate_alta_description("Concentrador de oxígeno portátil Longfian JAY-10D")
