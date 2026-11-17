"""Qué remito hace falta para entregarle su equipo a un cliente desde la hoja de servicio.

Regla, en una línea: **si NEXORA dejó el equipo en el stock de Bejerman, sólo sale con un
RSS que Bejerman tenga registrado para esa partida.**

El equipo de un cliente entra a STR con el RIS, pasa a STC al liberarse y sale de STC con
el RSS. La entrega manual («Marcar ENTREGADO») aceptaba cualquier texto como remito: con
el número de la OS o un remito de papel no se emitía nada, y la unidad quedaba para
siempre en STC. El 15/10/2026 había 59 OS entregadas así con su partida todavía en STC
(caso N5161791: la OS 29353 salió con «remito» 29353 y, cuando el equipo volvió como OS
29874, Bejerman lo mostraba en STC y en STR a la vez).

El circuito completo ya existe y es la Orden de Entrega: emite el RSS, registra en
Bejerman un remito de papel del punto de venta 0001 o asocia un RSS ya emitido. Desde la
hoja de servicio queda permitido sólo lo último -cerrar con un RSS que ya existe-, que se
verifica contra Bejerman con la misma búsqueda por serie del botón «Buscar RSS en Bejerman».

No se exige nada cuando NEXORA nunca puso al equipo en Bejerman (sin serie, OS viejas sin
RIS ni transferencias): ahí cerrar sin RSS no deja ninguna unidad colgada.
"""
from __future__ import annotations

from typing import Any

from django.db import connection

from .bejerman_remito_lookup import _document_key, search_remitos_by_serial

CODE_RSS_NO_VERIFICABLE = "ENTREGA_RSS_NO_VERIFICABLE"
CODE_RSS_INVALIDO = "ENTREGA_RSS_INVALIDO"

# Transferencias que dejan (o están por dejar) la unidad en STR o STC. Una pendiente
# cuenta: el worker la va a ejecutar igual después de la entrega.
_STOCK_JOB_TYPES = ("stock_entry_str", "stock_str_to_stc", "stock_str_to_stcl")
_STOCK_JOB_STATUSES = ("pending", "running", "succeeded")


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _contexto_ingreso(ingreso_id: int) -> dict[str, Any]:
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT i.estado::text AS estado,
                   COALESCE(d.numero_serie, '') AS numero_serie,
                   COALESCE(NULLIF(TRIM(i.empresa_bejerman), ''), 'SEPID') AS empresa_bejerman,
                   (
                     COALESCE(i.remito_ingreso, '') ~* '^\\s*RIS'
                     OR EXISTS (
                       SELECT 1 FROM bejerman_ingreso_remitos r
                        WHERE r.ingreso_id = i.id AND r.status = 'generated'
                     )
                     OR EXISTS (
                       SELECT 1 FROM bejerman_sync_jobs j
                        WHERE j.ingreso_id = i.id
                          AND j.sync_type = ANY(%s)
                          AND j.status = ANY(%s)
                     )
                   ) AS en_stock_bejerman,
                   (
                     -- La orden que agrupa varias OS no lleva el ingreso en la cabecera,
                     -- sino en cada renglón (OS-29839 con la OS 29874, 15/10/2026).
                     SELECT o.order_number
                       FROM delivery_orders o
                      WHERE o.delivery_type = 'service_release'
                        AND o.status IN ('pendiente_stock', 'pendiente_armado', 'armado_pendiente_entrega')
                        AND (
                          o.ingreso_id = i.id
                          OR EXISTS (
                            SELECT 1 FROM delivery_order_items it
                             WHERE it.order_id = o.id AND it.ingreso_id = i.id
                          )
                        )
                      ORDER BY o.created_at DESC
                      LIMIT 1
                   ) AS orden_entrega
              FROM ingresos i
              JOIN devices d ON d.id = i.device_id
             WHERE i.id = %s
            """,
            [list(_STOCK_JOB_TYPES), list(_STOCK_JOB_STATUSES), ingreso_id],
        )
        row = cur.fetchone()
        cols = [col[0] for col in cur.description]
    return dict(zip(cols, row)) if row else {}


def _rechazo(status: int, code: str, detail: str) -> dict[str, Any]:
    return {"ok": False, "status": status, "code": code, "detail": detail}


def verificar_rss_de_entrega(ingreso_id: int, remito: str) -> dict[str, Any]:
    """¿Puede cerrarse esta entrega al cliente con este remito?

    Devuelve `{"ok": True, "remitoNumber": ...}` con el número escrito como lo tiene
    Bejerman (o el que vino, si no hizo falta verificar), o `{"ok": False, "status",
    "code", "detail"}` con lo que el operador tiene que hacer para destrabarlo.
    """
    contexto = _contexto_ingreso(ingreso_id)
    serial = _clean(contexto.get("numero_serie"))
    if not serial or not contexto.get("en_stock_bejerman"):
        return {"ok": True, "remitoNumber": remito, "verificado": False}
    # Repetir la entrega de una OS ya entregada no saca nada de STC por segunda vez: la
    # transferencia es idempotente y la salida ya se resolvió (o no) en el primer cierre.
    if _clean(contexto.get("estado")).lower() == "entregado":
        return {"ok": True, "remitoNumber": remito, "verificado": False}

    orden = _clean(contexto.get("orden_entrega"))
    donde = f"la orden de entrega {orden}" if orden else "Órdenes de entrega"
    camino = (
        f"Entregalo desde {donde}: ahí se emite el RSS o se registra el remito de papel "
        "(punto de venta 0001)."
    )
    clave = _document_key(remito)
    if clave is None:
        return _rechazo(
            409,
            CODE_RSS_INVALIDO,
            "Para entregar el equipo de un cliente hace falta el RSS completo, por ejemplo "
            f"RSS R 00004-00005242 (podés usar «Buscar RSS en Bejerman»). {camino}",
        )

    try:
        resultado = search_remitos_by_serial(
            serial,
            flow="service_release",
            company_key=contexto.get("empresa_bejerman"),
            ingreso_id=ingreso_id,
        )
    except Exception:
        resultado = {"status": "error"}
    if _clean(resultado.get("status")) != "ok":
        # 409 y no 503: el front cambia cualquier 502/503/504 por «el servidor no está
        # disponible» (`httpErrorMessage`) y el operador no vería qué hacer.
        return _rechazo(
            409,
            CODE_RSS_NO_VERIFICABLE,
            "No se pudo consultar Bejerman para verificar el RSS. Probá de nuevo en unos minutos "
            f"o {camino[0].lower()}{camino[1:]}",
        )

    for candidato in [*(resultado.get("candidates") or []), *(resultado.get("alreadyLinked") or [])]:
        if (candidato.get("pointOfSale"), candidato.get("number")) == clave:
            return {"ok": True, "remitoNumber": candidato.get("remitoNumber") or remito, "verificado": True}

    return _rechazo(
        409,
        CODE_RSS_INVALIDO,
        f"«{remito}» no es un RSS de Bejerman con este equipo (partida {serial}) desde su ingreso. "
        "Sin ese RSS la unidad queda en el depósito STC de Bejerman aunque el equipo ya no esté. "
        f"{camino}",
    )
