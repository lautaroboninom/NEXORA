"""Unidad de medida de los repuestos: la del stock y la que se carga en las órdenes.

NEXORA guarda las cantidades en la unidad del stock, igual que Bejerman: un repuesto en
metros se reserva, se consume y se cuenta en metros. Sólo la pantalla y los textos lo pasan
a centímetros, que es como el técnico mide una tubuladura. Este módulo no importa Django.
"""
from decimal import Decimal, InvalidOperation

UNIDAD = 'unidad'
METRO = 'metro'
KILO = 'kilo'
CENTIMETRO = 'cm'

# Unidad del stock -> unidad en que se carga en la orden y cuántas de esas entran en una.
UNIDADES = {
    UNIDAD: {'carga': UNIDAD, 'factor': Decimal(1), 'simbolo_stock': '', 'simbolo_carga': ''},
    METRO: {'carga': CENTIMETRO, 'factor': Decimal(100), 'simbolo_stock': 'm', 'simbolo_carga': 'cm'},
    KILO: {'carga': KILO, 'factor': Decimal(1), 'simbolo_stock': 'kg', 'simbolo_carga': 'kg'},
}
UNIDADES_STOCK = tuple(UNIDADES)
# El técnico pide un repuesto que todavía no está en el catálogo por unidades o por largo.
UNIDADES_SOLICITUD = (UNIDAD, CENTIMETRO)

# UM1 de la clase del artículo en Bejerman (UniMed.ume_Cod).
_BEJERMAN_UM1 = {'MT': METRO, 'KG': KILO}
# Clases de artículo de Bejerman SEPID con esas unidades (ClasArt, leídas el 26/11/2026):
# «MTS» (Metros, UM1 MT) y «XKG» (x Kilos, UM1 KG), ninguna con segunda unidad.
CLASE_POR_UNIDAD = {METRO: 'MTS', KILO: 'XKG'}
_UNIDAD_POR_CLASE = {clase: unidad for unidad, clase in CLASE_POR_UNIDAD.items()}


def normalizar(unidad):
    value = str(unidad or '').strip().lower()
    return value if value in UNIDADES else UNIDAD


def desde_bejerman(um1):
    """Unidad del stock según la UM1 de la clase del artículo: MT es metro y KG, kilo."""
    return _BEJERMAN_UM1.get(str(um1 or '').strip().upper(), UNIDAD)


def desde_clase(clase):
    """Unidad del stock según el código de clase del artículo, cuando no se tiene su UM1."""
    return _UNIDAD_POR_CLASE.get(str(clase or '').strip().upper(), UNIDAD)


def unidad_de_carga(unidad):
    return UNIDADES[normalizar(unidad)]['carga']


def simbolo_stock(unidad):
    return UNIDADES[normalizar(unidad)]['simbolo_stock']


def _decimal(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('La cantidad no es un número válido.') from None
    if not number.is_finite():
        raise ValueError('La cantidad no es un número válido.')
    return number


def a_carga(cantidad, unidad):
    """Cantidad guardada en la unidad del stock, en la unidad de carga: 0,07 m son 7 cm."""
    return _decimal(cantidad) * UNIDADES[normalizar(unidad)]['factor']


def compatibles(unidad_cargada, unidad_repuesto):
    """Un largo en cm sólo vale para un repuesto en metros; unidades, para el resto."""
    cargada = str(unidad_cargada or UNIDAD).strip().lower()
    if normalizar(unidad_repuesto) == METRO:
        return cargada == CENTIMETRO
    return cargada in (UNIDAD, KILO)


def a_stock(cantidad, unidad_cargada, unidad_repuesto):
    """Cantidad cargada en la orden, en la unidad del stock del repuesto: 7 cm son 0,07 m.

    Devuelve None si las unidades no son compatibles: una cantidad en unidades no dice
    cuántos centímetros lleva un repuesto que se mide por largo, ni al revés."""
    if not compatibles(unidad_cargada, unidad_repuesto):
        return None
    number = _decimal(cantidad)
    unidad = normalizar(unidad_repuesto)
    if unidad == METRO and number != number.to_integral_value():
        raise ValueError('Indicá el largo en centímetros enteros.')
    return number / UNIDADES[unidad]['factor']


def formato(numero):
    """Número sin ceros de más y con coma decimal: 7, 0,5, 100."""
    value = _decimal(numero).normalize()
    return format(value, 'f').replace('.', ',')


def texto_cantidad(cantidad, unidad):
    """La cantidad guardada como la lee una persona: «7 cm», «0,5 kg» o «2»."""
    unidad = normalizar(unidad)
    simbolo = UNIDADES[unidad]['simbolo_carga']
    texto = formato(a_carga(cantidad, unidad))
    return f'{texto} {simbolo}' if simbolo else texto


def cantidad_um2(cantidad, tiene_um2):
    """Segunda unidad de un movimiento a Bejerman.

    Con factor 1 la UM2 es igual a la UM1. Una clase sin segunda unidad (Metros, Kilos)
    la registra en cero; si todavía no se leyó la clase, se conserva la UM1."""
    return Decimal(0) if tiene_um2 is False else _decimal(cantidad)
