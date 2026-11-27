"""Alta de repuestos en Bejerman a partir de un artículo modelo."""
import json
from contextlib import nullcontext
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError

from service import repuestos_alta_bejerman as alta
from service.bejerman_sdk import BejermanSdkResponseError, BejermanSdkTransportUnavailable, BejermanSdkUnavailable


def articulo(codigo, nombre="Canister ciolita JAY-5", **extra):
    record = {
        "Art_CodGenerico": codigo.ljust(8), "Art_CodElemento1": " ", "Art_CodElemento2": " ", "Art_CodElemento3": " ",
        "Art_DescripcionGeneral": nombre, "Art_DescricpionAdicional": " ", "Art_DescripcionReducida": " ",
        "Clase_Codigo": "UNI", "Proveedor_Codigo": "  LONG", "Art_CodTasaIVACompras": "01", "Art_CodTasaIVAVentas": "01",
        "Art_TipoTasaCompras": "1", "Art_TipoTasaVentas": "1", "Art_ImpCreditoFiscal": "1", "Art_CodRubroCreditoFiscal": "7",
        "Art_CodMonedaPrecioBase": "2", "Art_CodTipoCambioPrecioBase": "DVE", "Art_CodMonedaPrecioProveedor": None,
        "Art_ControlaStock": True, "Art_StockPorPartida": True, "Art_MascaraPartida": "A", "Art_CodDeposito": None,
        "Art_CodDefinible1": "15", "Art_CodDefinible2": "1115", "Art_FactorConversion": 1.0, "Art_PrecioBase": 228.334,
        "Art_PrecioListaProveedor": 0.0, "Art_CodBarras": None, "Art_Foto": " ", "Art_LoteMaximo": 0.0,
    }
    record.update(extra)
    return record


MODELO = articulo("MO001")
FICHA = {"id": 7, "codigo": "1501006", "nombre": "Filtro de entrada", "activo": True, "bejerman_codigo": None,
         "subrubro_codigo": "1501", "tipo_articulo": "nuevo", "subrubro_nombre": "Filtros", "subrubro_fuente": "bejerman"}


class FakeClient:
    """Devuelve los catálogos en orden (el último se repite) y registra las operaciones."""

    def __init__(self, *catalogos, error=None, respuesta=None):
        self.catalogos = list(catalogos)
        self.error = error
        self.respuesta = respuesta or {"Resultado": "OK", "DatosJSON": '"OK"'}
        self.operaciones = []

    def list_articulos(self):
        records = self.catalogos.pop(0) if len(self.catalogos) > 1 else self.catalogos[0]
        return {"DatosJSON": json.dumps(records)}

    def execute(self, circuito, operacion, params_json=None):
        self.operaciones.append((circuito, operacion, json.loads(params_json[0])))
        if self.error:
            raise self.error
        return self.respuesta


class PayloadTests(SimpleTestCase):
    def test_copia_el_modelo_sin_identificadores_ni_precios(self):
        payload = alta.armar_alta(MODELO, codigo="1501006", descripcion="Filtro de entrada", subrubro="1501")
        self.assertEqual(payload["Art_CodGenerico"], "1501006")
        self.assertEqual(payload["Art_DescripcionGeneral"], "Filtro de entrada")
        self.assertEqual(payload["Art_CodDefinible2"], "1501")
        self.assertEqual(payload["Art_CodDefinible1"], "15")
        # El código de proveedor viaja tal como lo guarda Bejerman, alineado con espacios.
        self.assertEqual(payload["Proveedor_Codigo"], "  LONG")
        self.assertEqual(payload["Art_PrecioBase"], 0)
        self.assertTrue(payload["Art_StockPorPartida"])
        self.assertEqual(payload["Art_MascaraPartida"], "A")
        self.assertNotIn("Art_CodBarras", payload)
        self.assertNotIn("Art_CodDeposito", payload)
        # Bejerman exige la moneda del proveedor: si el modelo no la tiene, se usa la del precio base.
        self.assertEqual(payload["Art_CodMonedaPrecioProveedor"], "2")
        self.assertEqual(payload["Art_CodTipoCambioProveedor"], "DVE")

    def test_una_ficha_en_metros_nace_con_la_clase_metros(self):
        self.assertEqual(alta.clase_para_alta("metro", MODELO), "MTS")
        payload = alta.armar_alta(MODELO, codigo="1411050", descripcion="Tubuladura", subrubro="1411", clase="MTS")
        self.assertEqual(payload["Clase_Codigo"], "MTS")
        # En unidades conserva la clase del modelo.
        self.assertIsNone(alta.clase_para_alta("unidad", MODELO))
        self.assertEqual(alta.armar_alta(MODELO, codigo="1501006", descripcion="Filtro", subrubro="1501")["Clase_Codigo"], "UNI")

    def test_una_ficha_en_unidades_no_copia_un_modelo_en_metros(self):
        with self.assertRaises(ValidationError) as ctx:
            alta.clase_para_alta("unidad", articulo("MO002", Clase_Codigo="MTS"))
        self.assertIn("no se cuenta en unidades", str(ctx.exception.detail))

    def test_ok_con_un_mensaje_en_los_datos_es_un_rechazo(self):
        motivo = "El código de moneda del precio del proveedor del artículo no puede ser vacio o nulo."
        self.assertEqual(alta.mensaje_de_rechazo({"Resultado": "OK", "DatosJSON": json.dumps(motivo)}), motivo)
        self.assertEqual(alta.mensaje_de_rechazo({"Resultado": "OK", "DatosJSON": '"OK"'}), "")
        self.assertEqual(alta.mensaje_de_rechazo({"Resultado": "OK", "DatosJSON": ""}), "")

    def test_busca_codigos_con_espacios_y_rechaza_variantes(self):
        self.assertIs(alta.articulo_unico([MODELO], "mo001"), MODELO)
        self.assertIsNone(alta.articulo_unico([MODELO], "1501006"))
        with self.assertRaises(ValidationError):
            alta.articulo_unico([articulo("MO001", Art_CodElemento1="A")], "MO001")


@override_settings(BEJERMAN_REPUESTOS_ALTA_ENABLED=True)
class CrearAltaTests(SimpleTestCase):
    def setUp(self):
        self.query_rows = []
        self.addCleanup(patch.stopall)
        patch.object(alta, "validate_repuestos_environment", return_value="PROD").start()
        patch.object(alta, "stock_lock", side_effect=lambda: nullcontext()).start()
        patch.object(alta.transaction, "atomic", side_effect=lambda: nullcontext()).start()
        patch.object(alta, "_ficha", side_effect=lambda *args, **kwargs: dict(FICHA)).start()
        patch.object(alta, "query", side_effect=self.fake_query).start()
        patch.object(alta, "execute").start()
        patch.object(alta.time, "sleep").start()
        self.cerrar = patch.object(alta, "_cerrar").start()
        self.vincular = patch.object(alta, "_vincular", return_value=("confirmado", "ok")).start()

    def fake_query(self, sql, params=None, one=False):
        self.query_rows.append(sql)
        if "INSERT INTO repuestos_altas_bejerman" in sql:
            return {"id": 31}
        return None

    def crear(self, client, **data):
        body = {"modelo": "MO001", "huella": alta.huella_modelo(MODELO), "descripcion": "Filtro de entrada"}
        body.update(data)
        with patch.object(alta, "_cliente", return_value=client):
            return alta.crear(7, body, 9)

    def test_crea_verifica_y_vincula(self):
        creado = articulo("1501006", "Filtro de entrada")
        client = FakeClient([MODELO], [MODELO, creado])
        self.assertEqual(self.crear(client), ("confirmado", "ok"))
        self.assertEqual(len(client.operaciones), 1)
        circuito, operacion, payload = client.operaciones[0]
        self.assertEqual((circuito, operacion, payload["Art_CodGenerico"]), ("TABLAS", "AltaArticulo", "1501006"))
        self.assertTrue(any("'enviando'" in sql for sql in self.query_rows))
        self.vincular.assert_called_once()
        self.assertEqual(self.vincular.call_args.args[2], creado)

    def test_no_envia_si_el_codigo_ya_existe(self):
        client = FakeClient([MODELO, articulo("1501006")])
        with self.assertRaises(ValidationError) as ctx:
            self.crear(client)
        self.assertIn("ya existe en Bejerman", str(ctx.exception.detail))
        self.assertEqual(client.operaciones, [])

    def test_no_envia_si_el_modelo_cambio(self):
        client = FakeClient([MODELO])
        with self.assertRaises(ValidationError):
            self.crear(client, huella="otra")
        self.assertEqual(client.operaciones, [])

    def test_no_envia_con_un_alta_pendiente(self):
        client = FakeClient([MODELO])
        with patch.object(alta, "query", side_effect=lambda sql, params=None, one=False: {"id": 30}):
            with self.assertRaises(ValidationError):
                self.crear(client)
        self.assertEqual(client.operaciones, [])

    def test_rechazo_de_bejerman_permite_reintentar(self):
        client = FakeClient([MODELO], error=BejermanSdkResponseError("Proveedor inexistente"))
        with self.assertRaises(ValidationError) as ctx:
            self.crear(client)
        self.assertIn("Proveedor inexistente", str(ctx.exception.detail))
        self.cerrar.assert_called_once_with(31, "rechazado", "Proveedor inexistente")
        self.vincular.assert_not_called()

    def test_ok_con_el_rechazo_en_los_datos_no_queda_incierto(self):
        motivo = "El código de moneda del precio del proveedor del artículo no puede ser vacio o nulo."
        client = FakeClient([MODELO], respuesta={"Resultado": "OK", "DatosJSON": json.dumps(motivo)})
        with self.assertRaises(ValidationError) as ctx:
            self.crear(client)
        self.assertIn(motivo, str(ctx.exception.detail))
        self.cerrar.assert_called_once_with(31, "rechazado", motivo)
        self.vincular.assert_not_called()

    def test_servicio_caido_no_llega_a_enviar(self):
        client = FakeClient([MODELO], error=BejermanSdkTransportUnavailable("HTTP 500"))
        with self.assertRaises(ValidationError):
            self.crear(client)
        self.assertEqual(self.cerrar.call_args.args[:2], (31, "rechazado"))

    def test_timeout_queda_incierto_y_no_se_repite(self):
        client = FakeClient([MODELO], error=BejermanSdkUnavailable("Read timed out"))
        estado, _ = self.crear(client)
        self.assertEqual(estado, "incierto")
        self.assertEqual(len(client.operaciones), 1)
        self.assertEqual(self.cerrar.call_args.args[:2], (31, "incierto"))
        self.vincular.assert_not_called()

    def test_ok_sin_el_articulo_en_el_maestro_queda_incierto(self):
        client = FakeClient([MODELO])
        estado, _ = self.crear(client)
        self.assertEqual(estado, "incierto")
        self.assertEqual(self.cerrar.call_args.args[:2], (31, "incierto"))

    @override_settings(BEJERMAN_REPUESTOS_ALTA_ENABLED=False)
    def test_interruptor_apagado(self):
        client = FakeClient([MODELO])
        with self.assertRaises(ValidationError):
            self.crear(client)
        self.assertEqual(client.operaciones, [])

    def test_descripcion_larga_se_rechaza(self):
        client = FakeClient([MODELO])
        with self.assertRaises(ValidationError):
            self.crear(client, descripcion="x" * 51)
        self.assertEqual(client.operaciones, [])


class VerificarAltaTests(SimpleTestCase):
    def verificar(self, pendiente, catalogo):
        with patch.object(alta, "query", return_value=pendiente), \
             patch.object(alta, "_cliente", return_value=FakeClient(catalogo)), \
             patch.object(alta, "_vincular", return_value=("confirmado", "ok")) as vincular, \
             patch.object(alta, "_cerrar") as cerrar:
            return alta.verificar(7, 9), vincular, cerrar

    def test_vincula_si_bejerman_lo_registro(self):
        resultado, vincular, _ = self.verificar({"id": 31, "codigo": "1501006", "segundos": 30}, [articulo("1501006")])
        self.assertEqual(resultado, ("confirmado", "ok"))
        vincular.assert_called_once()

    def test_espera_antes_de_darla_por_no_creada(self):
        with self.assertRaises(ValidationError):
            self.verificar({"id": 31, "codigo": "1501006", "segundos": 30}, [MODELO])

    def test_sin_el_articulo_despues_de_la_espera_permite_reintentar(self):
        resultado, vincular, cerrar = self.verificar({"id": 31, "codigo": "1501006", "segundos": 600}, [MODELO])
        self.assertEqual(resultado[0], "rechazado")
        vincular.assert_not_called()
        self.assertEqual(cerrar.call_args.args[:2], (31, "rechazado"))


class AltaVistasTests(SimpleTestCase):
    def test_las_vistas_guardan_el_intento_fuera_de_la_transaccion_del_pedido(self):
        from service.views.repuestos_unificados_views import RepuestoAltaBejermanVerificarView, RepuestoAltaBejermanView
        for view in (RepuestoAltaBejermanView, RepuestoAltaBejermanVerificarView):
            self.assertIn("default", view.as_view()._non_atomic_requests)
