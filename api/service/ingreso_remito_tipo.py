"""Con qué remito entra un equipo: RDA, RDN o RIS.

Regla del usuario (25/11/2026), que generaliza la del 07/07/2026 («las bajas de alquiler se
documentan con RDA, nunca con RIS»):

- un equipo que vuelve de un alquiler entra con RDA;
- un equipo de un cliente que ingresa (reparación, service, control) entra con RIS;
- un equipo nuestro que vuelve por otro motivo, por ejemplo una devolución de demo, entra con RDN.

Un equipo nuestro nunca entra con RIS. Hasta el 25/11/2026 la elección miraba sólo el motivo, y un
MG que no venía por alquiler ni por demo salía con RIS: MG 4552 y MG 2877 (RIS 00004-00004858 del
23/07) y MG 4198 (RIS 00004-00005010 del 20/08), los tres traídos por NOVAMED con motivo
«reparación» u «otros» y los tres todavía anotados como alquilados en su ficha.

El motivo sigue siendo lo que separa el alquiler del resto: es lo único que dice que el equipo
vuelve de un alquiler. Que el equipo es nuestro sale de datos que no cambian al crear el ingreso,
porque la validación previa y la emisión tienen que elegir el mismo comprobante:

- un número interno de MG BIO (MG, NM, NV o CE, ver `mg_codes`) en el número interno, en la serie
  o en el número de control, o el ingreso a nombre de MG BIO;
- salvo que el equipo figure vendido: un MG vendido es del cliente que lo compró, y por eso los
  MG de NOVAMED entran con RIS.

No sirven ni `devices.alquilado` ni el cliente de la ficha. Al crear el ingreso, el trigger
`sync_device_snapshot` desmarca el alquiler y el alta pasa la ficha al cliente del remito: lo que
la validación previa leía ya no está cuando se emite. Es el mismo criterio que
`bejerman_sync.ingreso_is_internal_equipment`, el que decide que el stock del equipo vuelva a la
estantería de alquiler y no al depósito de clientes.

No depende de Django, para poder probarlo sin base.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable

from .mg_codes import is_mg_code

# Qué documenta la entrada del equipo. RDA y RIS tienen un solo origen; el RDN, dos.
REMITO_ALQUILER = "alquiler"  # RDA: vuelve de un alquiler.
REMITO_DEVOLUCION_DEMO = "devolucion_demo"  # RDN: vuelve de una demo.
REMITO_EQUIPO_PROPIO = "equipo_propio"  # RDN: es nuestro y vuelve por otro motivo.
REMITO_CLIENTE = "cliente"  # RIS: es de un cliente.

MOTIVOS_ALQUILER = frozenset({"baja alquiler", "reparacion alquiler"})
MOTIVO_DEVOLUCION_DEMO = "devolucion demo"

_CAMPOS_CODIGO_INTERNO = ("numero_interno", "numero_serie", "n_de_control")
_CAMPOS_VENTA = ("mg_venta_fecha", "mg_venta_factura_numero", "mg_venta_remito_numero", "mg_venta_customer_id")


def _nunca() -> bool:
    return False


def clave_texto(value: Any) -> str:
    """Minúsculas, sin tildes y con un espacio entre palabras: «Reparación  alquiler» → «reparacion alquiler»."""

    texto = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    texto = "".join(char for char in texto if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())


def es_motivo_de_alquiler(motivo: Any) -> bool:
    return clave_texto(motivo) in MOTIVOS_ALQUILER


def es_motivo_de_devolucion_demo(motivo: Any) -> bool:
    return clave_texto(motivo) == MOTIVO_DEVOLUCION_DEMO


def equipo_vendido(context: dict[str, Any]) -> bool:
    """El MG figura vendido: ya es del cliente que lo compró.

    Igual que `bejerman_sync._ingreso_has_mg_sale`: alcanza con el estado o con cualquier dato
    de la venta.
    """

    if clave_texto(context.get("mg_estado")) == "inactivo venta":
        return True
    return any(bool(context.get(campo)) for campo in _CAMPOS_VENTA)


def tiene_codigo_interno(context: dict[str, Any]) -> bool:
    return any(is_mg_code(context.get(campo)) for campo in _CAMPOS_CODIGO_INTERNO)


def equipo_propio(context: dict[str, Any], *, cliente_es_mg_bio: Callable[[], bool] = _nunca) -> bool:
    """El equipo es de MG BIO: no figura vendido y tiene su número interno o entra a su nombre.

    `cliente_es_mg_bio` se evalúa sólo si hace falta, porque averiguarlo es una consulta.
    """

    if equipo_vendido(context):
        return False
    return tiene_codigo_interno(context) or bool(cliente_es_mg_bio())


def remito_de_ingreso(context: dict[str, Any], *, cliente_es_mg_bio: Callable[[], bool] = _nunca) -> str:
    """Qué remito documenta la entrada: uno de los `REMITO_*` de este módulo."""

    motivo = context.get("motivo")
    if es_motivo_de_alquiler(motivo):
        return REMITO_ALQUILER
    if es_motivo_de_devolucion_demo(motivo):
        return REMITO_DEVOLUCION_DEMO
    if equipo_propio(context, cliente_es_mg_bio=cliente_es_mg_bio):
        return REMITO_EQUIPO_PROPIO
    return REMITO_CLIENTE


def figura_alquilado_con_otro_motivo(context: dict[str, Any]) -> bool:
    """La ficha da el equipo por alquilado y el motivo no es de alquiler ni de devolución de demo.

    Es lo que pasó con MG 4552, MG 2877 y MG 4198: volvían de un alquiler y entraron por
    «reparación» u «otros». Si vuelve del alquiler, el remito es un RDA y eso lo decide el motivo;
    si el equipo salió por otra cosa (un préstamo, una demo anotada como alquiler), el RDN es el
    correcto. Por eso es un aviso y no un freno.

    Sólo sirve en el alta: al crear el ingreso, `sync_device_snapshot` desmarca el alquiler.
    """

    if not context.get("alquilado"):
        return False
    motivo = context.get("motivo")
    return not es_motivo_de_alquiler(motivo) and not es_motivo_de_devolucion_demo(motivo)
