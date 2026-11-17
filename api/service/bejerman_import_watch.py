"""¿Está trabada una importación del SDK de Bejerman?

El 21/10/2026 el RT de la OE-00675 dio «Read timed out» a los 30 segundos. Bejerman no
estaba lento: el importador del SDK había quedado esperando un lock de SQL Server que
retenía un reporte Crystal del generador de PDF, colgado desde las 08:43 con el RIS
00004-00005504 (52 renglones en un formulario de 22). La importación siguió viva adentro
de Bejerman y terminó creando el RT 00004-00005520 a las 11:15, cuando se liberó el lock.
En el medio, un operador sin forma de saberlo marcó la emisión como «no se emitió» y la
orden quedó libre para emitirse otra vez: el camino directo a un remito duplicado.

Este módulo arma la consulta a las vistas de SQL Server que muestra esas importaciones
trabadas, resume lo que devuelve y redacta lo que NEXORA le dice al operador. Sin imports
de Django a propósito: es lógica pura y se prueba con Python pelado.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping

# Una importación normal del SDK tarda entre 2 y 6 segundos (LOG_SDK desde junio de 2026).
STUCK_IMPORT_MIN_SECONDS = 20
# Así se presenta en SQL Server la conexión del SDK, que corre dentro de IIS.
SDK_PROGRAM_NAME = "Internet Information Services"
_WRITE_COMMANDS = ("INSERT", "UPDATE", "DELETE", "MERGE", "BULK INSERT", "SELECT INTO")

# Cortes con el pedido ya enviado: el comprobante pudo haberse creado igual, así que no
# describen un rechazo de los datos sino del transporte.
TRANSPORT_FAILURE_MARKERS = (
    "read timed out",
    "timed out",
    "timeout",
    "connection aborted",
    "connection reset",
    "reset by peer",
    "remotedisconnected",
    "remote end closed",
    "max retries exceeded",
    "failed to establish",
    "connection refused",
)


def _plain(value: Any) -> str:
    """Texto comparable: sin tildes, en minúsculas y con los espacios colapsados."""

    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", text).strip().lower()


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _int(value: Any) -> int | None:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def is_transport_failure_message(message: Any) -> bool:
    """¿El error dice que se cortó la comunicación, y no que Bejerman rechazó el comprobante?"""

    text = _plain(message)
    return bool(text) and any(marker in text for marker in TRANSPORT_FAILURE_MARKERS)


def stuck_import_sql(min_seconds: int = STUCK_IMPORT_MIN_SECONDS) -> str:
    """Pedidos del SDK que llevan más de `min_seconds` escribiendo o esperando a otro.

    Corre sobre la base de la empresa (`DB_ID()`), así que el SDK de prueba, que escribe
    en las bases `SBDP*`, no se confunde con el de producción. De quien bloquea se trae el
    programa y desde cuándo está ocupado: es lo que hace falta para saber qué destrabar.
    """

    seconds = max(1, int(min_seconds))
    commands = ", ".join(f"'{command}'" for command in _WRITE_COMMANDS)
    return f"""
SET NOCOUNT ON;
SELECT TOP 5
  CAST(r.session_id AS varchar(10)) AS spid,
  LTRIM(RTRIM(r.command)) AS command,
  CAST(DATEDIFF(second, r.start_time, GETDATE()) AS varchar(20)) AS seconds,
  CONVERT(varchar(19), r.start_time, 120) AS started_at,
  COALESCE(r.wait_type, '') AS wait_type,
  CAST(COALESCE(r.blocking_session_id, 0) AS varchar(10)) AS blocking_spid,
  COALESCE(bs.program_name, '') AS blocking_program,
  COALESCE(CONVERT(varchar(19), br.start_time, 120), '') AS blocking_since
FROM sys.dm_exec_requests r
JOIN sys.dm_exec_sessions s ON s.session_id = r.session_id
LEFT JOIN sys.dm_exec_sessions bs ON bs.session_id = r.blocking_session_id
LEFT JOIN sys.dm_exec_requests br ON br.session_id = r.blocking_session_id
WHERE s.program_name = '{SDK_PROGRAM_NAME}'
  AND r.database_id = DB_ID()
  AND (r.command IN ({commands}) OR r.blocking_session_id > 0)
  AND DATEDIFF(second, r.start_time, GETDATE()) >= {seconds}
ORDER BY r.start_time;
""".strip()


def summarize_stuck_imports(rows: Iterable[Mapping[str, Any]] | None) -> dict[str, Any] | None:
    """La importación trabada más vieja, con quién la bloquea; None si no hay ninguna."""

    items: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        seconds = _int(row.get("seconds"))
        if seconds is None:
            continue
        blocking_spid = _int(row.get("blocking_spid")) or 0
        items.append(
            {
                "spid": _int(row.get("spid")),
                "command": _clean(row.get("command")).upper(),
                "seconds": seconds,
                "startedAt": _clean(row.get("started_at")),
                "waitType": _clean(row.get("wait_type")),
                "blockingSpid": blocking_spid or None,
                "blockingProgram": _clean(row.get("blocking_program")) if blocking_spid else "",
                "blockingSince": _clean(row.get("blocking_since")) if blocking_spid else "",
            }
        )
    if not items:
        return None
    oldest = max(items, key=lambda item: item["seconds"])
    return {**oldest, "count": len(items)}


def _clock(value: Any) -> str:
    """«2026-10-21 10:34:09» → «10:34»."""

    match = re.search(r"(\d{1,2}):(\d{2})", _clean(value))
    return f"{int(match.group(1)):02d}:{match.group(2)}" if match else ""


def _duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} segundos" if seconds != 1 else "1 segundo"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minutos" if minutes != 1 else "1 minuto"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def stuck_import_message(info: Mapping[str, Any] | None) -> str:
    """Lo que necesita saber el operador: que Bejerman sigue procesando, y qué lo traba."""

    if not info:
        return ""
    seconds = _int(info.get("seconds")) or 0
    since = _clock(info.get("startedAt"))
    text = "Bejerman tiene una importación del SDK trabada"
    text += f" desde las {since} (hace {_duration(seconds)})" if since else f" hace {_duration(seconds)}"
    blocking_spid = _int(info.get("blockingSpid"))
    if blocking_spid:
        program = _clean(info.get("blockingProgram")) or "otro proceso"
        text += f", esperando a «{program}» (sesión {blocking_spid}"
        blocking_since = _clock(info.get("blockingSince"))
        text += f", ocupada desde las {blocking_since})" if blocking_since else ")"
    text += (
        ". Mientras siga así, el comprobante puede terminar de entrar en cualquier momento: no se "
        "puede dar por no emitido ni volver a emitirlo. Hay que destrabar Bejerman (avisar a "
        "sistemas) y después usar «Verificar en Bejerman»."
    )
    return text
