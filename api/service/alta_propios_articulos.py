"""El artículo de Bejerman en el alta de equipos propios, sin Django.

El alta arranca por el artículo, como cuando se busca la referencia de Bejerman de un modelo en el
catálogo: se escribe el código o parte de la descripción y se elige de la lista. Con el artículo
elegido, el equipo de NEXORA sale de la asociación guardada en esa empresa o lo indica el operador.

Acá vive lo que no necesita base ni SDK —qué artículos coinciden con lo escrito, en qué orden,
cuántas unidades tiene cada uno en el depósito de origen y dónde está una serie del artículo
elegido—, para poder probarlo sin levantar Django.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable

_NO_ALFANUMERICO = re.compile(r"[^a-z0-9]+")


def normalizar(texto: Any) -> str:
    """Minúsculas, sin acentos y con todo lo que no es letra o número convertido en espacio."""
    sin_acentos = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return _NO_ALFANUMERICO.sub(" ", sin_acentos.lower()).strip()


def clave_articulo(codigo: Any) -> str:
    return str(codigo or "").strip().upper()


def _cantidad(row: dict[str, Any]) -> float:
    valor = row.get("availableQuantity")
    if valor is None:
        valor = row.get("realQuantity")
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def contar_stock_por_articulo(stock_rows: Iterable[dict[str, Any]], prefijo: str) -> dict[str, int]:
    """Unidades con stock por artículo de equipo, a partir del volcado de stock de un depósito.

    Un equipo es una partida (su número de serie), así que se cuentan partidas, no cantidades.
    """
    pref = clave_articulo(prefijo)
    conteo: dict[str, int] = {}
    for row in stock_rows or []:
        codigo = clave_articulo(row.get("articleCode"))
        if not codigo or not codigo.startswith(pref):
            continue
        if not str(row.get("partida") or "").strip() or _cantidad(row) <= 0:
            continue
        conteo[codigo] = conteo.get(codigo, 0) + 1
    return conteo


def _detalle(item: dict[str, Any], codigo: str, nombre: str) -> str:
    # El catálogo mapeado arma `description` como "<descripción adicional o nombre> Código <código>";
    # sin ese sufijo, si no repite el nombre, es la descripción adicional del artículo.
    descripcion = str(item.get("description") or "").strip()
    sufijo = f"Código {codigo}"
    if descripcion.upper().endswith(sufijo.upper()):
        descripcion = descripcion[: -len(sufijo)].strip()
    return "" if normalizar(descripcion) == normalizar(nombre) else descripcion


def buscar_articulos_equipo(
    catalogo: Iterable[dict[str, Any]],
    consulta: Any,
    *,
    prefijo: str,
    stock_por_articulo: dict[str, int] | None = None,
    limite: int = 30,
) -> list[dict[str, Any]]:
    """Artículos de equipo que coinciden con lo escrito, en el orden en que conviene mostrarlos.

    Cada palabra escrita tiene que aparecer en el código o en la descripción ("b30 bmc" encuentra
    "BPAP G3 B30VT BMC"). Sin texto se listan sólo los que tienen unidades en el depósito de
    origen: es lo que se puede dar de alta. Primero el código exacto, después los códigos que
    empiezan con lo escrito y, entre el resto, los que más unidades tienen en el depósito.
    """
    pref = clave_articulo(prefijo)
    stock = stock_por_articulo or {}
    palabras = normalizar(consulta).split()
    codigo_buscado = clave_articulo(consulta).replace(" ", "")
    encontrados = []
    for item in catalogo or []:
        original = str(item.get("code") or "").strip()
        codigo = clave_articulo(original)
        if not codigo or not codigo.startswith(pref):
            continue
        nombre = str(item.get("name") or "").strip()
        detalle = _detalle(item, original, nombre)
        unidades = int(stock.get(codigo, 0))
        if palabras:
            texto = normalizar(f"{codigo} {nombre} {detalle}")
            if not all(palabra in texto for palabra in palabras):
                continue
        elif unidades <= 0:
            continue
        if codigo_buscado and codigo == codigo_buscado:
            prioridad = 0
        elif codigo_buscado and codigo.startswith(codigo_buscado):
            prioridad = 1
        else:
            prioridad = 2
        encontrados.append(
            (
                (prioridad, -unidades, codigo),
                # El código va como figura en Bejerman: es el que se guarda en la asociación y el que
                # viaja en los comprobantes. Las comparaciones usan `clave_articulo`.
                {"article_code": original, "nombre": nombre or original, "detalle": detalle, "stock_origen": unidades},
            )
        )
    encontrados.sort(key=lambda par: par[0])
    return [item for _, item in encontrados[: max(1, int(limite or 1))]]


def ubicar_articulo(
    renglones: Iterable[dict[str, Any]], articulo: Any, origen: str, destino: str
) -> tuple[bool, bool, list[str], str]:
    """Dónde tiene stock una serie del artículo elegido.

    Devuelve (en origen, en destino, otros artículos, código como figura en Bejerman). `renglones`
    son los de esa serie en los dos depósitos. "Otros artículos" son los códigos con los que la serie
    figura y que no son el elegido: sirven para explicar por qué no se la encontró.
    """
    clave = clave_articulo(articulo)
    en_origen = en_destino = False
    otros: set[str] = set()
    codigo_real = ""
    for renglon in renglones or []:
        original = str(renglon.get("article_code") or "").strip()
        codigo = clave_articulo(original)
        if codigo != clave:
            if codigo:
                otros.add(original)
            continue
        codigo_real = codigo_real or original
        deposito = clave_articulo(renglon.get("deposito"))
        en_origen = en_origen or deposito == clave_articulo(origen)
        en_destino = en_destino or deposito == clave_articulo(destino)
    return en_origen, en_destino, sorted(otros), codigo_real
