"""Conteo físico: ajuste en Bejerman para nuevos y stock local para usados, sin base de datos."""
from contextlib import nullcontext
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from service import repuestos_conteos as conteos


def article(**fields):
    return {"id": 7, "codigo": "1409044", "nombre": "Cable rojo", "activo": True, "bejerman_codigo": "1409044",
            "bejerman_controla_stock": True, "bejerman_controla_partida": False,
            "bejerman_factor_conversion": Decimal("1"), "tipo_articulo": "nuevo", **fields}


def contexto(legal=None, consumo=None, ajuste=None, leido=None, incierto=False):
    return {"legal": legal if legal is not None else {"": Decimal("0")},
            "leido": leido if leido is not None else timezone.now(), "incierto": incierto,
            "consumo": dict(consumo or {}), "ajuste": dict(ajuste or {})}


class EsperadoTests(SimpleTestCase):
    def test_esperado_descuenta_consumos_y_suma_ajustes_pendientes(self):
        self.assertEqual(conteos.esperado_fisico("10", "3", "-2"), Decimal("5"))
        self.assertEqual(conteos.esperado_fisico(None), Decimal("0"))

    def test_contexto_separa_saldo_pendientes_e_inciertos(self):
        rows = [
            {"fuente": "legal", "partida": "", "cantidad": "8", "sincronizado_at": "ahora", "tipo": None, "documento": None, "original": None},
            {"fuente": "legal", "partida": "L1", "cantidad": "8", "sincronizado_at": None, "tipo": None, "documento": None, "original": None},
            {"fuente": "pendiente", "partida": "L1", "cantidad": "2", "tipo": "consumo", "documento": "", "original": ""},
            {"fuente": "pendiente", "partida": "", "cantidad": "5", "tipo": "consumo", "documento": "confirmed", "original": ""},
            {"fuente": "pendiente", "partida": "L1", "cantidad": "1", "tipo": "ajuste_salida", "documento": "", "original": ""},
            {"fuente": "pendiente", "partida": "L1", "cantidad": "4", "tipo": "reversion", "documento": "", "original": "confirmed"},
            {"fuente": "pendiente", "partida": "L1", "cantidad": "9", "tipo": "reversion", "documento": "", "original": "blocked"},
        ]
        with patch.object(conteos, "query", return_value=rows):
            result = conteos.contexto_deposito(7, "VAL")
        self.assertEqual(result["legal"], {"": Decimal("8"), "L1": Decimal("8")})
        self.assertEqual(result["leido"], "ahora")
        self.assertEqual(result["consumo"], {"L1": Decimal("2")})
        self.assertEqual(result["ajuste"], {"L1": Decimal("3")})
        self.assertFalse(result["incierto"])
        rows.append({"fuente": "pendiente", "partida": "", "cantidad": "1", "tipo": "consumo", "documento": "uncertain", "original": ""})
        with patch.object(conteos, "query", return_value=rows):
            self.assertTrue(conteos.contexto_deposito(7, "VAL")["incierto"])


@override_settings(BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED=True, BEJERMAN_REPUESTOS_CAUSA_CONTEO="DS")
class ConteoNuevoTests(SimpleTestCase):
    def run_count(self, data, *, item=None, ctx=None):
        inserted, queued = [], {}

        def insert(*args, **kwargs):
            inserted.append((args, kwargs))
            return 100 + len(inserted)

        def queue(grupo, entradas, salidas, user_id):
            queued.update(entradas=entradas, salidas=salidas)
            return [{"id": 1, "tipo": "ajuste_entrada" if entradas else "ajuste_salida", "renglones": 1, "cantidad": Decimal(1)}] if entradas or salidas else []

        with patch.object(conteos, "contexto_deposito", return_value=ctx or contexto()), \
                patch.object(conteos, "_insert_conteo", side_effect=insert), \
                patch.object(conteos, "encolar_ajustes", side_effect=queue), \
                patch.object(conteos, "_marcar_conteo"):
            result = conteos._conteo_bejerman(item or article(), data, 3, "Estante 4")
        return result, inserted, queued

    def test_sobrante_genera_entrada_por_la_diferencia(self):
        result, inserted, queued = self.run_count({"cantidad": "19715", "deposito": "VAL"})
        self.assertEqual(result["resultado"], "ajuste")
        self.assertEqual(queued["entradas"][0]["cantidad"], "19715")
        self.assertEqual(queued["entradas"][0]["deposito"], "VAL")
        self.assertFalse(queued["salidas"])
        self.assertEqual(inserted[0][1]["resultado"], "ajuste")

    def test_consumo_pendiente_no_se_descuenta_dos_veces(self):
        ctx = contexto(legal={"": Decimal("10")}, consumo={"": Decimal("2")})
        result, _, queued = self.run_count({"cantidad": "8", "deposito": "SAR"}, ctx=ctx)
        self.assertEqual(result["resultado"], "sin_diferencia")
        self.assertEqual(result["lineas"][0]["esperado"], Decimal("8"))
        self.assertFalse(queued["entradas"] or queued["salidas"])

    def test_faltante_genera_salida_en_valor_absoluto(self):
        ctx = contexto(legal={"": Decimal("10")}, ajuste={"": Decimal("1")})
        _, _, queued = self.run_count({"cantidad": "7", "deposito": "VAL"}, ctx=ctx)
        self.assertEqual(queued["salidas"][0]["cantidad"], "4")
        self.assertEqual(queued["salidas"][0]["esperado"], "11")

    def test_lectura_vieja_o_movimiento_incierto_rechazan_el_conteo(self):
        viejo = contexto(leido=timezone.now() - timedelta(minutes=30))
        for ctx, mensaje in ((viejo, "hace 30 minutos"), (contexto(incierto=True), "sin confirmar"),
                             ({**contexto(), "leido": None}, "Todavía no hay una lectura")):
            with self.subTest(mensaje=mensaje), self.assertRaisesMessage(ValidationError, mensaje):
                self.run_count({"cantidad": "1"}, ctx=ctx)

    def test_factor_distinto_de_uno_o_desconocido_no_se_ajusta(self):
        for factor, mensaje in ((Decimal("50"), "factor de conversión 50"), (None, "factor de conversión")):
            with self.subTest(factor=factor), self.assertRaisesMessage(ValidationError, mensaje):
                self.run_count({"cantidad": "1"}, item=article(bejerman_factor_conversion=factor))

    def test_sin_control_de_stock_registra_sin_movimiento(self):
        result, inserted, queued = self.run_count({"cantidad": "187"}, item=article(bejerman_controla_stock=False, bejerman_factor_conversion=None))
        self.assertEqual(result["resultado"], "sin_control_stock")
        self.assertEqual(inserted[0][1]["resultado"], "sin_control_stock")
        self.assertFalse(queued)

    def test_partidas_ajustan_solo_lo_cargado_con_la_grafia_de_bejerman(self):
        item = article(bejerman_controla_partida=True)
        ctx = contexto(legal={"": Decimal("2"), "MZF10704294": Decimal("1"), "MZF10704308": Decimal("1")})
        data = {"deposito": "VAL", "partidas": [{"partida": "mzf10704294", "cantidad": "0"}, {"partida": "NUEVA-1", "cantidad": "1"}]}
        _, inserted, queued = self.run_count(data, item=item, ctx=ctx)
        self.assertEqual([row[0][2] for row in inserted], ["MZF10704294", "NUEVA-1"])
        self.assertEqual(queued["salidas"][0]["partida"], "MZF10704294")
        self.assertEqual(queued["entradas"][0]["partida"], "NUEVA-1")

    def test_partida_obligatoria_y_consumo_sin_partida_bloquea(self):
        item = article(bejerman_controla_partida=True)
        with self.assertRaisesMessage(ValidationError, "controla partida"):
            self.run_count({"cantidad": "1"}, item=item)
        ctx = contexto(consumo={"": Decimal("1")})
        with self.assertRaisesMessage(ValidationError, "sin partida asignada"):
            self.run_count({"partidas": [{"partida": "A", "cantidad": "1"}]}, item=item, ctx=ctx)
        with self.assertRaisesMessage(ValidationError, "repetida"):
            self.run_count({"partidas": [{"partida": "A", "cantidad": "1"}, {"partida": "a", "cantidad": "2"}]}, item=item)

    def test_cantidad_invalida_o_deposito_ajeno(self):
        for data, mensaje in (({"cantidad": "-1"}, "mayor o igual"), ({"cantidad": ""}, "Ingrese"),
                              ({"cantidad": "1", "deposito": "TALLER"}, "VAL o SAR")):
            with self.subTest(data=data), self.assertRaisesMessage(ValidationError, mensaje):
                self.run_count(data)


class ConteoTallerTests(SimpleTestCase):
    def test_usado_fija_el_stock_del_taller_y_deja_movimiento(self):
        statements = []

        def query(sql, params=None, one=False):
            if "FOR UPDATE" in sql:
                return {"cantidad": Decimal("2")}
            return {"id": 55}

        with patch.object(conteos, "query", side_effect=query), \
                patch.object(conteos, "execute", side_effect=lambda sql, params=None: statements.append((sql, params))):
            result = conteos._conteo_taller(article(tipo_articulo="usado", bejerman_codigo=None), {"cantidad": "5"}, 3, None)
        self.assertEqual(result["resultado"], "ajuste_local")
        self.assertEqual(result["diferencia"], Decimal("3"))
        movement = next(params for sql, params in statements if "INSERT INTO repuestos_movimientos" in sql)
        self.assertEqual(movement[1:4], [Decimal("3"), Decimal("2"), Decimal("5")])
        self.assertTrue(any("UPDATE repuestos_stock_local" in sql for sql, _ in statements))

    def test_usado_no_admite_otro_deposito_partidas_ni_cuatro_decimales(self):
        item = article(tipo_articulo="usado")
        for data, mensaje in (({"cantidad": "1", "deposito": "VAL"}, "Taller"),
                              ({"partidas": [{"partida": "A"}]}, "no llevan partida"),
                              ({"cantidad": "1.125"}, "hasta 2 decimales")):
            with self.subTest(data=data), self.assertRaisesMessage(ValidationError, mensaje):
                conteos._conteo_taller(item, data, 3, None)


class DescartarAjusteTests(SimpleTestCase):
    def descartar(self, operation):
        statements = []
        with patch.object(conteos.transaction, "atomic", side_effect=lambda: nullcontext()), \
                patch.object(conteos, "query", return_value=operation), \
                patch.object(conteos, "execute", side_effect=lambda sql, params=None: statements.append(sql)):
            conteos.descartar_ajuste(1, None)
        return statements

    def test_ajuste_bloqueado_sin_envio_se_descarta(self):
        statements = self.descartar({"id": 1, "tipo": "ajuste_salida", "estado": "blocked", "response_payload": {}, "request_payload": {"items": []}})
        self.assertTrue(any("estado='cancelled'" in sql for sql in statements))

    def test_no_se_descartan_consumos_ni_ajustes_enviados(self):
        for operation, mensaje in (
            ({"id": 1, "tipo": "consumo", "estado": "blocked", "response_payload": {}}, "Sólo se pueden"),
            ({"id": 1, "tipo": "ajuste_entrada", "estado": "running", "response_payload": {}}, "ya se procesó"),
            ({"id": 1, "tipo": "ajuste_entrada", "estado": "blocked",
              "response_payload": {"documents": {"VAL": {"status": "uncertain"}}}}, "comprobante enviado"),
        ):
            with self.subTest(operation=operation), self.assertRaisesMessage(ValidationError, mensaje):
                self.descartar(operation)
