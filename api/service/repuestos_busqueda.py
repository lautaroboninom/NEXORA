"""Búsqueda de repuestos por texto, tolerante a cómo se escribió el nombre.

La usan la carga técnica (sobre el catálogo de NEXORA, en SQL) y la búsqueda en el maestro
de Bejerman (en Python), con las mismas reglas:

- cada palabra se busca por separado, sin importar mayúsculas, acentos ni el separador
  decimal: «bateria 3.6v» encuentra «BATERÍA 3,6V»;
- para sugerir parecidos, los números se comparan como números: «80mAh» coincide con
  «80mA», pero no con «180» ni con «8,80».
"""
import re
import unicodedata

# Palabras que no sirven para encontrar un repuesto parecido.
PALABRAS_VACIAS = {'para', 'con', 'del', 'las', 'los', 'por', 'sin', 'una', 'uno', 'unas', 'unos'}

_ACENTOS = 'áéíóúüñçàèìòùâêîôûÁÉÍÓÚÜÑÇÀÈÌÒÙÂÊÎÔÛ'
_SIN_ACENTOS = 'aeiouuncaeiouaeiouAEIOUUNCAEIOUAEIOU'
_DECIMAL = re.compile(r'(?<=\d)[.,](?=\d)')
_NUMERO = re.compile(r'^(\d+)(?:[.,](\d+))?')
_BORDES = '()[]{}.,;:"\'¿?¡!'


def sql_plano(columna):
    """Expresión SQL equivalente a plano(): primero saca los acentos (también los de las
    mayúsculas, porque lower() no las convierte con un LC_CTYPE C) y después pasa a minúsculas."""
    return f"lower(translate({columna},'{_ACENTOS}','{_SIN_ACENTOS}'))"


def plano(texto):
    sin_marcas = ''.join(ch for ch in unicodedata.normalize('NFKD', str(texto or '')) if not unicodedata.combining(ch))
    return sin_marcas.lower()


def palabras(texto, maximo=10):
    return plano(texto).split()[:maximo]


def variantes(palabra):
    """La palabra con el separador decimal como punto y como coma: «3.6v» y «3,6v»."""
    return sorted({palabra, _DECIMAL.sub('.', palabra), _DECIMAL.sub(',', palabra)})


def patron_numero(clave):
    """Regex del número con que empieza la clave, válida en Python y en PostgreSQL; None si
    la clave no empieza con un número. No coincide dentro de otro número."""
    match = _NUMERO.match(clave)
    if not match:
        return None
    entero, decimales = match.groups()
    cuerpo = entero + (f'[.,]{decimales}' if decimales else '')
    return f'(?<![0-9])(?<![0-9][.,]){cuerpo}(?![.,]?[0-9])'


def claves_parecido(lista):
    """Las palabras que cuentan para un parecido, cada una con su patrón numérico (o None)."""
    claves = []
    for palabra in lista:
        clave = palabra.strip(_BORDES)
        if len(clave) >= 3 and clave not in PALABRAS_VACIAS and clave not in (c for c, _ in claves):
            claves.append((clave, patron_numero(clave)))
    return claves


def minimo_parecido(claves):
    return min(2, len(claves))


def coincide(palabra, texto_plano):
    return any(variante in texto_plano for variante in variantes(palabra))


def puntaje(claves, texto_plano):
    """Cuántas claves aparecen en el texto (ya pasado por plano()). Una clave que empieza con
    un número se compara sólo como número: como texto, «3,6v» estaría dentro de «13,6v»."""
    return sum(1 for clave, numero in claves
               if (re.search(numero, texto_plano) if numero else coincide(clave, texto_plano)))
