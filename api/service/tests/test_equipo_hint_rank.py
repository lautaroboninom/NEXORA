from django.test import SimpleTestCase

from service.views.repuestos_views import _equipo_hint_rank, _match_equipo_filter


def hints(marca, modelo, variante=''):
    # Las mismas pistas que technical_interventions.equipment_hints.
    out = []
    for parts in ([marca, modelo, variante], [marca, modelo], [modelo, variante], [modelo]):
        hint = ' | '.join(p for p in parts if p)
        if hint and hint.lower() not in {h.lower() for h in out}:
            out.append(hint)
    return out


class EquipoHintRankTest(SimpleTestCase):
    def test_jay_5_no_se_confunde_con_jay_5q(self):
        self.assertEqual(_equipo_hint_rank(hints('Longfian', 'JAY-5Q'), 'Longfian | JAY-5'), 0)
        self.assertEqual(_equipo_hint_rank(hints('Longfian', 'JAY-5'), 'Longfian | JAY-5Q\nLongfian | JAY-5AW'), 0)
        self.assertEqual(_equipo_hint_rank(hints('Longfian', 'JAY-10'), 'Longfian | JAY-5\nLongfian | JAY-10D'), 0)

    def test_coincide_el_modelo_completo(self):
        self.assertGreater(_equipo_hint_rank(hints('Longfian', 'JAY-5Q'), 'Longfian | JAY-5Q\nLongfian | JAY-5AW'), 0)
        self.assertGreater(_equipo_hint_rank(hints('Longfian', 'JAY-10'), 'Longfian | JAY-5\nLongfian | JAY-10'), 0)
        self.assertGreater(_equipo_hint_rank(hints('Longfian', 'JAY-5'), 'JAY-5'), 0)

    def test_la_marca_sola_abarca_sus_modelos_y_la_variante_se_cubre(self):
        self.assertGreater(_equipo_hint_rank(hints('AirSep', 'NewLife Elite'), 'AirSep'), 0)
        self.assertGreater(_equipo_hint_rank(hints('AirSep', 'NewLife Elite', '5L'), 'AirSep | NewLife Elite'), 0)
        self.assertGreater(_equipo_hint_rank(hints('AirSep', 'NewLife Elite'), 'AirSep | NewLife Elite | 5L'), 0)
        self.assertEqual(_equipo_hint_rank(hints('AirSep', 'NewLife Elite'), 'Longfian | JAY-5'), 0)

    def test_sin_pistas_no_hay_asociados(self):
        self.assertEqual(_equipo_hint_rank([], 'Longfian | JAY-5'), 0)
        self.assertEqual(_equipo_hint_rank(hints('Longfian', 'JAY-5'), ''), 0)

    def test_el_filtro_escrito_a_mano_sigue_por_prefijo(self):
        self.assertTrue(_match_equipo_filter('Longfian | JAY', 'Longfian | JAY-5Q'))
        self.assertTrue(_match_equipo_filter('JAY-5', 'Longfian | JAY-5Q'))
