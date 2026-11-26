"""Descripción con la que se dio de alta un alquiler en Bejerman.

La consulta de cobranzas de equipos en alquiler suma los renglones de comprobante
(`SegDetV.sdv_CantUM1`) con operación ALQ y agrupa por cliente, artículo,
**descripción del renglón** y partida. Si la baja (RDA) lleva un texto distinto al
del alta, el +1 y el -1 quedan en dos filas: el equipo sigue figurando en poder del
cliente y al lado aparece una fila en -1.

Pasó desde el 19/10/2026, cuando el RDA empezó a salir con el rótulo de NEXORA
(tipo + marca + modelo): «BPAP BMC BPAP G3 B30VT» contra el alta «BPAP BMC G3
B30VT», «Marbel C-500A» contra «MARBEL C-500-A». Ocho renglones, corregidos a mano
el 26/11/2026 (`sql/ops/rda_descripcion_alta_20261126_aplicar.sql`).

Por eso la baja copia, literal, la descripción del renglón de alta que sigue abierto
para ese cliente, artículo y partida. El rótulo de NEXORA y el maestro de artículos
quedan como respaldo para cuando Bejerman no tiene ningún alta que citar.

El canal es el SQL directo a SAMTRONIC, como en `bejerman_remito_lookup`: el SDK no
sabe filtrar renglones por partida.

La decisión (qué renglón de alta vale) vive en funciones sin Django para poder
probarla sin el runner.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# Estados de `_remote_bejerman_sql_csv` que significan «este entorno no tiene el
# canal», no «falló»: no hay a quién preguntarle y la baja sigue como antes.
CHANNEL_NOT_CONFIGURED = frozenset({"disabled", "credentials_missing", "dependency_missing"})

# Largo de `SegDetV.sdv_Desc` (varchar(50)).
MAX_DESCRIPTION_LENGTH = 50

# Fila que la consulta devuelve siempre al final. El canal puede terminar con código 0
# y el error de SQL sólo en stderr (gotcha 1 de docs/modificaciones-directas-bejerman-sql.md,
# reproducido el 26/11/2026), y `_remote_bejerman_sql_csv` sólo mira el código: sin esta
# fila, una consulta caída se confundiría con «el equipo no tiene alta».
RESPONSE_MARKER = "__NEXORA_FIN__"


class RentalAltaLookupError(Exception):
    """No se pudo leer en Bejerman el alta del alquiler."""


def _clean(value: Any) -> str:
    return str(value or "").strip()


def alta_key(article_code: Any, partida: Any) -> tuple[str, str]:
    """Clave artículo + partida tal como agrupa SQL Server (sin mayúsculas ni blancos)."""
    return _clean(article_code).upper(), _clean(partida).upper()


def _literal(value: Any) -> str:
    # Prefijo N: sin él, SQL Server lee el literal con el codepage de la base.
    return "N'" + _clean(value).replace("'", "''") + "'"


def _number(value: Any) -> float:
    text = _clean(value).replace(",", ".")
    try:
        return float(text) if text else 0.0
    except ValueError:
        return 0.0


def build_open_alta_sql(customer_code: Any, partidas: Iterable[Any], operation: Any = "ALQ") -> str:
    """Renglones del cliente para esas partidas, agrupados como los agrupa cobranzas.

    Se agrupa por la descripción con la intercalación de la base (no distingue
    mayúsculas e ignora los blancos finales), que es lo mismo que hace la consulta
    del ERP: dos textos que ahí caen en la misma fila caen acá en el mismo grupo.

    Y, como esa consulta, sólo mira comprobantes que actualizaron stock
    (`scv_ActStock = 1`): un remito registrado sin stock no figura en la planilla
    de cobranzas, así que tampoco sirve para elegir qué texto copiar.
    """
    unique = list(dict.fromkeys(_clean(p).upper() for p in partidas if _clean(p)))
    partida_list = ", ".join(_literal(p) for p in unique)
    return f"""
SET NOCOUNT ON;
SELECT UPPER(LTRIM(RTRIM(d.sdvart_CodGen))) AS articulo,
       UPPER(LTRIM(RTRIM(d.sdvstp_Partida))) AS partida,
       RTRIM(d.sdv_Desc) AS descripcion,
       CAST(SUM(d.sdv_CantUM1) AS varchar(40)) AS saldo,
       CONVERT(varchar(19), MAX(CASE WHEN d.sdv_CantUM1 > 0 THEN c.scv_FEmision END), 126) AS ultima_alta,
       CAST(MAX(CASE WHEN d.sdv_CantUM1 > 0 THEN c.scv_ID END) AS varchar(20)) AS ultimo_alta_id
  FROM dbo.SegCabV c
  JOIN dbo.SegDetV d
    ON d.sdvemp_Codigo = c.scvemp_Codigo AND d.sdvsuc_Cod = c.scvsuc_Cod AND d.sdvscv_ID = c.scv_ID
 WHERE d.sdv_TipoIt = 'A'
   AND c.scv_ActStock = 1
   AND LTRIM(RTRIM(c.scvtop_Cod)) = {_literal(_clean(operation).upper() or "ALQ")}
   AND LTRIM(RTRIM(c.scvcli_Cod)) = {_literal(customer_code)}
   AND UPPER(LTRIM(RTRIM(d.sdvstp_Partida))) IN ({partida_list})
 GROUP BY UPPER(LTRIM(RTRIM(d.sdvart_CodGen))), UPPER(LTRIM(RTRIM(d.sdvstp_Partida))), RTRIM(d.sdv_Desc)
UNION ALL
SELECT '{RESPONSE_MARKER}', '', '', '0', NULL, NULL;
""".strip()


def choose_alta_descriptions(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str], str]:
    """Para cada artículo + partida, la descripción que tiene que copiar la baja.

    1. La del grupo que sigue abierto (saldo positivo): es la fila que cobranzas ve
       con el equipo en poder del cliente, y la que la baja tiene que saldar.
    2. Si hay más de uno abierto (pasa cuando ya se partió antes), el del alta más
       reciente.
    3. Si ninguno está abierto, el del alta más reciente: al menos la baja cae en la
       misma fila que su alta y no inventa una tercera.

    Sin ningún alta, la partida no aparece y la baja usa su respaldo de siempre.
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows or ():
        if _clean(row.get("articulo")) == RESPONSE_MARKER:
            continue
        description = str(row.get("descripcion") or "").rstrip()
        if not description.strip():
            continue
        key = alta_key(row.get("articulo"), row.get("partida"))
        groups.setdefault(key, []).append({**row, "descripcion": description})
    chosen: dict[tuple[str, str], str] = {}
    for key, candidates in groups.items():
        with_alta = [row for row in candidates if _clean(row.get("ultima_alta"))]
        open_rows = [row for row in with_alta if _number(row.get("saldo")) > 0]
        pool = open_rows or with_alta
        if not pool:
            continue
        best = max(
            pool,
            key=lambda row: (_clean(row.get("ultima_alta")), int(_number(row.get("ultimo_alta_id")))),
        )
        chosen[key] = best["descripcion"]
    return chosen


def response_complete(rows: Iterable[dict[str, Any]] | None) -> bool:
    """True si llegó la fila de cierre: la consulta corrió entera."""
    return any(_clean(row.get("articulo")) == RESPONSE_MARKER for row in rows or ())


def validate_alta_description(description: str) -> None:
    """Un texto que no se puede devolver tal cual a Bejerman no se copia."""
    if "�" in description:
        raise RentalAltaLookupError(
            f"la descripción del alta llegó con caracteres dañados ({description!r})"
        )
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise RentalAltaLookupError(
            f"la descripción del alta supera los {MAX_DESCRIPTION_LENGTH} caracteres ({description!r})"
        )


def open_alta_descriptions(
    company_key: Any,
    customer_code: Any,
    partidas: Iterable[Any],
    *,
    operation: Any = "ALQ",
) -> dict[tuple[str, str], str] | None:
    """Descripción del alta por artículo + partida, leída en Bejerman.

    Devuelve `None` si este entorno no tiene el canal SQL configurado, y lanza
    `RentalAltaLookupError` si el canal existe pero no contestó: en ese caso no se
    sabe qué texto lleva el alta y emitir igual es exactamente el error que esto
    corrige.
    """
    clean_partidas = [p for p in (_clean(item) for item in partidas or ()) if p]
    if not _clean(customer_code) or not clean_partidas:
        return {}
    from .bejerman_delivery import _remote_bejerman_sql_csv

    outcome: dict[str, Any] = {}
    rows = _remote_bejerman_sql_csv(
        build_open_alta_sql(customer_code, clean_partidas, operation),
        company_key=company_key,
        outcome=outcome,
    )
    status = outcome.get("status")
    if status in CHANNEL_NOT_CONFIGURED:
        return None
    if status != "success":
        detail = _clean(outcome.get("detail")) or _clean(status) or "sin detalle"
        raise RentalAltaLookupError(f"el canal SQL de Bejerman no respondió ({detail})")
    if not response_complete(rows):
        raise RentalAltaLookupError("la consulta a Bejerman terminó sin respuesta completa")
    chosen = choose_alta_descriptions(rows)
    for description in chosen.values():
        validate_alta_description(description)
    return chosen
