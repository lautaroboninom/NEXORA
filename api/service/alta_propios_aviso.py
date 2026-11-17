"""Aviso patrimonial del alta de equipos propios: el correo y la planilla, sin Django.

Como con las bajas y las altas de una OS, el alta de equipos propios le avisa a patrimonio
(`BAJA_NOTIFY_RECIPIENTS`) para que la refleje en su planilla. Un alta puede traer decenas de
equipos, así que el correo lleva una tabla con N/S y MG —se copia de a columnas— y, desde dos
equipos, la misma lista en un Excel adjunto, con N/S y MG en las dos primeras columnas.

Acá sólo se arma el contenido; el envío va por la cola durable de correos
(`patrimonial_notifications.notify_alta_propios_email`).
"""
from __future__ import annotations

import html
from io import BytesIO
from typing import Any

# Desde cuántos equipos el aviso lleva la planilla adjunta.
MINIMO_PARA_PLANILLA = 2

COLUMNAS_PLANILLA = (
    ("N/S", 24),
    ("MG", 12),
    ("Artículo", 12),
    ("Descripción del artículo", 36),
    ("Tipo de equipo", 18),
    ("Marca", 14),
    ("Modelo", 22),
    ("Variante", 18),
    ("Empresa", 12),
    ("Stock", 18),
    ("Fecha de alta", 17),
    ("Lote", 18),
    ("Ficha NEXORA", 13),
)


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _equipos(alta: dict[str, Any]) -> list[dict[str, Any]]:
    return [equipo for equipo in (alta.get("equipos") or []) if isinstance(equipo, dict)]


def equipo_txt(alta: dict[str, Any]) -> str:
    """Tipo, marca, modelo y variante separados por " | ", como el resto de los avisos patrimoniales."""
    partes = (alta.get("tipo_equipo"), alta.get("marca"), alta.get("modelo"), alta.get("variante"))
    return " | ".join(_texto(parte) for parte in partes if _texto(parte))


def articulo_txt(alta: dict[str, Any]) -> str:
    codigo = _texto(alta.get("articulo"))
    descripcion = _texto(alta.get("articulo_descripcion"))
    if codigo and descripcion:
        return f"{codigo} - {descripcion}"
    return codigo or descripcion


def lleva_planilla(alta: dict[str, Any]) -> bool:
    return len(_equipos(alta)) >= MINIMO_PARA_PLANILLA


def asunto(alta: dict[str, Any]) -> str:
    equipos = _equipos(alta)
    empresa = _texto(alta.get("empresa")) or "-"
    if len(equipos) == 1:
        identificador = _texto(equipos[0].get("numero_interno")) or _texto(equipos[0].get("numero_serie")) or "-"
        return f"Notificación de alta de equipo propio - {identificador} - {empresa}"
    modelo = " ".join(_texto(parte) for parte in (alta.get("marca"), alta.get("modelo")) if _texto(parte))
    sufijo = f" - {modelo}" if modelo else ""
    return f"Notificación de alta de {len(equipos)} equipos propios - {empresa}{sufijo}"


def nombre_planilla(alta: dict[str, Any]) -> str:
    empresa = "".join(c for c in _texto(alta.get("empresa_key")).lower() if c.isalnum()) or "empresa"
    fecha = "".join(c for c in _texto(alta.get("fecha"))[:10] if c.isdigit()) or "sin-fecha"
    lote = _texto(alta.get("lote_id")) or "sin-lote"
    return f"alta-equipos-propios-{empresa}-{fecha}-lote-{lote}.xlsx"


def _detalle(alta: dict[str, Any]) -> list[tuple[str, str]]:
    equipos = _equipos(alta)
    origen = _texto(alta.get("origen")) or "VAL"
    destino = _texto(alta.get("destino")) or "STL"
    lote = _texto(alta.get("lote"))
    return [
        ("Empresa", _texto(alta.get("empresa")) or "-"),
        ("Artículo de Bejerman", articulo_txt(alta) or "-"),
        ("Equipo", equipo_txt(alta) or "-"),
        ("Cantidad", str(len(equipos))),
        ("Ubicación", _texto(alta.get("ubicacion")) or "-"),
        ("Stock", f"pasa de {origen} a {destino} en Bejerman" + (f" (lote {lote})" if lote else "")),
        ("Fecha de alta", _texto(alta.get("fecha")) or "-"),
        ("Registrado por", _texto(alta.get("registrado_por")) or "-"),
    ]


def _intro(alta: dict[str, Any]) -> str:
    cantidad = len(_equipos(alta))
    que = "Se dio de alta un equipo propio" if cantidad == 1 else f"Se dieron de alta {cantidad} equipos propios"
    return f"{que} en NEXORA. Por favor reflejar el alta en el sistema patrimonial."


def cuerpo_texto(alta: dict[str, Any], *, pie: str = "") -> str:
    lineas = [_intro(alta), "", "Detalle del alta:"]
    lineas += [f"- {etiqueta}: {valor}" for etiqueta, valor in _detalle(alta)]
    lineas += ["", "N/S y número interno (separados por tabulación, se pegan en Excel):", "N/S\tMG"]
    lineas += [
        f"{_texto(equipo.get('numero_serie'))}\t{_texto(equipo.get('numero_interno'))}" for equipo in _equipos(alta)
    ]
    if lleva_planilla(alta):
        lineas += ["", f"Se adjunta la planilla con el detalle: {nombre_planilla(alta)}"]
    if _texto(alta.get("url_equipos")):
        lineas += ["", f"Equipos en NEXORA: {_texto(alta.get('url_equipos'))}"]
    texto = "\n".join(lineas)
    return f"{texto}\n\n{_texto(pie)}" if _texto(pie) else texto


_CELDA = "border:1px solid #cbd5e1;padding:4px 10px;text-align:left;"


def cuerpo_html(alta: dict[str, Any], *, pie: str = "") -> str:
    e = html.escape
    detalle = "".join(f"<li><b>{e(etiqueta)}:</b> {e(valor)}</li>" for etiqueta, valor in _detalle(alta))
    filas = "".join(
        "<tr>"
        f'<td style="{_CELDA}font-family:Consolas,monospace;">{e(_texto(equipo.get("numero_serie")))}</td>'
        f'<td style="{_CELDA}">{e(_texto(equipo.get("numero_interno")))}</td>'
        "</tr>"
        for equipo in _equipos(alta)
    )
    partes = [
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#111827;">',
        f"<p>{e(_intro(alta))}</p>",
        f'<ul style="padding-left:18px;">{detalle}</ul>',
        '<table style="border-collapse:collapse;font-size:13px;">',
        f'<thead><tr><th style="{_CELDA}background:#f1f5f9;">N/S</th>'
        f'<th style="{_CELDA}background:#f1f5f9;">MG</th></tr></thead>',
        f"<tbody>{filas}</tbody></table>",
    ]
    if lleva_planilla(alta):
        partes.append(f"<p>Se adjunta la planilla con el detalle: {e(nombre_planilla(alta))}</p>")
    if _texto(alta.get("url_equipos")):
        url = e(_texto(alta.get("url_equipos")), quote=True)
        partes.append(f'<p><a href="{url}">Equipos en NEXORA</a></p>')
    if _texto(pie):
        partes.append(f'<p style="color:#6b7280;font-size:12px;">{e(_texto(pie))}</p>')
    partes.append("</div>")
    return "".join(partes)


def planilla_xlsx(alta: dict[str, Any]) -> bytes:
    """La lista del alta en Excel: N/S y MG primero, todo como texto para no perder ceros."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Alta de equipos"
    hoja.append([titulo for titulo, _ in COLUMNAS_PLANILLA])
    for celda in hoja[1]:
        celda.font = Font(bold=True)
        celda.fill = PatternFill("solid", fgColor="F1F5F9")
    origen = _texto(alta.get("origen")) or "VAL"
    destino = _texto(alta.get("destino")) or "STL"
    for equipo in _equipos(alta):
        stock = f"ya estaba en {destino}" if _texto(equipo.get("accion")) == "ya_en_destino" else f"{origen} → {destino}"
        hoja.append(
            [
                _texto(equipo.get("numero_serie")),
                _texto(equipo.get("numero_interno")),
                _texto(equipo.get("articulo") or alta.get("articulo")),
                _texto(alta.get("articulo_descripcion")),
                _texto(alta.get("tipo_equipo")),
                _texto(alta.get("marca")),
                _texto(alta.get("modelo")),
                _texto(alta.get("variante")),
                _texto(alta.get("empresa")),
                stock,
                _texto(alta.get("fecha")),
                _texto(alta.get("lote")),
                _texto(equipo.get("device_id")),
            ]
        )
    for fila in hoja.iter_rows(min_row=2):
        for celda in fila:
            celda.number_format = "@"
    for indice, (_, ancho) in enumerate(COLUMNAS_PLANILLA, start=1):
        hoja.column_dimensions[hoja.cell(row=1, column=indice).column_letter].width = ancho
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
