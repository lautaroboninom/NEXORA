"""¿El equipo que se está ingresando es el de una OS que sigue abierta, cargado otra vez?

El caso que lo motivó (19/10/2026): recepción encontró el remito de papel de un Auto CPAP
YAMIND DM26A y su calentador (serie Y662125180022, ETICA S.A.) que ya habían entrado el 15/10
con el RIS electrónico como OS 29880/29881, y los volvió a cargar con la fecha del papel. El
freno de entonces sólo miraba si la OS que chocaba era de hoy, y era del 15/10: salieron las
OS 29899/29900 sobre equipos que Lucas había diagnosticado esa misma mañana.

Las fechas de los casos de abajo son las reales de los choques registrados en producción. Este
módulo no toca la base ni las vistas: corre sin Postgres.
"""

from datetime import date, datetime

from django.test import SimpleTestCase

from service.ingreso_duplicados import (
    BLOQUEO_EN_TALLER,
    BLOQUEO_MISMA_LLEGADA,
    DIAS_OS_ABIERTA_EN_TALLER,
    bloqueo_por_os_abierta,
    reingreso_confirmado,
    ultimo_movimiento_os,
)


def _os(fecha_ingreso, *, creada=None, ultimo=None):
    return {
        "id": 1,
        "fecha_ingreso": fecha_ingreso,
        "fecha_creacion": creada or fecha_ingreso,
        "ultimo_movimiento": ultimo,
    }


class MismaEntradaTests(SimpleTestCase):
    def test_el_cpap_de_etica_recargado_con_la_fecha_del_papel(self):
        os_29880 = _os(
            date(2026, 10, 15),
            creada=datetime(2026, 10, 15, 11, 8),
            ultimo=datetime(2026, 10, 19, 12, 48),
        )

        self.assertEqual(
            bloqueo_por_os_abierta(os_29880, "2026-10-15", hoy=date(2026, 10, 19)),
            BLOQUEO_MISMA_LLEGADA,
        )

    def test_el_mismo_cpap_con_la_fecha_de_hoy_lo_frena_el_movimiento_en_taller(self):
        """Si recepción dejaba la fecha de hoy, la OS igual se había movido esa mañana."""

        os_29880 = _os(
            date(2026, 10, 15),
            creada=datetime(2026, 10, 15, 11, 8),
            ultimo=datetime(2026, 10, 19, 12, 48),
        )

        self.assertEqual(
            bloqueo_por_os_abierta(os_29880, "2026-10-19", hoy=date(2026, 10, 19)),
            BLOQUEO_EN_TALLER,
        )

    def test_los_concentradores_de_merno_cargados_dos_veces_el_mismo_dia(self):
        self.assertEqual(
            bloqueo_por_os_abierta(_os(date(2026, 9, 7)), date(2026, 9, 7), hoy=date(2026, 9, 7)),
            BLOQUEO_MISMA_LLEGADA,
        )

    def test_un_ingreso_fechado_antes_que_la_os_abierta_tampoco_es_un_reingreso(self):
        self.assertEqual(
            bloqueo_por_os_abierta(_os(date(2026, 10, 15)), "2026-10-10", hoy=date(2026, 10, 30)),
            BLOQUEO_MISMA_LLEGADA,
        )

    def test_sin_fecha_nueva_cuenta_hoy(self):
        self.assertEqual(
            bloqueo_por_os_abierta(_os(date(2026, 10, 19)), None, hoy=date(2026, 10, 19)),
            BLOQUEO_MISMA_LLEGADA,
        )

    def test_la_fecha_puede_venir_como_texto_iso_con_hora(self):
        self.assertEqual(
            bloqueo_por_os_abierta(
                _os("2026-10-15T00:00:00-03:00"), "2026-10-15", hoy=date(2026, 10, 19)
            ),
            BLOQUEO_MISMA_LLEGADA,
        )


class EnTallerTests(SimpleTestCase):
    def test_el_borde_de_la_ventana_es_inclusivo(self):
        hoy = date(2026, 10, 19)
        en_el_borde = _os(date(2026, 9, 1), ultimo=date(2026, 10, 14))
        afuera = _os(date(2026, 9, 1), ultimo=date(2026, 10, 13))

        self.assertEqual(DIAS_OS_ABIERTA_EN_TALLER, 5)
        self.assertEqual(bloqueo_por_os_abierta(en_el_borde, hoy, hoy=hoy), BLOQUEO_EN_TALLER)
        self.assertIsNone(bloqueo_por_os_abierta(afuera, hoy, hoy=hoy))

    def test_una_os_creada_hace_poco_cuenta_como_movimiento_aunque_no_tenga_eventos(self):
        hoy = date(2026, 10, 19)
        os_reciente = _os(date(2026, 10, 1), creada=datetime(2026, 10, 17, 9, 0))

        self.assertEqual(bloqueo_por_os_abierta(os_reciente, hoy, hoy=hoy), BLOQUEO_EN_TALLER)


class ReingresoLegitimoTests(SimpleTestCase):
    """Los reingresos reales: la OS vieja quedó abierta porque no se registró la entrega."""

    def test_la_os_estancada_desde_2025(self):
        # Conflicto 13: OS 29875 contra la 27479, ingresada el 04/04/2025.
        os_27479 = _os(date(2025, 4, 4), ultimo=datetime(2026, 9, 9, 10, 0))

        self.assertIsNone(bloqueo_por_os_abierta(os_27479, "2026-10-13", hoy=date(2026, 10, 13)))

    def test_la_os_liberada_que_salio_sin_rss(self):
        # Conflicto 3: OS 29659 contra la 29539, liberada; último movimiento 14 días antes.
        os_29539 = _os(date(2026, 7, 23), ultimo=datetime(2026, 8, 14, 16, 0))

        self.assertIsNone(bloqueo_por_os_abierta(os_29539, "2026-08-28", hoy=date(2026, 8, 28)))

    def test_sin_os_no_hay_bloqueo(self):
        self.assertIsNone(bloqueo_por_os_abierta(None, "2026-10-19"))
        self.assertIsNone(bloqueo_por_os_abierta({}, "2026-10-19"))


class ConfirmacionTests(SimpleTestCase):
    def test_la_confirmacion_vale_para_la_os_que_nombra(self):
        self.assertTrue(reingreso_confirmado({"reingreso_os_abierta_confirmada": 27479}, 27479))
        self.assertTrue(reingreso_confirmado({"reingreso_os_abierta_confirmada": "27479"}, 27479))

    def test_una_confirmacion_de_otra_os_no_alcanza(self):
        self.assertFalse(reingreso_confirmado({"reingreso_os_abierta_confirmada": 27478}, 27479))

    def test_sin_confirmacion_o_con_basura_no_hay_confirmacion(self):
        self.assertFalse(reingreso_confirmado({}, 27479))
        self.assertFalse(reingreso_confirmado(None, 27479))
        self.assertFalse(reingreso_confirmado({"reingreso_os_abierta_confirmada": "sí"}, 27479))
        self.assertFalse(reingreso_confirmado({"reingreso_os_abierta_confirmada": 0}, 0))


class UltimoMovimientoTests(SimpleTestCase):
    def test_toma_la_fecha_mas_reciente_de_las_tres(self):
        self.assertEqual(
            ultimo_movimiento_os(
                {
                    "fecha_creacion": datetime(2026, 10, 15, 11, 8),
                    "fecha_ingreso": date(2026, 10, 15),
                    "ultimo_movimiento": datetime(2026, 10, 19, 12, 48),
                }
            ),
            date(2026, 10, 19),
        )

    def test_sin_fechas_no_inventa_una(self):
        self.assertIsNone(ultimo_movimiento_os({"fecha_ingreso": "", "ultimo_movimiento": None}))
        self.assertIsNone(ultimo_movimiento_os(None))
