"""Presupuesto cerrado antes de mostrar una OS lista o emitir su salida.

La lista, su contador y la emisión individual o por lote comparten esta regla.
La garantía debe verificarse y seguir el circuito de presupuesto: si corresponde,
se emite por $0 y se aprueba. Marcar garantía no resuelve un presupuesto pendiente.
Las órdenes de salida ya emitidas conservan su reimpresión.
"""

import re

ESTADOS_SALIDA_YA_EMITIDA = frozenset(
    {
        "liberado",
        "entregado",
        "alquilado",
        "baja",
        "vendido_pendiente_entrega",
        "vendido_entregado",
    }
)

ESTADOS_PRESUPUESTO_CERRADO = frozenset({"aprobado", "rechazado", "no_aplica"})

# El enum de motivos convivió con y sin tilde: mismo criterio que `DEMO_RETURN_MOTIVOS` en
# web/src/lib/ui-helpers.js.
MOTIVOS_DEVOLUCION_DEMO = frozenset({"devolucion demo", "devolución demo"})

# Una demo vendida es del comprador: su salida sigue el circuito de la venta.
ESTADOS_VENTA = frozenset({"vendido_pendiente_entrega", "vendido_entregado"})

MOTIVO_BLOQUEO_DEVOLUCION_DEMO = (
    "Devolución de demo: el equipo es de MG BIO y no se libera. "
    "Vuelve al depósito VAL para una demo nueva o para la venta."
)


def _texto(value) -> str:
    return str(value or "").strip().lower()


def devolucion_demo_bloquea_salida(estado: str | None, motivo: str | None) -> bool:
    """La devolución de una demo no se libera: el equipo es nuestro.

    Liberarla emitía una orden de entrega con RSS a nombre del cliente que la devolvió y
    avisaba a Cobranzas para facturar (OS 29918, 17/11/2026). El stock ya vuelve de STR a
    VAL al marcarla reparada o controlada sin defecto. Ninguna devolución de demo se había
    liberado nunca en producción: cierran por venta o por alquiler.
    """
    if _texto(estado) in ESTADOS_VENTA:
        return False
    return _texto(motivo) in MOTIVOS_DEVOLUCION_DEMO


def retorno_propio_bloquea_salida(estado, motivo, remito_ingreso=None) -> bool:
    """Una devolución de demo o un RDN pertenece a la empresa hasta su venta."""
    if _texto(estado) in ESTADOS_VENTA:
        return False
    return devolucion_demo_bloquea_salida(estado, motivo) or bool(
        re.match(r"^rdn(?:\s|$)", _texto(remito_ingreso))
    )


def sql_retorno_propio_bloquea_salida(ingreso_alias: str = "t") -> str:
    """Mismo recorte para las listas y sus contadores, incluso sin número MG."""
    motivos = ", ".join(f"'{motivo}'" for motivo in sorted(MOTIVOS_DEVOLUCION_DEMO))
    ventas = ", ".join(f"'{estado}'" for estado in sorted(ESTADOS_VENTA))
    return f"""(
        LOWER(BTRIM(COALESCE({ingreso_alias}.estado::text,''))) NOT IN ({ventas})
        AND (
            LOWER(BTRIM(COALESCE({ingreso_alias}.motivo::text,''))) IN ({motivos})
            OR LOWER(BTRIM(COALESCE({ingreso_alias}.remito_ingreso,''))) ~ '^rdn([[:space:]]|$)'
        )
    )"""


def presupuesto_bloquea_salida(
    estado: str | None,
    presupuesto_estado: str | None,
) -> bool:
    """Toda primera salida exige cerrar el presupuesto, incluso sin cargo."""
    if _texto(estado) in ESTADOS_SALIDA_YA_EMITIDA:
        return False
    return _texto(presupuesto_estado) not in ESTADOS_PRESUPUESTO_CERRADO


def motivo_del_bloqueo(presupuesto_estado: str | None) -> str:
    """Indica cómo resolver el presupuesto antes de liberar."""
    if _texto(presupuesto_estado) in {"presupuestado", "emitido"}:
        return (
            "El presupuesto está emitido y todavía sin aprobar. "
            "Aprobalo o rechazalo antes de imprimir la orden de salida."
        )
    return (
        "El presupuesto todavía no está cerrado. "
        "Emitilo y registrá su aprobación o rechazo antes de imprimir la orden de salida. "
        "Si corresponde a garantía, emitilo por $0 y aprobalo."
    )


def sql_presupuesto_bloquea_salida(ingreso_alias: str = "t") -> str:
    """La misma regla para la lista y el contador, sin excepciones implícitas."""
    emitidas = ", ".join(f"'{estado}'" for estado in sorted(ESTADOS_SALIDA_YA_EMITIDA))
    cerrados = ", ".join(f"'{estado}'" for estado in sorted(ESTADOS_PRESUPUESTO_CERRADO))
    return f"""(
        LOWER(BTRIM(COALESCE({ingreso_alias}.estado::text,''))) NOT IN ({emitidas})
        AND LOWER(BTRIM(COALESCE({ingreso_alias}.presupuesto_estado::text,''))) NOT IN ({cerrados})
    )"""
