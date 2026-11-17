"""Evalúa el SQL de limpieza sobre filas sintéticas, sin exigir su escritura exacta.

Las expresiones CASE/COALESCE usadas son comunes a PostgreSQL y SQLite. Una base SQLite
en memoria permite comprobar sus efectos sin tocar ninguna base operativa.
"""

import sqlite3
from unittest.mock import patch

from django.test import SimpleTestCase

import service.views.ingresos_views as vistas


class LimpiezaDelCambioSqlTests(SimpleTestCase):
    def _con_schema(self, tiene_swap=True, tiene_serial=True):
        return (
            patch.object(vistas, "_has_device_swap_schema", return_value=tiene_swap),
            patch.object(vistas, "_has_table_column", return_value=tiene_serial),
        )

    def _sets(self, **kwargs):
        swap, col = self._con_schema(**kwargs)
        with swap, col:
            return vistas.sets_con_limpieza_de_cambio("estado='reparado'", "resolucion='reparado'")

    def _aplicar(self, *, sin_entrega=False, destino="pendiente", deshacer=False):
        with sqlite3.connect(":memory:") as db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE ingreso (
                estado TEXT, resolucion TEXT, serial_cambio TEXT, device_cambio_id INTEGER,
                cambio_destino_viejo TEXT, cambio_fecha TEXT, cambio_registrado_por INTEGER,
                cambio_sin_entrega BOOLEAN
            )""")
            db.execute("INSERT INTO ingreso VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       ["reparar", "cambio", "NS-001", 23, destino, "2026-10-27", 7, sin_entrega])
            if deshacer:
                swap, col = self._con_schema()
                with swap, col:
                    sets = ", ".join(vistas.clear_device_swap_sql_sets(preservar_parte_de_pago=False))
            else:
                sets = self._sets()
            db.execute("UPDATE ingreso SET " + sets)
            return dict(db.execute("SELECT * FROM ingreso").fetchone())

    def test_pisar_la_resolucion_conserva_la_parte_de_pago_pendiente(self):
        row = self._aplicar(sin_entrega=True)
        self.assertEqual(row["resolucion"], "reparado")
        self.assertEqual(row["serial_cambio"], "NS-001")
        self.assertEqual(row["device_cambio_id"], 23)
        self.assertEqual(row["cambio_destino_viejo"], "pendiente")
        self.assertEqual(row["cambio_fecha"], "2026-10-27")
        self.assertEqual(row["cambio_registrado_por"], 7)
        self.assertTrue(row["cambio_sin_entrega"])

    def test_un_destino_patrimonial_se_conserva_aun_sin_marca_de_parte_de_pago(self):
        for destino in ("mg", "venta", "desguace"):
            with self.subTest(destino=destino):
                row = self._aplicar(destino=destino)
                self.assertEqual(row["device_cambio_id"], 23)
                self.assertEqual(row["cambio_destino_viejo"], destino)
                self.assertEqual(row["cambio_registrado_por"], 7)

    def test_un_cambio_historico_sin_toma_firme_se_limpia(self):
        row = self._aplicar()
        self.assertEqual(row["resolucion"], "reparado")
        for columna in ("serial_cambio", "device_cambio_id", "cambio_destino_viejo",
                        "cambio_fecha", "cambio_registrado_por"):
            self.assertIsNone(row[columna], columna)

    def test_los_sets_del_llamador_van_primero_y_sin_placeholders_nuevos(self):
        # El orden importa: las vistas pasan sus propios %s y la limpieza no debe correrlos.
        sets = self._sets()
        self.assertTrue(sets.startswith("estado='reparado', resolucion='reparado',"))
        self.assertNotIn("%s", sets)

    def test_deshacer_explicito_borra_todo_incluida_la_marca(self):
        row = self._aplicar(sin_entrega=True, deshacer=True)
        for columna in ("serial_cambio", "device_cambio_id", "cambio_destino_viejo",
                        "cambio_fecha", "cambio_registrado_por"):
            self.assertIsNone(row[columna], columna)
        self.assertFalse(row["cambio_sin_entrega"])

    def test_sin_el_schema_del_cambio_solo_se_toca_el_snapshot(self):
        # Base vieja: no existen las columnas nuevas, así que nombrarlas rompería el UPDATE.
        sets = self._sets(tiene_swap=False)
        self.assertEqual(sets, "estado='reparado', resolucion='reparado', serial_cambio = NULL")

    def test_sin_columna_de_snapshot_no_se_arma_nada_de_cambio(self):
        swap, col = self._con_schema(tiene_swap=False, tiene_serial=False)
        with swap, col:
            self.assertEqual(vistas.clear_device_swap_sql_sets(), [])
