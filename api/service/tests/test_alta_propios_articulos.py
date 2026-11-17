"""El artículo de Bejerman en el alta de equipos propios: búsqueda, stock en origen y ubicación.

Módulo sin Django (`service.alta_propios_articulos`): estos tests corren con la suite o con Python
pelado, poniendo un `django.test` falso cuyo `SimpleTestCase` sea `unittest.TestCase`.
"""
from django.test import SimpleTestCase

from service.alta_propios_articulos import (
    buscar_articulos_equipo,
    contar_stock_por_articulo,
    normalizar,
    ubicar_articulo,
)


def _articulo(codigo, nombre, adicional=""):
    # Como lo deja `map_article`: la descripción pública lleva el código al final.
    return {"code": codigo, "name": nombre, "description": f"{adicional or nombre} Código {codigo}"}


CATALOGO = [
    _articulo("1104011", "BPAP G3 B30VT BMC"),
    _articulo("1104012", "BPAP G3 B25A BMC", "Con humidificador"),
    _articulo("1111002", "CPAP G1 BMC"),
    _articulo("1203004", "Máscara nasal BMC talle M"),
    _articulo("1501001", "Concentrador de oxígeno 5 L"),
]


def _stock(codigo, partida, cantidad=1, deposito="VAL"):
    return {"articleCode": codigo, "partida": partida, "availableQuantity": cantidad, "depositCode": deposito}


class NormalizarTests(SimpleTestCase):
    def test_sin_acentos_ni_signos(self):
        self.assertEqual(normalizar("  Máscara NASAL, talle-M "), "mascara nasal talle m")


class ContarStockTests(SimpleTestCase):
    def test_cuenta_partidas_con_stock_de_equipos(self):
        conteo = contar_stock_por_articulo(
            [
                _stock("1104011", "A1"),
                _stock("1104011", "A2"),
                _stock("1104011", "A3", cantidad=0),
                _stock("1104011", ""),
                _stock("1203004", "M1", cantidad=5),
                {"articleCode": "1111002", "partida": "C1", "realQuantity": "1"},
            ],
            "11",
        )
        self.assertEqual(conteo, {"1104011": 2, "1111002": 1})


class BuscarArticulosTests(SimpleTestCase):
    def _buscar(self, consulta, stock=None, **kwargs):
        return buscar_articulos_equipo(CATALOGO, consulta, prefijo="11", stock_por_articulo=stock or {}, **kwargs)

    def test_cada_palabra_puede_estar_en_cualquier_parte(self):
        codigos = [item["article_code"] for item in self._buscar("b30 bmc")]
        self.assertEqual(codigos, ["1104011"])

    def test_busca_tambien_en_la_descripcion_adicional_sin_acentos(self):
        resultado = self._buscar("humidificador")
        self.assertEqual([item["article_code"] for item in resultado], ["1104012"])
        self.assertEqual(resultado[0]["detalle"], "Con humidificador")

    def test_solo_equipos(self):
        self.assertEqual(self._buscar("mascara"), [])
        self.assertEqual(self._buscar("concentrador"), [])

    def test_el_codigo_exacto_va_primero_y_despues_los_que_empiezan_igual(self):
        stock = {"1104012": 9}
        codigos = [item["article_code"] for item in self._buscar("1104011", stock)]
        self.assertEqual(codigos, ["1104011"])
        codigos = [item["article_code"] for item in self._buscar("11040", stock)]
        self.assertEqual(codigos, ["1104012", "1104011"])

    def test_sin_texto_lista_lo_que_hay_en_el_deposito_con_mas_unidades_primero(self):
        resultado = self._buscar("", {"1104011": 3, "1111002": 40, "1203004": 7})
        self.assertEqual([(i["article_code"], i["stock_origen"]) for i in resultado], [("1111002", 40), ("1104011", 3)])

    def test_el_detalle_no_repite_el_nombre_ni_el_codigo(self):
        resultado = self._buscar("1111002")
        self.assertEqual(resultado[0]["nombre"], "CPAP G1 BMC")
        self.assertEqual(resultado[0]["detalle"], "")

    def test_respeta_el_limite(self):
        self.assertEqual(len(self._buscar("bmc", limite=1)), 1)

    def test_devuelve_el_codigo_como_figura_en_bejerman(self):
        catalogo = [_articulo("11ab01", "Equipo de prueba")]
        resultado = buscar_articulos_equipo(catalogo, "11AB", prefijo="11", stock_por_articulo={"11AB01": 2})
        self.assertEqual([(i["article_code"], i["stock_origen"]) for i in resultado], [("11ab01", 2)])


class UbicarArticuloTests(SimpleTestCase):
    def _renglon(self, codigo, deposito):
        return {"article_code": codigo, "deposito": deposito}

    def test_en_origen(self):
        self.assertEqual(
            ubicar_articulo([self._renglon("1104011", "VAL")], "1104011", "VAL", "STL"),
            (True, False, [], "1104011"),
        )

    def test_ya_en_destino(self):
        self.assertEqual(
            ubicar_articulo([self._renglon("1104011", "STL")], "1104011", "VAL", "STL"),
            (False, True, [], "1104011"),
        )

    def test_la_serie_es_de_otro_articulo(self):
        # El CPAP y su humidificador comparten serie: si se eligió el CPAP, el humidificador no cuenta.
        renglones = [self._renglon("1104099", "VAL"), self._renglon("1104011", "VAL")]
        self.assertEqual(
            ubicar_articulo(renglones, "1104011", "VAL", "STL"), (True, False, ["1104099"], "1104011")
        )
        self.assertEqual(
            ubicar_articulo([self._renglon("1104099", "VAL")], "1104011", "VAL", "STL"),
            (False, False, ["1104099"], ""),
        )

    def test_compara_sin_distinguir_mayusculas_y_devuelve_el_codigo_de_bejerman(self):
        renglones = [self._renglon("11ab01", "val")]
        self.assertEqual(ubicar_articulo(renglones, "11AB01", "VAL", "STL"), (True, False, [], "11ab01"))

    def test_sin_stock(self):
        self.assertEqual(ubicar_articulo([], "1104011", "VAL", "STL"), (False, False, [], ""))
