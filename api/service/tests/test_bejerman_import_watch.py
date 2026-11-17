"""Importaciones trabadas del SDK de Bejerman.

Las filas son las que devolvieron las vistas de SQL Server el 21/10/2026: el importador
(sesión 151, IIS) esperando un lock que retenía el reporte Crystal del generador de PDF
(sesión 58, `SBRptRdoEXE`) desde las 08:43.
"""

from django.test import SimpleTestCase

from service.bejerman_import_watch import (
    SDK_PROGRAM_NAME,
    STUCK_IMPORT_MIN_SECONDS,
    is_transport_failure_message,
    stuck_import_message,
    stuck_import_sql,
    summarize_stuck_imports,
)

FILA_20261021 = {
    "spid": "151",
    "command": "INSERT",
    "seconds": "2498",
    "started_at": "2026-10-21 10:34:09",
    "wait_type": "LCK_M_X",
    "blocking_spid": "58",
    "blocking_program": "SBRptRdoEXE",
    "blocking_since": "2026-10-21 08:43:17",
}


class StuckImportSqlTests(SimpleTestCase):
    def test_filtra_el_sdk_de_la_base_de_la_empresa(self):
        sql = stuck_import_sql()
        self.assertIn(f"s.program_name = '{SDK_PROGRAM_NAME}'", sql)
        # Sin esto el SDK de prueba, que escribe en SBDP*, se confundiría con el de prod.
        self.assertIn("r.database_id = DB_ID()", sql)
        self.assertIn("r.blocking_session_id > 0", sql)
        self.assertIn(f">= {STUCK_IMPORT_MIN_SECONDS}", sql)

    def test_el_umbral_nunca_baja_de_un_segundo(self):
        self.assertIn(">= 1", stuck_import_sql(0))


class SummarizeStuckImportsTests(SimpleTestCase):
    def test_sin_filas_no_hay_traba(self):
        self.assertIsNone(summarize_stuck_imports([]))
        self.assertIsNone(summarize_stuck_imports(None))
        self.assertIsNone(summarize_stuck_imports([{"seconds": ""}]))

    def test_resume_la_traba_del_21_10(self):
        info = summarize_stuck_imports([FILA_20261021])
        self.assertEqual(info["spid"], 151)
        self.assertEqual(info["command"], "INSERT")
        self.assertEqual(info["seconds"], 2498)
        self.assertEqual(info["blockingSpid"], 58)
        self.assertEqual(info["blockingProgram"], "SBRptRdoEXE")
        self.assertEqual(info["count"], 1)

    def test_elige_la_mas_vieja(self):
        nueva = {**FILA_20261021, "spid": "160", "seconds": "45", "blocking_spid": "151", "blocking_program": "Internet Information Services"}
        info = summarize_stuck_imports([nueva, FILA_20261021])
        self.assertEqual(info["spid"], 151)
        self.assertEqual(info["count"], 2)

    def test_sin_bloqueante_no_inventa_programa(self):
        info = summarize_stuck_imports([{**FILA_20261021, "blocking_spid": "0", "blocking_program": "x"}])
        self.assertIsNone(info["blockingSpid"])
        self.assertEqual(info["blockingProgram"], "")


class StuckImportMessageTests(SimpleTestCase):
    def test_nombra_a_quien_traba_y_desde_cuando(self):
        message = stuck_import_message(summarize_stuck_imports([FILA_20261021]))
        self.assertIn("desde las 10:34 (hace 41 minutos)", message)
        self.assertIn("«SBRptRdoEXE» (sesión 58, ocupada desde las 08:43)", message)
        self.assertIn("no se puede dar por no emitido ni volver a emitirlo", message)
        self.assertIn("«Verificar en Bejerman»", message)

    def test_sin_bloqueante_igual_avisa(self):
        message = stuck_import_message({"seconds": 45, "startedAt": "2026-10-21 10:34:09"})
        self.assertIn("desde las 10:34 (hace 45 segundos)", message)
        self.assertNotIn("esperando a", message)

    def test_sin_datos_no_dice_nada(self):
        self.assertEqual(stuck_import_message(None), "")
        self.assertEqual(stuck_import_message({}), "")


class TransportFailureTests(SimpleTestCase):
    def test_timeout_y_cortes_son_de_transporte(self):
        for message in (
            "Error HTTP Bejerman: HTTPConnectionPool(host='45.173.2.155', port=80): Read timed out. (read timeout=30)",
            "Error HTTP Bejerman: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))",
            "Error HTTP Bejerman: ('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))",
        ):
            with self.subTest(message=message):
                self.assertTrue(is_transport_failure_message(message))

    def test_un_rechazo_de_bejerman_no_es_de_transporte(self):
        for message in (
            "El comprobante no se importó. No hay stock suficiente en la partida D2406282H para el artículo 1202015.",
            "El comprobante se importó correctamente. La Fecha de Contabilización se modificó.",
            "",
            None,
        ):
            with self.subTest(message=message):
                self.assertFalse(is_transport_failure_message(message))
