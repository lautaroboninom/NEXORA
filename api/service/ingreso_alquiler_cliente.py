"""Un equipo que vuelve de alquiler entra a nombre del cliente que lo tiene alquilado.

El 16/11/2026 salió un RDA a nombre de SIED con un concentrador (MG 1490) que la ficha daba
alquilado a SIMPLE SALUD. Fue en un alta en lote: al buscar el segundo equipo, la pantalla
reemplazó el cliente del remito por el de esa otra ficha y nada en el backend lo frenó. El
remito fue al cliente equivocado y, al guardar, la ficha del MG 1490 quedó a nombre de SIED.

La validación previa del alta (individual y en lote) usa esto para frenar el remito cuando un
equipo figura alquilado a otro cliente. La comparación es por nombre, porque `alquiler_a` es
texto libre: no importan mayúsculas, tildes, puntuación ni la forma societaria («S.A.», «SRL»,
«S.A.C.I.F.I.A.»), y alcanza con que un nombre sea el comienzo del otro, palabra por palabra
(«GRIFFO DAMIAN» y «GRIFFO DAMIAN EZEQUIEL», o el código «SIMPLE» y «SIMPLE SALUD SA»).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable

_FORMA_SOCIETARIA = re.compile(r"^(SA|SAS|SAU|SRL|SH|SC|SCA|SACI\w*|SAIC\w*|LTDA|INC|LLC)$")

# Con menos letras, un código corto podría coincidir con la primera palabra de otra empresa.
_MINIMO_LETRAS_COINCIDENCIA = 3


def nombre_cliente_tokens(value: Any) -> tuple[str, ...]:
    """Las palabras que identifican a un cliente, sin tildes, puntuación ni forma societaria."""

    texto = unicodedata.normalize("NFD", str(value or ""))
    texto = "".join(char for char in texto if unicodedata.category(char) != "Mn").upper()
    crudos = [re.sub(r"[^A-Z0-9]", "", parte) for parte in texto.split()]
    # «S. A.» o «S R L» llegan partidos en letras sueltas: se juntan antes de buscar la forma
    # societaria, para que no queden como palabras del nombre.
    palabras: list[str] = []
    letras = ""
    for token in (item for item in crudos if item):
        if len(token) == 1:
            letras += token
            continue
        if letras:
            palabras.append(letras)
            letras = ""
        palabras.append(token)
    if letras:
        palabras.append(letras)
    return tuple(palabra for palabra in palabras if not _FORMA_SOCIETARIA.match(palabra))


def es_mismo_cliente(nombre_alquiler: Any, nombres_cliente: Iterable[Any]) -> bool:
    """True si el nombre anotado en el alquiler corresponde a alguno de los nombres del cliente."""

    alquiler = nombre_cliente_tokens(nombre_alquiler)
    if not alquiler:
        return True
    for nombre in nombres_cliente:
        cliente = nombre_cliente_tokens(nombre)
        if not cliente:
            continue
        corto, largo = sorted((alquiler, cliente), key=len)
        if largo[: len(corto)] == corto and len("".join(corto)) >= _MINIMO_LETRAS_COINCIDENCIA:
            return True
    return False


def alquiler_de_otro_cliente(context: dict[str, Any], nombres_cliente: Iterable[Any]) -> str:
    """El cliente al que figura alquilado el equipo, si no es el del remito; si no, ''."""

    if not context.get("alquilado"):
        return ""
    alquiler_a = " ".join(str(context.get("alquiler_a") or "").split())
    if not alquiler_a or es_mismo_cliente(alquiler_a, nombres_cliente):
        return ""
    return alquiler_a
