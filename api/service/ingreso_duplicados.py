"""El mismo equipo cargado dos veces.

Que un equipo llegue con la OS anterior todavía abierta puede ser un conflicto legítimo: salió
sin que se registrara la entrega, volvió, y el cliente está esperando el remito. El lote lo deja
pasar anotando el conflicto (``bejerman_ingreso_conflicts``). Ese permiso —``_allow_open_duplicate``—
tapaba también el caso que no es un conflicto sino un error: la misma entrada cargada dos veces.

El primer corte (07/09/2026) fue la fecha de la OS que choca: si era de hoy, se frenaba. No
alcanzó. El 19/10/2026 recepción encontró el remito de papel de un CPAP y su calentador que ya
habían entrado el 15/10 con el RIS electrónico, y los volvió a cargar con la fecha del papel:
la OS que chocaba era del 15/10, no de hoy, y salieron dos OS gemelas de equipos que estaban en
el taller, diagnosticados esa misma mañana.

En los 13 choques registrados hasta ese día, los duplicados tenían 0 días entre la fecha de la
OS abierta y la del ingreso nuevo, y los reingresos legítimos, de 14 a 557 días, con la OS vieja
quieta desde hacía semanas. De ahí salen las dos reglas de ``bloqueo_por_os_abierta``.
"""

from datetime import date, datetime

from django.utils import timezone


# Estados en los que la OS ya soltó el equipo: no bloquean un ingreso nuevo.
INGRESO_ESTADOS_NO_BLOQUEAN_ALTA = {
    "entregado",
    "alquilado",
    "baja",
    "vendido_pendiente_entrega",
    "vendido_entregado",
}

# Una OS abierta que tuvo movimiento en estos últimos días sigue en el taller: el equipo no pudo
# haber salido y vuelto. Decisión de jefatura del 19/10/2026.
DIAS_OS_ABIERTA_EN_TALLER = 5

# Por qué se frena un ingreso con la OS anterior abierta (``bloqueo_por_os_abierta``).
BLOQUEO_MISMA_LLEGADA = "misma_llegada"
BLOQUEO_EN_TALLER = "en_taller"


def _fecha_local(valor):
    """La fecha calendario de un valor de la base, en la zona horaria de la casa.

    Acepta también el texto ISO con el que viaja la fecha del ingreso en el preflight.
    """

    if isinstance(valor, datetime):
        if timezone.is_aware(valor):
            valor = timezone.localtime(valor)
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        texto = valor.strip()[:10]
        try:
            return date.fromisoformat(texto)
        except ValueError:
            return None
    return None


def ingreso_es_de_hoy(row) -> bool:
    """¿La OS nació hoy?

    Mira las dos fechas: ``fecha_creacion`` es cuándo se cargó de verdad y ``fecha_ingreso``
    puede venir escrita a mano. Con que cualquiera de las dos sea hoy alcanza para tratarlo
    como una recarga del mismo día.
    """

    hoy = timezone.localdate()
    return any(
        _fecha_local((row or {}).get(campo)) == hoy
        for campo in ("fecha_creacion", "fecha_ingreso")
    )


def ingreso_esta_abierto(row) -> bool:
    estado = str((row or {}).get("estado") or "").strip().lower()
    return bool(estado) and estado not in INGRESO_ESTADOS_NO_BLOQUEAN_ALTA


def ultimo_movimiento_os(row):
    """El último día en que la OS se movió: alta, fecha de ingreso o último cambio de estado."""

    fechas = [
        _fecha_local((row or {}).get(campo))
        for campo in ("fecha_creacion", "fecha_ingreso", "ultimo_movimiento")
    ]
    fechas = [fecha for fecha in fechas if fecha]
    return max(fechas) if fechas else None


def bloqueo_por_os_abierta(os_abierta, fecha_ingreso_nueva=None, hoy=None):
    """¿El equipo que se está ingresando es el de esta OS abierta, cargado de nuevo?

    Devuelve el motivo del bloqueo, o ``None`` si puede ser un reingreso legítimo (el equipo
    salió sin que se registrara la entrega y volvió), que se confirma a mano.

    - ``misma_llegada``: la OS abierta ingresó el mismo día que el ingreso nuevo, o después.
      Un equipo no puede volver a entrar sin haber salido; recepción copia la fecha del remito
      de papel, así que esto ataja la recarga aunque se haga días después.
    - ``en_taller``: la OS abierta se movió en los últimos ``DIAS_OS_ABIERTA_EN_TALLER`` días.
      Ataja la recarga aunque el ingreso nuevo quede con la fecha de hoy.

    ``os_abierta`` es la fila de la OS (``fecha_ingreso``, ``fecha_creacion`` y
    ``ultimo_movimiento``, que es el último evento de estado). Quien llama ya sabe que está
    abierta.
    """

    if not os_abierta:
        return None
    hoy = hoy or timezone.localdate()
    fecha_nueva = _fecha_local(fecha_ingreso_nueva) or hoy
    fecha_os = _fecha_local(os_abierta.get("fecha_ingreso")) or _fecha_local(os_abierta.get("fecha_creacion"))
    if fecha_os and fecha_os >= fecha_nueva:
        return BLOQUEO_MISMA_LLEGADA
    ultimo = ultimo_movimiento_os(os_abierta)
    if ultimo and (hoy - ultimo).days <= DIAS_OS_ABIERTA_EN_TALLER:
        return BLOQUEO_EN_TALLER
    return None


def reingreso_confirmado(equipo, os_abierta_id) -> bool:
    """¿El operador confirmó que el equipo salió y volvió, para *esta* OS abierta?

    La confirmación nombra la OS: si la que choca es otra, se vuelve a preguntar.
    """

    try:
        confirmada = int((equipo or {}).get("reingreso_os_abierta_confirmada") or 0)
        return confirmada > 0 and confirmada == int(os_abierta_id or 0)
    except (TypeError, ValueError):
        return False


__all__ = [
    "BLOQUEO_EN_TALLER",
    "BLOQUEO_MISMA_LLEGADA",
    "DIAS_OS_ABIERTA_EN_TALLER",
    "INGRESO_ESTADOS_NO_BLOQUEAN_ALTA",
    "bloqueo_por_os_abierta",
    "ingreso_es_de_hoy",
    "ingreso_esta_abierto",
    "reingreso_confirmado",
    "ultimo_movimiento_os",
]
