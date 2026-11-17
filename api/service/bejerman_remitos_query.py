"""Búsqueda y caché breve para la consulta de remitos, sin escrituras en Bejerman."""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections import OrderedDict
from concurrent.futures import Future
from typing import Any, Callable


QUERY_CACHE_SECONDS = 45
QUERY_CACHE_ENTRIES = 16
_DOCUMENT_SEARCH = re.compile(
    r"(?:(RT|RD|RTA|RTN|RSS|RIS|RDA|RDN)\s+)?(?:([A-Z])\s+)?(\d{1,5})\s*-\s*(\d{4,10})",
    re.IGNORECASE,
)
# El número solo («4404», «RSS 4404»): sin el punto de venta igual acota a unos pocos
# comprobantes (en SEPID, 00004404 es una FC del punto 00002 y un RIS del 00004).
_NUMBER_SEARCH = re.compile(
    r"(?:(RT|RD|RTA|RTN|RSS|RIS|RDA|RDN)\s+)?(?:([A-Z])\s+)?(\d{1,8})",
    re.IGNORECASE,
)
# El SDK arma el SQL con el valor del filtro: no se le pasan comillas ni comodines de LIKE.
_UNSAFE_TERM_CHARS = re.compile(r"[^0-9A-Za-zÑñ.&/#-]+")


def parse_remito_search(value: Any) -> dict[str, str] | None:
    """Reconoce un número completo o sólo su número, también sin ceros, tipo o letra."""
    text = str(value or "").strip()
    match = _DOCUMENT_SEARCH.fullmatch(text)
    if match:
        tipo, letter, point, number = match.groups()
    else:
        match = _NUMBER_SEARCH.fullmatch(text)
        if not match:
            return None
        tipo, letter, number = match.groups()
        point = ""
    return {
        "type": (tipo or "").upper(),
        "letter": (letter or "").upper(),
        "point": point.zfill(5) if point else "",
        "number": number.zfill(8),
    }


def remito_search_terms(value: Any) -> list[str]:
    """Palabras para filtrar la razón social en Bejerman.

    Van sin tildes porque la base distingue acentos y casi todas las razones sociales
    están cargadas sin ellos; la ñ se conserva porque es otra letra.
    """
    decomposed = unicodedata.normalize("NFD", str(value or ""))
    kept = "".join(ch for ch in decomposed if not unicodedata.combining(ch) or ch == "̃")
    text = _UNSAFE_TERM_CHARS.sub(" ", unicodedata.normalize("NFC", kept))
    return [term for term in text.split() if term.strip(".&/#-")]


def remito_matches_document_search(item: dict[str, Any], document: dict[str, str]) -> bool:
    """Compara las partes, sin depender de los ceros o espacios del texto visible."""
    return (
        (not document["type"] or str(item.get("type") or "").upper() == document["type"])
        and (not document["letter"] or str(item.get("letter") or "").upper() == document["letter"])
        and (not document["point"] or str(item.get("pointOfSale") or "").strip().zfill(5) == document["point"])
        and str(item.get("number") or "").strip().zfill(8) == document["number"]
    )


class RemitosQueryCache:
    """Caché acotada por proceso, con una sola descarga por clave simultánea.

    La clave debe incluir usuario, empresa y filtros enviados al SDK. Los resultados
    parciales no se guardan: una falla no debe ocultar una recuperación posterior.
    """

    def __init__(self):
        self._entries: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
        self._loading: dict[tuple, Future] = {}
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def get_or_load(
        self,
        key: tuple,
        producer: Callable[[], Any],
        *,
        force_refresh: bool = False,
    ) -> tuple[Any, bool]:
        with self._lock:
            now = time.monotonic()
            for expired in [key for key, (created, _) in self._entries.items() if now - created >= QUERY_CACHE_SECONDS]:
                self._entries.pop(expired, None)
            if not force_refresh and key in self._entries:
                _, value = self._entries[key]
                self._entries.move_to_end(key)
                return value, True
            pending = self._loading.get(key)
            owner = pending is None
            if owner:
                if force_refresh:
                    self._entries.pop(key, None)
                pending = Future()
                self._loading[key] = pending
        if not owner:
            return pending.result(), True
        try:
            value = producer()
            with self._lock:
                if not value[1]:  # (respuestas, errores parciales, fecha de consulta)
                    self._entries[key] = (time.monotonic(), value)
                    self._entries.move_to_end(key)
                    while len(self._entries) > QUERY_CACHE_ENTRIES:
                        self._entries.popitem(last=False)
                pending.set_result(value)
            return value, False
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._lock:
                self._loading.pop(key, None)


remitos_query_cache = RemitosQueryCache()
