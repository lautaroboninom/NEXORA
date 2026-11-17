"""Presupuesto cerrado antes de mostrar una OS lista o emitir su salida.

La lista, su contador y la emisión individual o por lote comparten esta regla.
La garantía debe verificarse y seguir el circuito de presupuesto: si corresponde,
se emite por $0 y se aprueba. Marcar garantía no resuelve un presupuesto pendiente.
Las órdenes de salida ya emitidas conservan su reimpresión.
"""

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


def _texto(value) -> str:
    return str(value or "").strip().lower()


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
