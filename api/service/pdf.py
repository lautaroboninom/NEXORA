from io import BytesIO
from decimal import Decimal
from django.db import connection
from django.core.files.storage import default_storage
from django.utils import timezone
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.lib import colors
from django.conf import settings
from urllib.parse import quote
import os
import re
from datetime import datetime
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128, qr
from reportlab.graphics.shapes import Drawing
from .rejected_budget import get_rejected_budget_context

# Resolución: mapeo de valores internos -> etiqueta amigable
RESOLUTION_LABELS = {
    "reparado": "Reparado",
    "no_reparado": "No reparado",
    "no_se_encontro_falla": "No se encontró falla",
    "presupuesto_rechazado": "Presupuesto rechazado",
    "cambio": "Cambio",
}

DEFAULT_AUTORIZADO_POR = "Cliente"
DEFAULT_FORMA_PAGO = "30 F.F."
DEFAULT_PLAZO_ENTREGA_TXT = "< 5 D\u00cdAS H\u00c1BILES"
DEFAULT_GARANTIA_TXT = "90 D\u00cdAS"
DEFAULT_MANT_OFERTA_TXT = "7 D\u00cdAS"

def resolution_label(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    return RESOLUTION_LABELS.get(v, v.replace("_", " ").capitalize())


def _short_local_date(value) -> str:
    if not value:
        return ""
    try:
        resolved = (
            timezone.localtime(value)
            if isinstance(value, datetime) and timezone.is_aware(value)
            else value
        )
        return resolved.strftime("%d/%m/%y")
    except (AttributeError, TypeError, ValueError):
        return ""


def _exit_order_date_context(head: dict) -> tuple[str, str]:
    state = str(head.get("ingreso_estado") or "").strip().lower()
    is_sale = state in {"vendido_pendiente_entrega", "vendido_entregado"}
    if is_sale:
        candidates = (
            head.get("fecha_venta"),
            head.get("mg_venta_fecha"),
            head.get("fecha_entrega"),
            head.get("fecha_liberacion"),
        )
        label = "Fecha venta"
    else:
        candidates = (head.get("fecha_liberacion"), head.get("fecha_entrega"))
        label = "Fecha liberación"
    value = next((candidate for candidate in candidates if candidate), None)
    date_value = (
        _short_local_date(value)
        or _short_local_date(timezone.now())
        or datetime.now().strftime("%d/%m/%y")
    )
    return label, date_value


def _exit_order_observation_blocks(head: dict) -> list[dict]:
    """Secciones de Observaciones, cada una con su título."""
    blocks = []
    description = str(head.get("descripcion_problema") or "").strip()
    work_done = str(head.get("trabajos_realizados") or "").strip()
    if description:
        blocks.append({"title": "Descripción del problema:", "body": description})
    if work_done:
        blocks.append({"title": "Trabajos realizados:", "body": work_done})
    return blocks


def _exit_order_observations(head: dict) -> str:
    sections = [
        f"{block['title']}\n{block['body']}"
        for block in _exit_order_observation_blocks(head)
    ]
    return "\n\n".join(sections) or "-"


# --- Observaciones de la orden de salida ---------------------------------
# La caja tiene alto fijo y el texto largo libre, así que antes se cortaba en
# seco a los ~9 renglones: entraba el diagnóstico y los trabajos realizados se
# perdían. Las medidas son las que ya usaba `paragraph_in_box`.
OBS_PAD_X = 1.8 * mm
OBS_PAD_TOP = 3.0 * mm
OBS_PAD_BOTTOM = 2.0 * mm
OBS_COL_GAP = 5.0 * mm
OBS_MIN_FONT = 5.6
OBS_FONT_STEP = 0.4


OBS_BULLET_RE = re.compile(r"^(\s*(?:[-*\u2022\u00b7]|\d+[.)])\s+)")


def _observation_body_lines(text, size, max_width):
    """Corta el cuerpo respetando la viñeta: lo que sigue va sangrado, no al margen.

    Sin esto la segunda mitad de un trabajo largo arranca pegada a la izquierda y
    se lee como si fuera otro ítem de la lista.
    """
    lines = []
    for raw in str(text or "").replace("\r", "").split("\n"):
        if not raw.strip():
            lines.append(("", 0.0))
            continue
        match = OBS_BULLET_RE.match(raw)
        if not match:
            lines.extend((ln, 0.0) for ln in _wrap_lines(raw, "Helvetica", size, max_width))
            continue
        marker = match.group(1)
        try:
            indent = pdfmetrics.stringWidth(marker.replace("\t", " "), "Helvetica", size)
        except Exception:
            indent = 0.0
        indent = min(indent, max_width / 3)
        rest = raw[match.end():]
        wrapped = _wrap_lines(rest, "Helvetica", size, max(max_width - indent, 1.0)) or [""]
        lines.append((f"{marker.strip()} {wrapped[0]}".strip(), 0.0))
        lines.extend((ln, indent) for ln in wrapped[1:])
    return lines


def _observation_block_lines(blocks, size, max_width):
    """Renglones (texto, negrita, sangría) de los bloques, con uno en blanco entre secciones."""
    lines = []
    for block in blocks:
        title = str(block.get("title") or "").strip()
        body = str(block.get("body") or "").strip()
        if not title and not body:
            continue
        if lines:
            lines.append(("", False, 0.0))
        if title:
            lines.extend(
                (ln, True, 0.0)
                for ln in _wrap_lines(title, "Helvetica-Bold", size, max_width)
            )
        if body:
            lines.extend(
                (ln, False, indent)
                for ln, indent in _observation_body_lines(body, size, max_width)
            )
    return lines


def _observation_columns_by_section(blocks, size, col_w, max_lines):
    """Reparte las secciones enteras entre las dos columnas, sin partir ninguna."""
    if len(blocks) < 2:
        return None
    best = None
    for cut in range(1, len(blocks)):
        left = _observation_block_lines(blocks[:cut], size, col_w)
        right = _observation_block_lines(blocks[cut:], size, col_w)
        if len(left) > max_lines or len(right) > max_lines:
            continue
        score = max(len(left), len(right))
        if best is None or score < best[0]:
            best = (score, [left, right])
    return best[1] if best else None


def _observation_columns_flowed(lines, max_lines):
    """Texto corrido repartido en dos columnas parejas."""
    half = max(min((len(lines) + 1) // 2, max_lines), 1)
    left, right = lines[:half], lines[half:]
    while right and not right[0][0]:
        right.pop(0)
    return [left, right]


def _layout_observation_columns(blocks, box_w, box_h, base_size=7.4, base_leading=3.6 * mm):
    """Acomoda las Observaciones para que entren enteras en la caja.

    Lo que se escribe acá son viñetas cortas de diagnóstico, así que a todo el
    ancho la mitad derecha quedaba en blanco mientras el final del texto se
    perdía. Se prueba, en orden: una sección por columna, una sola columna a
    todo el ancho, dos columnas de texto corrido, y recién ahí achicar la letra.
    Sólo si nada de eso alcanza se recorta, y marcando el corte.

    Devuelve (columnas, cuerpo, interlínea, ancho_de_columna).
    """
    if not blocks:
        blocks = [{"title": "", "body": "-"}]
    full_w = max(box_w - 2 * OBS_PAD_X, 1.0)
    col_w = max((full_w - OBS_COL_GAP) / 2, 1.0)
    usable_h = max(box_h - OBS_PAD_TOP - OBS_PAD_BOTTOM, 0.0)

    def _fit(size):
        leading = base_leading * (size / base_size) if base_size else base_leading
        max_lines = max(int(usable_h // leading) + 1 if leading > 0 else 1, 1)
        return leading, max_lines

    def _attempt(size):
        leading, max_lines = _fit(size)
        # Una sección por columna: el mismo papel se lee siempre igual, con el
        # problema a la izquierda y lo que se hizo a la derecha.
        by_section = _observation_columns_by_section(blocks, size, col_w, max_lines)
        if by_section:
            return by_section, leading, col_w
        # Una sola sección larga se lee mejor a todo el ancho que en dos tiras.
        single = _observation_block_lines(blocks, size, full_w)
        if len(single) <= max_lines:
            return [single], leading, full_w
        flowed = _observation_block_lines(blocks, size, col_w)
        if len(flowed) <= 2 * max_lines:
            return _observation_columns_flowed(flowed, max_lines), leading, col_w
        return None

    size = base_size
    while True:
        attempt = _attempt(size)
        if attempt:
            columns, leading, width = attempt
            return columns, size, leading, width
        if round(size - OBS_FONT_STEP, 2) < OBS_MIN_FONT:
            break
        size = round(size - OBS_FONT_STEP, 2)

    # No entra ni con el cuerpo más chico: se recorta, pero avisando.
    leading, max_lines = _fit(size)
    flowed = _observation_block_lines(blocks, size, col_w)
    columns = [flowed[:max_lines], flowed[max_lines:2 * max_lines]]
    if columns[1]:
        last, bold, indent = columns[1][-1]
        columns[1][-1] = (
            _truncate_text_to_width(
                f"{last} ...".strip(), "Helvetica", size, max(col_w - indent, 1.0)
            ),
            bold,
            indent,
        )
    return columns, size, leading, col_w


# --- helpers de formato ---
MESES = ["enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"]
DIAS  = ["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]

def fecha_larga(dt: datetime):
    d = dt
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month-1]} de {d.year}"

def money_es(v: Decimal) -> str:
    s = f"{v:,.2f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")

def safe_name(s: str) -> str:
    s = s or ""
    s = re.sub(r"[^\w\s\.-]", "", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:80]


def quote_pdf_filename(title: str) -> str:
    # Conservar el título visible, incluidos tildes y punto medio. Solo retirar
    # caracteres que no se pueden usar en nombres de archivo de Windows.
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', '', str(title or ''))
    name = re.sub(r'\s+', ' ', name).strip().rstrip('. ')
    if name.lower().endswith('.pdf'):
        name = name[:-4]
    return (name[:180].rstrip('. ') or 'Presupuesto') + '.pdf'


def quote_document_filename(pdf: bytes, fallback: str) -> str:
    # Usar el título del archivo que se está sirviendo: el de un PDF emitido no
    # cambia aunque luego cambie el cliente. Leer sus metadatos permite elegir el
    # nombre de descarga sin modificar sus bytes ni regenerar el documento.
    try:
        import fitz
        with fitz.open(stream=pdf, filetype='pdf') as document:
            title = (document.metadata or {}).get('title', '').strip()
        if title:
            return quote_pdf_filename(title)
    except Exception:
        pass
    return quote_pdf_filename(fallback)


def render_serial_barcode_pdf(value: str, title: str = "N/S", subtitle: str = ""):
    serial = (value or "").strip()
    if not serial:
        return None, None

    page_w, page_h = 58 * mm, 32 * mm
    margin_x = 4 * mm
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))
    c.setTitle(f"Código de barras {serial}")

    c.setFillColor(colors.black)
    title_text = (title or "").strip()
    if title_text:
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(page_w / 2, page_h - 5 * mm, title_text[:34])

    max_w = page_w - 2 * margin_x
    bar = code128.Code128(serial, barHeight=13 * mm, barWidth=0.22 * mm, humanReadable=False)
    if bar.width > max_w:
        ratio = max_w / bar.width
        bar = code128.Code128(serial, barHeight=13 * mm, barWidth=max(0.12 * mm, 0.22 * mm * ratio), humanReadable=False)
    bar_x = max(margin_x, (page_w - bar.width) / 2)
    bar.drawOn(c, bar_x, 10.5 * mm)

    label = serial
    font_size = 8.5
    while font_size > 5.5 and pdfmetrics.stringWidth(label, "Helvetica-Bold", font_size) > max_w:
        font_size -= 0.5
    c.setFont("Helvetica-Bold", font_size)
    c.drawCentredString(page_w / 2, 7.0 * mm, label)

    sub = (subtitle or "").strip()
    if sub:
        c.setFont("Helvetica", 5.6)
        c.setFillColor(colors.grey)
        c.drawCentredString(page_w / 2, 3.3 * mm, sub[:42])
    c.showPage()
    c.save()
    return buf.getvalue(), f"codigo-barras-{safe_name(serial) or 'serie'}.pdf"


def os_version_title(ingreso_id, version_num) -> str:
    os_num = str(int(ingreso_id or 0)).zfill(5)
    version = int(version_num or 1)
    return f"OS {os_num}-{version}"

def _q(sql, params=None, one=False):
    with connection.cursor() as cur:
        cur.execute(sql, params or [])
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return (rows[0] if rows else None) if one else rows


def _has_table_column(table_name: str, column_name: str) -> bool:
    try:
        with connection.cursor() as cur:
            columns = connection.introspection.get_table_description(cur, table_name)
        return any(getattr(column, "name", None) == column_name for column in columns)
    except Exception:
        return False


def _customer_alias_select(alias: str = "cliente_alias_interno") -> str:
    if _has_table_column("customers", "alias_interno"):
        return f"COALESCE(NULLIF(TRIM(c.alias_interno), ''), '') AS {alias}"
    return f"'' AS {alias}"


def _warranty_expiry_select(alias: str = "garantia_vence") -> str:
    if _has_table_column("devices", "garantia_vence"):
        return f"d.garantia_vence AS {alias}"
    return f"NULL::date AS {alias}"


def _has_original_customer() -> bool:
    return _has_table_column("ingresos", "cliente_original_id")


def _original_customer_select() -> str:
    """Datos del cliente que tenía el equipo antes de que pasara a ser nuestro.

    El cliente del papel sale de `devices.customer_id`, y tomar un equipo en parte de pago
    lo pasa a MG BIO: sin esto, la orden de salida que firma el cliente salía a nombre de
    MG BIO. Para un particular alcanzaba con `propietario_nombre`, pero un cliente empresa
    no deja nombre ahí.
    """
    if not _has_original_customer():
        return (
            "'' AS cliente_original, '' AS cliente_original_cuit, "
            "'' AS cliente_original_contacto"
        )
    return (
        "COALESCE(co.razon_social,'') AS cliente_original, "
        "COALESCE(co.cuit,'') AS cliente_original_cuit, "
        "COALESCE(co.contacto,'') AS cliente_original_contacto"
    )


def _original_customer_join() -> str:
    if not _has_original_customer():
        return ""
    return "LEFT JOIN customers co ON co.id = t.cliente_original_id"


def _apply_owner_display(head: dict) -> None:
    """Reemplaza el cliente contenedor por el dueño real, para los papeles de la OS.

    'Particular' y 'MG BIO' son contenedores: el papel tiene que decir de quién es el
    equipo. Se prefiere el propietario cargado en el ingreso y, si no hay (típico de un
    cliente empresa), el cliente que lo trajo antes de que lo tomáramos en parte de pago.
    """
    try:
        cliente_norm = (head.get("cliente") or "").strip().lower()
        es_mgbio = "mg" in cliente_norm and "bio" in cliente_norm
        es_particular = cliente_norm == "particular"
        if not (es_mgbio or es_particular):
            return
        propietario = (head.get("propietario_nombre") or "").strip()
        if propietario:
            head["cliente"] = propietario
            if (head.get("propietario_doc") or "").strip():
                head["cliente_cuit"] = (head.get("propietario_doc") or "").strip()
            if (head.get("propietario_contacto") or "").strip():
                head["cliente_contacto"] = (head.get("propietario_contacto") or "").strip()
            return
        original = (head.get("cliente_original") or "").strip()
        if original:
            head["cliente"] = original
            if (head.get("cliente_original_cuit") or "").strip():
                head["cliente_cuit"] = (head.get("cliente_original_cuit") or "").strip()
            if (head.get("cliente_original_contacto") or "").strip():
                head["cliente_contacto"] = (head.get("cliente_original_contacto") or "").strip()
    except Exception:
        pass


def _latest_quote_row(ingreso_id: int):
    return _q(
        """
        SELECT id, COALESCE(version_num, 1) AS version_num
        FROM quotes
        WHERE ingreso_id=%s
        ORDER BY COALESCE(version_num, 1) DESC, id DESC
        LIMIT 1
        """,
        [ingreso_id],
        one=True,
    )


def _get_data(ingreso_id: int, quote_id: int | None = None):
    if quote_id is None:
        latest = _latest_quote_row(ingreso_id) or {}
        quote_id = latest.get("id")
    customer_alias_select = _customer_alias_select()
    warranty_expiry_select = _warranty_expiry_select()
    head = _q(f"""
        SELECT
            t.id AS ingreso_id,
            t.estado AS ingreso_estado,
            t.Resolucion,
            t.informe_preliminar,
            t.descripcion_problema,
            t.trabajos_realizados,
            t.accesorios,
            t.remito_ingreso,
            COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante,
            t.motivo AS motivo,
            c.razon_social AS cliente,
            COALESCE(c.razon_social, '') AS cliente_razon_social,
            {customer_alias_select},
            COALESCE(c.cuit, '') AS cliente_cuit,
            COALESCE(c.contacto, '') AS cliente_contacto,
            COALESCE(c.telefono, '') AS cliente_telefono,
            COALESCE(c.telefono_2, '') AS cliente_telefono_2,
            COALESCE(c.email, '') AS cliente_email,
            {_original_customer_select()},
            COALESCE(d.propietario_nombre, d.propietario, '') AS propietario_nombre,
            COALESCE(d.propietario_contacto, '') AS propietario_contacto,
            COALESCE(d.propietario_doc, '') AS propietario_doc,
            d.numero_serie,
            COALESCE(d.numero_interno, '') AS numero_interno,
            d.mg_venta_fecha,
            t.fecha_entrega,
            ev_dates.fecha_liberacion,
            ev_dates.fecha_venta,
            COALESCE(t.garantia_fabrica, false) AS garantia,
            COALESCE(t.garantia_reparacion, false) AS garantia_reparacion,
            {warranty_expiry_select},
            COALESCE(t.etiq_garantia_ok, true) AS etiq_ok,
            COALESCE(b.nombre,'') AS marca,
            m.tipo_equipo as equipo,
            COALESCE(m.nombre,'') AS modelo,
            COALESCE(q.version_num, 1) AS quote_version_num,
            q.id AS quote_id, q.estado AS quote_estado, q.moneda,
            COALESCE(q.subtotal,0) AS subtotal,
            COALESCE(q.iva_21,0) AS iva_21,
            COALESCE(q.total,0) AS total,
            COALESCE(NULLIF(q.autorizado_por, ''), %s) AS autorizado_por,
            COALESCE(NULLIF(q.forma_pago, ''), %s) AS forma_pago,
            COALESCE(NULLIF(q.plazo_entrega_txt, ''), %s) AS plazo_entrega_txt,
            COALESCE(NULLIF(q.garantia_txt, ''), %s) AS garantia_txt,
            COALESCE(NULLIF(q.mant_oferta_txt, ''), %s) AS mant_oferta_txt,
            COALESCE(q.fecha_emitido, NOW()) AS fecha_emitido
        FROM ingresos t
        JOIN devices d ON d.id=t.device_id
        JOIN customers c ON c.id=d.customer_id
        {_original_customer_join()}
        LEFT JOIN marcas b ON b.id=d.marca_id
        LEFT JOIN models m ON m.id=d.model_id
        LEFT JOIN quotes q ON q.id=%s AND q.ingreso_id=t.id
        LEFT JOIN LATERAL (
            SELECT
                MAX(CASE WHEN CAST(ev.a_estado AS TEXT) = 'liberado' THEN ev.ts END) AS fecha_liberacion,
                MAX(
                    CASE
                        WHEN CAST(ev.a_estado AS TEXT) IN ('vendido_pendiente_entrega', 'vendido_entregado')
                        THEN ev.ts
                    END
                ) AS fecha_venta
            FROM ingreso_events ev
            WHERE ev.ticket_id=t.id
        ) ev_dates ON TRUE
        WHERE t.id=%s
    """, [
        DEFAULT_AUTORIZADO_POR,
        DEFAULT_FORMA_PAGO,
        DEFAULT_PLAZO_ENTREGA_TXT,
        DEFAULT_GARANTIA_TXT,
        DEFAULT_MANT_OFERTA_TXT,
        quote_id,
        ingreso_id,
    ], one=True)

    # Agregar serial_cambio si existe la columna
    try:
        row = _q(
            """
            SELECT 1 FROM information_schema.columns
             WHERE table_name='ingresos' AND column_name='serial_cambio'
               AND table_schema = ANY(current_schemas(true))
             LIMIT 1
            """,
            [],
            one=True,
        )
        if row:
            sc = _q("SELECT serial_cambio FROM ingresos WHERE id=%s", [ingreso_id], one=True)
            if isinstance(sc, dict):
                head["serial_cambio"] = sc.get("serial_cambio")
            else:
                try:
                    head["serial_cambio"] = sc[0] if sc else None
                except Exception:
                    pass
    except Exception:
        pass

    items = []
    if quote_id is not None:
        items = _q(
            """
            SELECT descripcion, qty
            FROM quote_items
            WHERE quote_id=%s
            ORDER BY id
            """,
            [quote_id],
        )

    # Accesorios normalizados -> construir texto amigable para el PDF
    accs = _q(
        """
          SELECT ca.nombre AS accesorio_nombre, ia.referencia, ia.descripcion
          FROM ingreso_accesorios ia
          JOIN catalogo_accesorios ca ON ca.id = ia.accesorio_id AND ca.activo
          WHERE ia.ingreso_id=%s
          ORDER BY ia.id
        """,
        [ingreso_id]
    )
    if accs:
        lines = []
        for a in accs:
            name = (a.get("accesorio_nombre") or "").strip()
            ref  = (a.get("referencia") or "").strip()
            des  = (a.get("descripcion") or "").strip()
            parts = [name]
            if ref:
                parts.append(f"ref: {ref}")
            if des:
                parts.append(des)
            lines.append(" - "+" | ".join(parts))
        acc_text = "\n".join(lines)
        if not (head.get("accesorios") or "").strip():
            head["accesorios"] = acc_text
        else:
            head["accesorios"] = (head["accesorios"] or "").strip() + "\n" + acc_text

    # Trabajos realizados: el texto anterior de la orden y lo realizado en la carga técnica.
    from . import technical_interventions as technical
    head["trabajos_realizados"] = technical.performed_work_text(ingreso_id, head.get("trabajos_realizados"))
    return head, items


def _first_non_empty(*vals) -> str:
    for v in vals:
        s = ("" if v is None else str(v)).strip()
        if s:
            return s
    return ""


def _customer_display_name(head: dict | None) -> str:
    data = head or {}
    current = _first_non_empty(data.get("cliente"))
    legal = _first_non_empty(data.get("cliente_razon_social"), current)
    alias = _first_non_empty(data.get("cliente_alias_interno"))
    if current and legal and current.casefold() != legal.casefold():
        return current
    return alias or current or legal or "Cliente"


def _compose_serial_internal(numero_serie, numero_interno) -> str:
    ns = (numero_serie or "").strip()
    ni = (numero_interno or "").strip()
    if ns and ni:
        return f"{ns} | {ni}"
    return ns or ni or ""


def _compose_modelo_variante(head: dict) -> str:
    modelo = _first_non_empty(head.get("modelo"))
    variante = _first_non_empty(head.get("equipo_variante"))
    return (f"{modelo} {variante}" if modelo else variante).strip()


def _compose_equipment_label(head: dict) -> str:
    """Build a compact equipment label similar to web catalogEquipmentLabel.

    Prefers: Tipo | Marca | (Modelo + Variante)
    Falls back gracefully if some parts are missing.
    """
    tipo = _first_non_empty(head.get("tipo_equipo_nombre"), head.get("equipo"))
    marca = _first_non_empty(head.get("marca"))
    modelo_comp = _compose_modelo_variante(head)
    parts = [p for p in (tipo, marca, modelo_comp) if p]
    return " | ".join(parts) if parts else _first_non_empty(head.get("equipo"), head.get("modelo"), head.get("marca"))


def _get_derivacion_data(ingreso_id: int, deriv_id: int | None = None) -> dict | None:
    """Fetch derivación data joined with ingreso/device/customer/model/provider.

    If deriv_id is None, use the latest derivación for the ingreso.
    """
    where = "WHERE ed.ingreso_id=%s"
    params: list = [ingreso_id]
    if deriv_id is not None:
        where += " AND ed.id=%s"
        params.append(deriv_id)
    customer_alias_select = _customer_alias_select()
    sql = f"""
        SELECT
            t.id AS ingreso_id,
            COALESCE(c.razon_social,'') AS cliente,
            COALESCE(c.razon_social, '') AS cliente_razon_social,
            {customer_alias_select},
            COALESCE(b.nombre,'') AS marca,
            COALESCE(m.nombre,'') AS modelo,
            m.tipo_equipo AS equipo,
            COALESCE(NULLIF(t.equipo_variante,''), NULLIF(d.variante,''), NULLIF(m.variante,'')) AS equipo_variante,
            COALESCE(d.numero_serie,'') AS numero_serie,
            COALESCE(d.numero_interno,'') AS numero_interno,
            COALESCE(t.informe_preliminar,'') AS informe_preliminar,
            ed.id           AS deriv_id,
            COALESCE(ed.remit_deriv,'')    AS remit_deriv,
            ed.fecha_deriv  AS fecha_deriv,
            COALESCE(ed.comentarios,'')    AS comentarios,
            COALESCE(pe.nombre,'')         AS proveedor
        FROM equipos_derivados ed
        JOIN ingresos t   ON t.id = ed.ingreso_id
        JOIN devices d    ON d.id = t.device_id
        JOIN customers c  ON c.id = d.customer_id
        LEFT JOIN marcas b ON b.id = d.marca_id
        LEFT JOIN models m ON m.id = d.model_id
        LEFT JOIN proveedores_externos pe ON pe.id = ed.proveedor_id
        {where}
        ORDER BY ed.fecha_deriv DESC, ed.id DESC
        LIMIT 1
    """
    return _q(sql, params, one=True)


def render_remito_derivacion_pdf(ingreso_id: int, deriv_id: int | None = None, printed_by: str = ""):
    """Render two-section Derivación receipt (Original/Duplicado).

    Layout inspired by render_remito_salida_pdf, but simplified, no accessories, and
    emphasizing provider, reference, and comments.
    """
    head = _get_derivacion_data(ingreso_id, deriv_id)
    if not head:
        return b"", f"RemitoDerivacion_{ingreso_id}.pdf"

    empresa = _get_empresa_facturar(ingreso_id)
    _LOGO_THIS = _logo_path_for_company(empresa)

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)

    W, H = A4
    margin = 12 * mm
    gap = 8 * mm
    ROW_H = 5 * mm
    ROW_GAP = 4.2 * mm
    SIGN_H = 5 * mm
    F_FIELD = 7.4
    F_LABEL = 6.8
    P_LH = 3.6 * mm

    usable_h = H - 2 * margin
    part_h = (usable_h - gap) / 2.0

    def draw_logo(x, y, w=24 * mm):
        candidates = []
        if _LOGO_THIS:
            candidates.append(_LOGO_THIS)
        env = os.environ.get("LOGO_PATH")
        if env:
            candidates.append(env)
        if LOGO_PATH:
            candidates.append(LOGO_PATH)
        candidates += [
            os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-empresa.png"),
            os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-empresa.png"),
        ]
        for p in candidates:
            try:
                if p and os.path.exists(p):
                    c.drawImage(ImageReader(p), x, y, width=w, height=w/2.62, preserveAspectRatio=True, mask='auto')
                    return
            except Exception:
                continue

    def box(x, y, w, h):
        c.rect(x, y, w, h, stroke=1, fill=0)

    def _truncate_to_width(text, font, fsz, max_w):
        try:
            if pdfmetrics.stringWidth(text, font, fsz) <= max_w:
                return text
        except Exception:
            return text

        ell = "..."
        try:
            ell_w = pdfmetrics.stringWidth(ell, font, fsz)
        except Exception:
            ell_w = 0
        if max_w <= ell_w:
            return ell

        max_txt_w = max_w - ell_w
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            try:
                w_mid = pdfmetrics.stringWidth(text[:mid], font, fsz)
            except Exception:
                w_mid = 0
            if w_mid <= max_txt_w:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo] + ell

    def label_value(x, y, w, h, label, value, fsz=F_FIELD, bold=False, label_fsz=F_LABEL):
        c.setFont("Helvetica", label_fsz); c.setFillColor(colors.grey)
        c.drawString(x, y + h + 1.4 * mm, label)
        c.setFillColor(colors.black)
        box(x, y, w, h)

        font = "Helvetica-Bold" if bold else "Helvetica"
        text = str(value or "-")
        max_w = w - 2.8 * mm  # 1.4mm padding left + right
        draw_fsz = fsz
        try:
            text_w = pdfmetrics.stringWidth(text, font, draw_fsz)
        except Exception:
            text_w = None
        if text_w and text_w > max_w:
            min_fsz = 5.2
            draw_fsz = max(min_fsz, draw_fsz * (max_w / text_w))
            try:
                text_w = pdfmetrics.stringWidth(text, font, draw_fsz)
            except Exception:
                text_w = None
            if text_w and text_w > max_w:
                text = _truncate_to_width(text, font, draw_fsz, max_w)

        c.setFont(font, draw_fsz)
        c.drawString(x + 1.4 * mm, y + 1.2 * mm, text)

    def paragraph_in_box(x, y, w, h, title, text, fsz=F_FIELD):
        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(x, y + h + 1.4 * mm, title)
        c.setFillColor(colors.black)
        box(x, y, w, h)
        c.setFont("Helvetica", fsz)
        max_w = w - 3.6 * mm
        lines = _wrap_lines(text or "-", "Helvetica", fsz, max_w)
        ty = y + h - 3.0 * mm
        for ln in lines:
            if ty < y + 2.0 * mm:
                break
            c.drawString(x + 1.8 * mm, ty, ln)
            ty -= P_LH

    def big_title(y_top):
        x = margin + 6 * mm
        c.setFont("Helvetica", 10.2)
        title_txt = "Orden Interna de Servicio :"
        c.drawString(x, y_top - 5 * mm, title_txt)
        try:
            title_w = pdfmetrics.stringWidth(title_txt, "Helvetica", 10.2)
        except Exception:
            title_w = 75
        c.setFont("Helvetica-Bold", 12.8)
        c.drawString(x + title_w + 3 * mm, y_top - 5 * mm, f"{head['ingreso_id']}")
        # Subtí­tulo
        c.setFont("Helvetica-Bold", 11)
        c.drawString(x, y_top - 12 * mm, "EQUIPO DERIVADO")
        # Logo
        draw_logo(W - margin - 26 * mm, y_top - 10 * mm, w=24 * mm)

    def field_grid(y_top, height):
        inner_x = margin + 6 * mm
        inner_w = W - 2 * margin - 12 * mm
        y = y_top - 18 * mm

        # r1: Derivado a | Fecha (sin remito/referencia)
        label_value(inner_x, y - ROW_H, 90 * mm, ROW_H, "Derivado a", head.get("proveedor"))
        label_value(inner_x + 92 * mm, y - ROW_H, 36 * mm, ROW_H, "Fecha",
                    (head.get("fecha_deriv") or datetime.now().date()).strftime("%d/%m/%y"), bold=True)
        y -= (ROW_H + ROW_GAP)

        # r2: Equipo (compose) | MG
        comp = _compose_equipment_label(head)
        label_value(inner_x, y - ROW_H, 110 * mm, ROW_H, "Equipo", comp)
        label_value(inner_x + 112 * mm, y - ROW_H, 30 * mm, ROW_H, "MG", head.get("numero_interno") or "")
        y -= (ROW_H + ROW_GAP)

        # r3: Marca | Modelo | NumeroSerie
        label_value(inner_x, y - ROW_H, 52 * mm, ROW_H, "Marca", head.get("marca"))
        label_value(inner_x + 54 * mm, y - ROW_H, 38 * mm, ROW_H, "Modelo", _compose_modelo_variante(head) or head.get("modelo"))
        label_value(inner_x + 95 * mm, y - ROW_H, 36 * mm, ROW_H, "NumeroSerie", head.get("numero_serie"))
        y -= (ROW_H + ROW_GAP)

        # r4: Informe preliminar
        paragraph_in_box(inner_x, y - 16 * mm, inner_w, 16 * mm, "Informe preliminar", head.get("informe_preliminar"))
        y -= (16 * mm + ROW_GAP)

        # r5: Observaciones (comentarios derivación)
        obs_h = 26 * mm
        paragraph_in_box(inner_x, y - obs_h, inner_w, obs_h, "Observaciones", head.get("comentarios"))
        y -= (obs_h + 7.6 * mm)

        # Firma y aclaración
        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(inner_x, y, "Recibido:")
        c.setFillColor(colors.black); box(inner_x + 18 * mm, y - (SIGN_H/2), 60 * mm, SIGN_H)
        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(inner_x + 88 * mm, y, "Aclaracion:")
        c.setFillColor(colors.black); box(inner_x + 110 * mm, y - (SIGN_H/2), 60 * mm, SIGN_H)

    def draw_form(y_top, height, leyenda):
        c.rect(margin, y_top - height, W - 2 * margin, height, stroke=1, fill=0)
        big_title(y_top)
        field_grid(y_top, height)
        c.setFont("Helvetica", 7.0)
        c.drawRightString(W - margin - 2 * mm, y_top - height + 3.5 * mm, leyenda)
        if printed_by:
            c.drawString(margin + 6 * mm, y_top - height + 3.5 * mm, f"Impreso por: {printed_by}")

    # Doble formulario: ORIGINAL y DUPLICADO
    y = H - margin
    draw_form(y, part_h, "ORIGINAL")
    y -= (part_h + gap)
    draw_form(y, part_h, "DUPLICADO")

    c.showPage(); c.save()
    pdf_bytes = buf.getvalue(); buf.close()
    return pdf_bytes, f"RemitoDerivacion_{ingreso_id}.pdf"

# Logo: detectar primera ruta disponible (permite logo-app.png)
def _detect_logo_path():
    env = os.environ.get("LOGO_PATH") or os.environ.get("SEPID_LOGO_PATH")
    candidates = [
        env,
        # rutas comunes en contenedor
        "/app/staticfiles/branding/logo-app.png",
        "/app/staticfiles/logo-app.png",
        "/app/staticfiles/logo.png",
        # rutas dentro del repo (dev local)
        os.path.join(settings.BASE_DIR, "service", "static", "branding", "logo-app.png"),
        os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-empresa.png"),
        os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-app.png"),
        os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-empresa.png"),
        os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-app.png"),
        os.path.join(settings.BASE_DIR, "service", "static", "logo-app.png"),
        os.path.join(settings.BASE_DIR, "service", "static", "logo.png"),
    ]
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return None

LOGO_PATH = _detect_logo_path()

# --- Empresa/branding helpers ---
def _get_empresa_facturar(ingreso_id: int) -> str:
    """Returns 'SEPID' (default), 'MGBIO' or 'TEST' from ingresos."""
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT column_name FROM information_schema.columns
                 WHERE table_name = 'ingresos'
                   AND column_name IN ('empresa_facturar', 'empresa_bejerman')
                   AND table_schema = ANY(current_schemas(true))
                """
            )
            columns = {row[0] for row in cur.fetchall()}
            if not columns:
                return "SEPID"
            if "empresa_facturar" in columns and "empresa_bejerman" in columns:
                cur.execute(
                    "SELECT COALESCE(NULLIF(empresa_facturar, ''), NULLIF(empresa_bejerman, ''), 'SEPID') FROM ingresos WHERE id=%s",
                    [ingreso_id],
                )
            elif "empresa_facturar" in columns:
                cur.execute("SELECT COALESCE(NULLIF(empresa_facturar, ''), 'SEPID') FROM ingresos WHERE id=%s", [ingreso_id])
            else:
                cur.execute("SELECT COALESCE(NULLIF(empresa_bejerman, ''), 'SEPID') FROM ingresos WHERE id=%s", [ingreso_id])
            row = cur.fetchone()
            code = str((row[0] if row else None) or "SEPID").strip().upper()
            return code if code in {"SEPID", "MGBIO", "TEST"} else "SEPID"
    except Exception:
        return "SEPID"


def _logo_path_for_company(code: str) -> str | None:
    """Return a best-effort path to a company logo that exists on disk.

    Tries environment overrides first, then common container/static paths,
    and finally repo-local development paths.
    """
    candidates: list[str | None] = []

    if code == "MGBIO":
        # override especí­fica para la segunda marca
        candidates.append(os.environ.get("LOGO_PATH_2"))
        # variantes habituales del nombre del archivo
        candidates += [
            "/app/staticfiles/branding/logo-empresa-2.png",
            "/app/staticfiles/logo-empresa-2.png",
            os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-empresa-2.png"),
            os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-empresa-2.png"),
        ]
    elif code == "TEST":
        candidates.append(os.environ.get("LOGO_PATH_TEST"))
        candidates += [
            "/app/staticfiles/branding/logo-empresa-test.png",
            "/app/staticfiles/logo-empresa-test.png",
            os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-empresa-test.png"),
            os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-empresa-test.png"),
        ]

    # Comunes a cualquier marca
    candidates += [
        os.environ.get("LOGO_PATH"),
        "/app/staticfiles/branding/logo-app.png",
        "/app/staticfiles/logo-app.png",
        os.path.join(settings.BASE_DIR, "service", "static", "branding", "logo-app.png"),
        os.path.join(settings.BASE_DIR, "service", "static", "logo-app.png"),
        os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-empresa.png"),
        os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-empresa.png"),
        LOGO_PATH,
        "/app/staticfiles/logo.png",
        os.path.join(settings.BASE_DIR, "service", "static", "logo.png"),
    ]

    for cand in candidates:
        try:
            if cand and os.path.exists(cand):
                return cand
        except Exception:
            continue
    return None


def _company_header_lines(code: str):
    """Returns (L1 address, L2 company name, L3 'CUIT ...') for given company code.

    Safe defaults are provided and variables are always defined to avoid runtime errors.
    """
    if code == "MGBIO":
        name = os.environ.get("COMPANY_NAME_2", "MG BIO")
        addr = os.environ.get("COMPANY_HEADER_L1_2") or os.environ.get("COMPANY_HEADER_L1", "")
        cuit = os.environ.get("COMPANY_FOOTER_CUIT_2", "")
        return addr, name, (f"CUIT {cuit}" if cuit else "")
    if code == "TEST":
        name = os.environ.get("COMPANY_NAME_TEST", "Empresa de prueba")
        addr = os.environ.get("COMPANY_HEADER_L1_TEST") or os.environ.get("COMPANY_HEADER_L1", "")
        cuit = os.environ.get("COMPANY_FOOTER_CUIT_TEST", "")
        return addr, name, (f"CUIT {cuit}" if cuit else "")
    name = os.environ.get("COMPANY_NAME", "SEPID SA")
    addr = os.environ.get("COMPANY_HEADER_L1", "")
    cuit = os.environ.get("COMPANY_FOOTER_CUIT", "")
    return addr, name, (f"CUIT {cuit}" if cuit else "")

def _wrap_lines(text, font, size, max_width):
    """Corta texto por palabras para que entre en max_width."""
    text = (text or "").replace("\r", "")
    lines = []
    for raw_line in text.split("\n"):
        words = raw_line.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            trial = cur + " " + w
            if pdfmetrics.stringWidth(trial, font, size) <= max_width:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def _truncate_text_to_width(text, font, fsz, max_w):
    text = str(text or "")
    try:
        if pdfmetrics.stringWidth(text, font, fsz) <= max_w:
            return text
    except Exception:
        return text

    ell = "..."
    try:
        ell_w = pdfmetrics.stringWidth(ell, font, fsz)
    except Exception:
        ell_w = 0
    if max_w <= ell_w:
        return ell

    max_txt_w = max_w - ell_w
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        try:
            w_mid = pdfmetrics.stringWidth(text[:mid], font, fsz)
        except Exception:
            w_mid = 0
        if w_mid <= max_txt_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ell


def _fit_text_to_width(text, font, fsz, max_w, min_fsz=7.2):
    text = str(text or "-")
    if max_w <= 0:
        return text, fsz
    try:
        text_w = pdfmetrics.stringWidth(text, font, fsz)
    except Exception:
        return text, fsz
    if text_w <= max_w:
        return text, fsz

    draw_fsz = max(min_fsz, fsz * (max_w / text_w))
    try:
        text_w = pdfmetrics.stringWidth(text, font, draw_fsz)
    except Exception:
        return text, draw_fsz
    if text_w > max_w:
        text = _truncate_text_to_width(text, font, draw_fsz, max_w)
    return text, draw_fsz


def _draw_block(c, x, y, title, value, width, font="Helvetica", fsize=9, leading=12):
    """Dibuja un tí­tulo y un bloque multilí­nea sin detallar precios."""
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y, title)
    y -= 4
    c.setLineWidth(0.5)
    c.line(x, y, x + width, y)
    y -= leading
    c.setFont(font, fsize)
    max_text_width = width
    for line in _wrap_lines(value or "-", font, fsize, max_text_width):
        c.drawString(x, y, line)
        y -= leading
    return y

def _warranty_expiry_date(value):
    """Normaliza `devices.garantia_vence` a date."""
    if not value:
        return None
    try:
        if isinstance(value, datetime):
            resolved = timezone.localtime(value) if timezone.is_aware(value) else value
            return resolved.date()
        return value if hasattr(value, "year") else None
    except (AttributeError, TypeError, ValueError):
        return None


def _equipment_warranty_text(head: dict) -> str:
    """Estado de garantía del equipo, tal como lo ve el operador en la ficha.

    Se respeta el mismo binario Sí/No que muestra y edita la pantalla: el
    cálculo automático puede no encontrar la venta, pero quien recibe el equipo
    confirma o corrige la casilla, y el presupuesto no puede decir algo distinto
    de lo que se ve en el sistema.

    La fecha se imprime sólo cuando acompaña a la casilla. La casilla se sella
    al recibir el equipo y la fecha no se mueve: un ingreso que se presupuesta
    meses después puede cruzar el vencimiento, y "En garantía de fábrica (vence
    12/03/2025)" en un papel de 2026 se lee como un error del sistema. El año
    completo va porque acá es justamente el dato que define la cobertura.
    """
    vence = _warranty_expiry_date(head.get("garantia_vence"))
    vigente = vence is not None and vence >= timezone.localdate()
    if head.get("garantia"):
        return f"En garantía de fábrica (vence {vence:%d/%m/%Y})" if vigente else "En garantía de fábrica"
    if head.get("garantia_reparacion"):
        return "En garantía de reparación"
    if vence is not None and not vigente:
        return f"Fuera de garantía (venció {vence:%d/%m/%Y})"
    return "Fuera de garantía"


def _draw_equipment_panel(c, x, y, w, marca, modelo, numero_serie, numero_interno=None, equipo=None, remito=None, etiq_ok=None, garantia_txt=None):
    # Mostrar "Fajas de garantía: Abiertas" solo si las fajas NO están OK
    try:
        show_faja = not bool(etiq_ok)
    except Exception:
        show_faja = False
    # Renglones extra debajo de marca/modelo/serie. La garantía va primero porque es
    # lo que define si el trabajo se cobra.
    extra_rows = []
    if garantia_txt:
        extra_rows.append(("Garantía del equipo:", garantia_txt))
    if show_faja:
        extra_rows.append(("Fajas de garantía:", "Abiertas"))
    h = (24 * mm) + (len(extra_rows) * 6 * mm + 4 * mm if extra_rows else 0)
    c.setFillColor(colors.whitesmoke)
    c.roundRect(x, y - h, w, h, 4, stroke=0, fill=1)
    c.setFillColor(colors.black)
    c.roundRect(x, y - h, w, h, 4, stroke=1, fill=0)

    if equipo:
        c.setFont("Helvetica", 9)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 9); c.drawString(x + 5*mm, y - 7*mm, f"Equipo: {equipo}")

    if remito:
        c.setFont("Helvetica", 9); c.drawString(w- 50*mm, y - 7*mm, "Remito Ingreso:")
        c.setFont("Helvetica", 9); c.drawString(w- 50*mm + 70, y - 7*mm, str(remito))

    col_ws = [w * 0.3, w * 0.3, w * 0.4]
    col_x = [x, x + col_ws[0], x + col_ws[0] + col_ws[1]]
    base_y = y - 14*mm

    def col(ix, label, value, label_fsz=9):
        cx = col_x[ix] + 5*mm
        max_text_w = max(8 * mm, col_ws[ix] - 7 * mm)
        c.setFont("Helvetica", label_fsz)
        c.setFillColor(colors.grey)
        c.drawString(cx, base_y, label)
        c.setFillColor(colors.black)
        text, draw_fsz = _fit_text_to_width(value or "-", "Helvetica-Bold", 12, max_text_w, min_fsz=7.2)
        c.setFont("Helvetica-Bold", draw_fsz)
        c.drawString(cx, base_y - 6*mm, text)

    serial_txt = _compose_serial_internal(numero_serie, numero_interno)
    col(0, "Marca", (marca or "").upper())
    col(1, "Modelo", (modelo or "").upper())
    col(2, "Número Serie | Número interno", (serial_txt or "").upper(), label_fsz=8)
    row_y = y - 28*mm
    for label, value in extra_rows:
        c.setFont("Helvetica", 9)
        c.setFillColor(colors.grey)
        c.drawString(x + 5*mm, row_y, label)
        value_x = x + 5*mm + c.stringWidth(label, "Helvetica", 9) + 2*mm
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(value_x, row_y, _truncate_text_to_width(value, "Helvetica-Bold", 9, x + w - 5*mm - value_x))
        row_y -= 6*mm
    return y - h - 8

def render_quote_pdf(ingreso_id: int, quote_id: int | None = None):
    head, items = _get_data(ingreso_id, quote_id=quote_id)
    if not head:
        return None, None

    from . import technical_interventions as technical
    if head.get('quote_id') and technical.available():
        stored = technical.q("SELECT technical_snapshot,labor_snapshot FROM quotes WHERE id=%s", [head['quote_id']], one=True)
        if stored and stored['technical_snapshot']:
            snapshot = technical.json_object(stored['technical_snapshot'])
            head['descripcion_problema'] = snapshot.get('diagnostico','')
            # Una OS que pasó al método nuevo conserva primero el texto que tenía escrito.
            historical = (technical.q("SELECT COALESCE(trabajos_realizados,'') AS texto FROM ingresos WHERE id=%s",
                                      [ingreso_id], one=True) or {}).get('texto', '').strip()
            head['trabajos_realizados'] = '\n'.join(filter(None, [historical, technical.work_text(snapshot)]))
            labor = technical.json_object(stored.get('labor_snapshot'))
            if labor.get('modo_cobro')=='precio_final':
                head['trabajos_realizados'] += '\n' + labor['nombre_precio_final'] + ': precio final de la reparación, con mano de obra y repuestos incluidos.'

    # Recalcular totales desde items (evita depender de quotes.subtotal desactualizado)
    try:
        row = {"subtotal": 0}
        if head.get("quote_id"):
            row = _q(
                """
                SELECT COALESCE(SUM(qty*precio_u),0) AS subtotal
                FROM quote_items
                WHERE quote_id=%s
                """,
                [head.get("quote_id")],
                one=True,
            ) or {"subtotal": 0}
        subtotal_calc = Decimal(row.get("subtotal") or 0)
        iva_21_calc = subtotal_calc * Decimal("0.21")
        total_calc = subtotal_calc + iva_21_calc
        head["subtotal"], head["iva_21"], head["total"] = subtotal_calc, iva_21_calc, total_calc
    except Exception:
        pass

    # Empresa para logo/pie, pero los headers permanecen fijos como antes
    empresa = _get_empresa_facturar(ingreso_id)
    _LOGO_THIS = _logo_path_for_company(empresa)
    # Encabezado de empresa (fijo, indiferente de la empresa seleccionada)
    EMPRESA_LINEA1 = getattr(settings, "COMPANY_HEADER_L1", "Valdenegro 4578 C.A.B.A (1430)")
    EMPRESA_LINEA2 = getattr(settings, "COMPANY_HEADER_L2", "IMPORTADORES DE EQUIPOS")
    EMPRESA_LINEA3 = getattr(settings, "COMPANY_HEADER_L3", "MEDICOS Y REPARACIONES")

    
    # Ajustes de cliente/propietario para visualizacion (MGBIO y Particular)
    _apply_owner_display(head)

    cliente_display = _customer_display_name(head)
    title = f"{os_version_title(head.get('ingreso_id'), head.get('quote_version_num'))} {cliente_display}".strip()
    filename = quote_pdf_filename(title)

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(title)
    W, H = A4

    ml, mt = 18*mm, 18*mm
    y = H - mt

    # logo en encabezado
    # Logo: intentar por empresa y si falla usar el global
    _logo_candidates = []
    if _LOGO_THIS:
        _logo_candidates.append(_LOGO_THIS)
    if LOGO_PATH:
        _logo_candidates.append(LOGO_PATH)
    for _lp in _logo_candidates:
        if _lp and os.path.exists(_lp):
            try:
                logo_w = 50 * mm
                x_logo = W/3 - logo_w
                c.drawImage(
                    ImageReader(_lp),
                    x_logo, y - 15*mm,
                    width=logo_w,
                    height=logo_w/2.62,
                    preserveAspectRatio=True,
                    mask='auto'
                )
                break
            except Exception:
                continue

    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(W - W/3+5*mm, y-4*mm, EMPRESA_LINEA2)
    c.drawCentredString(W - W/3+5*mm, y-9*mm, EMPRESA_LINEA3)
    c.setFont("Helvetica", 9)
    c.drawCentredString(W - W/3+5*mm, y-14*mm, EMPRESA_LINEA1)

    # Tí­tulo de OS a la derecha, debajo del encabezado de empresa
    c.setFont("Helvetica-Bold", 18)
    y_title = y - 25*mm
    c.drawCentredString(W/2, y_title, title)

    # Separación suficiente para no superponer con encabezado/tí­tulo
    y -= 27 *mm
    c.setLineWidth(0.8)
    c.line(ml, y, W-ml, y)
    y -= 10

    c.setFont("Helvetica", 11)
    c.drawString(ml, y, f"Señor(es): {cliente_display}")
    fecha = fecha_larga(head["fecha_emitido"])
    c.drawRightString(W - ml, y, fecha) 
    y -= 16

    # Datos adicionales del cliente
    try:
        c.setFont("Helvetica", 10)
        cuit_val = (head.get("cliente_cuit") or "").strip() or "-"
        c.drawString(ml, y, f"CUIT: {cuit_val}")
        y -= 14
        parts = []
        contacto = (head.get("cliente_contacto") or "").strip()
        tel1 = (head.get("cliente_telefono") or "").strip()
        tel2 = (head.get("cliente_telefono_2") or "").strip()
        email = (head.get("cliente_email") or "").strip()
        if contacto:
            parts.append(f"Contacto: {contacto}")
        tel = " / ".join([p for p in [tel1, tel2] if p])
        if tel:
            parts.append(f"Tel: {tel}")
        if email:
            parts.append(f"Email: {email}")
        if parts:
            c.drawString(ml, y, "   ".join(parts))
            y -= 16
    except Exception:
        pass

    y = _draw_equipment_panel(
        c, ml, y, W - 2*ml,
        head.get("marca"), _compose_modelo_variante(head) or head.get("modelo"), head.get("numero_serie"), head.get("numero_interno"),
        equipo=head.get("equipo"), remito=head.get("remito_ingreso"), etiq_ok=head.get("etiq_ok"),
        garantia_txt=_equipment_warranty_text(head),
    )
    y -= 5
    motivo_txt = (head.get("motivo") or "").strip()
    if motivo_txt:
        c.setFont("Helvetica", 9)
        max_w = W - 2 * ml
        for ln in _wrap_lines(f"Motivo: {motivo_txt}", "Helvetica", 9, max_w):
            c.drawString(ml, y, ln)
            y -= 11
        y -= 2
    if head.get("informe_preliminar"):
        y = _draw_block(c, ml, y, "Info. preliminar", head["informe_preliminar"], W-2*ml) - 6
    if head.get("accesorios"):
        y = _draw_block(c, ml, y, "Accesorios", head["accesorios"], W-2*ml) - 6



    y -= 15

    mats = []
    seen = set()
    for it in items or []:
        d = (it.get("descripcion") or "").strip()
        if not d:
            continue
        d_up = d.upper()
        if d_up not in seen:
            seen.add(d_up)
            mats.append(d_up)
    mat_text = "\n".join(mats) if mats else "-"
    # Se eliminó la sección "Mat. Reemplazar"
    # y = _draw_block(c, ml, y, "Mat. Reemplazar", mat_text, W-2*ml) - 4

    diag = (head.get("descripcion_problema") or "").strip()
    trab = (head.get("trabajos_realizados") or "").strip()
    diag_trab = (diag + ("\n" if diag and trab else "") + trab) or "-"
    y = _draw_block(c, ml, y, "Detalle Rep. (Diagnóstico / Trabajos a realizar)", diag_trab, W-2*ml) - 2


    # Imagenes adjuntas (2 por fila) con pie de foto usando el comentario u original_name
    try:
        media_rows = _q(
            """
            SELECT storage_path, thumbnail_path, comentario, original_name, mime_type
              FROM ingreso_media
             WHERE ingreso_id=%s
               AND LOWER(COALESCE(mime_type,'')) LIKE 'image/%%'
             ORDER BY created_at ASC, id ASC
            """,
            [ingreso_id],
        ) or []
    except Exception:
        media_rows = []
    media_rows = [m for m in media_rows if (m.get("storage_path") or m.get("thumbnail_path"))]
    if media_rows:
        price_reserved = 80 * mm  # espacio para totales y condiciones
        row_h = 58 * mm
        img_box_h = 60 * mm
        gutter = 6 * mm
        col_w = (W - 2 * ml - gutter) / 2
        available = y - price_reserved
        rows_fit = int(available // row_h)
        max_imgs = max(0, rows_fit * 2)
        imgs_to_draw = media_rows[:max_imgs]
        if imgs_to_draw:
            c.setFont("Helvetica-Bold", 10)
            c.drawString(ml, y, "Imagenes:")
            y -= 8
            rows_used = (len(imgs_to_draw) + 1) // 2
            for idx, img in enumerate(imgs_to_draw):
                row_idx = idx // 2
                col_idx = idx % 2
                y_row_top = y - row_idx * row_h
                x_col = ml + col_idx * (col_w + gutter)
                box_bottom = y_row_top - img_box_h

                path_img = (img.get("thumbnail_path") or img.get("storage_path") or "").strip()
                drew_image = False
                if path_img:
                    try:
                        with default_storage.open(path_img, "rb") as fh:
                            img_bytes = fh.read()
                        reader = ImageReader(BytesIO(img_bytes))
                        iw, ih = reader.getSize()
                        scale = min(col_w / float(iw or 1), img_box_h / float(ih or 1))
                        w = max(1.0, iw * scale)
                        h = max(1.0, ih * scale)
                        x_img = x_col + (col_w - w) / 2
                        y_img = box_bottom + (img_box_h - h) / 2
                        c.drawImage(reader, x_img, y_img, width=w, height=h, preserveAspectRatio=True, mask='auto')
                        drew_image = True
                    except Exception:
                        drew_image = False
                if not drew_image:
                    c.setStrokeColor(colors.lightgrey)
                    c.rect(x_col, box_bottom, col_w, img_box_h, stroke=1, fill=0)
                    c.setStrokeColor(colors.black)
                else:
                    # Borde fino alrededor de la imagen
                    #c.setLineWidth(0.4)
                    #c.rect(x_col, box_bottom, col_w, img_box_h, stroke=1, fill=0)
                    c.setLineWidth(1)  # restaurar

                caption = (img.get("comentario") or "").strip()
                if caption:
                    c.setFont("Helvetica", 8)
                    cap_lines = _wrap_lines(caption, "Helvetica", 8, col_w)
                    cap_y = box_bottom - 7
                    for ln in cap_lines[:2]:
                        c.drawString(x_col, cap_y, ln)
                        cap_y -= 9

            y -= rows_used * row_h
            y -= 8

    y -= 12
    c.setLineWidth(0.6); c.line(ml, y, W-ml, y); y -= 10
    c.setFont("Helvetica", 10)
    c.drawRightString(ml + 140*mm, y, "Total Neto :")
    c.drawRightString(W - ml, y, f"$ {money_es(Decimal(head['subtotal']))}")
    y -= 14
    c.drawRightString(ml + 140*mm, y, "IVA:")
    c.drawRightString(W - ml, y, f"$ {money_es(Decimal(head['iva_21']))}")
    y -= 14
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(ml + 140*mm, y, "Total:")
    c.drawRightString(W - ml, y, f"$ {money_es(Decimal(head['total']))}")
    y -= 50

    c.setFont("Helvetica", 10)
    forma_pago = head.get("forma_pago") or DEFAULT_FORMA_PAGO
    plazo_entrega_txt = head.get("plazo_entrega_txt") or DEFAULT_PLAZO_ENTREGA_TXT
    garantia_txt = head.get("garantia_txt") or DEFAULT_GARANTIA_TXT
    mant_oferta_txt = head.get("mant_oferta_txt") or DEFAULT_MANT_OFERTA_TXT
    c.drawString(ml, y, f"PlazoEntrega: {plazo_entrega_txt}")
    c.drawRightString(W - ml, y, f"FormaPago: {forma_pago}"); y -= 12
    c.drawString(ml, y, f"Garantía: {garantia_txt}")
    c.drawRightString(W - ml, y, f"Mant. de Oferta: {mant_oferta_txt}"); y -= 18

    y -= 25
    c.drawString(ml, y, "Atte. Serv.Técnico"); y -= 14
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(ml, y, "Ante cualquier duda esperamos su llamado")

    # --- Pie de página con datos de contacto (sin alterar layout superior) ---
    try:
        footer_email = getattr(settings, "COMPANY_FOOTER_EMAIL", None)
        footer_web = getattr(settings, "COMPANY_FOOTER_WEB", None)
        footer_wa = getattr(settings, "COMPANY_FOOTER_WHATSAPP", None)
        parts = []
        if footer_email:
            parts.append(footer_email)
        if footer_web:
            parts.append(footer_web)
        if footer_wa:
            parts.append(f"WhatsApp: {footer_wa}")
        if parts:
            c.setFont("Helvetica", 8)
            c.setFillColor(colors.grey)
            c.drawCentredString(W/2, 10*mm, " | ".join(parts))
            c.setFillColor(colors.black)
    except Exception:
        # Nunca romper el render del PDF por el pie de página
        pass

    c.showPage()
    c.save()
    pdf = buf.getvalue(); buf.close()
    return filename, pdf  # <- MISMA FIRMA QUE TENÍAS

def _fetchone_dict(cur):
    row = cur.fetchone()
    if not row:
        return None
    cols = [c[0] for c in cur.description]
    return dict(zip(cols, row))

# =========================
# ORDEN DE SALIDA / REMITO
# =========================
def _exit_order_net_charge(head, rejected_budget_context):
    """Neto que se cobra, para la caja "Costo neto" de la orden de salida.

    Con el presupuesto rechazado, el neto del presupuesto es justo lo que NO se
    cobra: lo que va en la caja es el cobro pactado por la revision. El rechazo
    y la resolucion se cargan por caminos distintos (un equipo que pasa por "No
    se repara" sale con resolucion `no_reparado` aunque su presupuesto figure
    rechazado), asi que mirar solo la resolucion dejaba salir el importe del
    presupuesto.

    Devuelve None cuando el presupuesto esta rechazado y nadie cargo el cobro:
    la caja sale en blanco para completarla a mano, nunca con el presupuesto.
    """
    resolucion = str(head.get("resolucion") or "").strip().lower()
    quote_estado = str(head.get("quote_estado") or "").strip().lower()
    if resolucion != "presupuesto_rechazado" and quote_estado != "rechazado":
        try:
            return Decimal(head.get("subtotal") or 0)
        except Exception:
            return Decimal(0)
    cobro = rejected_budget_context.get("presupuesto_rechazado_cobro_neto")
    if cobro is None:
        return None
    try:
        return Decimal(str(cobro))
    except Exception:
        return None


def render_remito_salida_pdf(ingreso_id: int, printed_by: str = ""):
    """
    Orden de salida en 3 franjas (proporción 2-2-1).
    Cajas de 5 mm de alto y separación vertical (ROW_GAP) aumentada +3 mm para evitar solapes.
    """
    head, _items = _get_data(ingreso_id)
    if not head:
        return b"", f"Remito_{ingreso_id}.pdf"
    rejected_budget_context = get_rejected_budget_context(ingreso_id)
    rejected_quote = rejected_budget_context.get("rejected_quote")

    # Recalculate totals from items to avoid stale quote data
    try:
        row = {"subtotal": 0}
        if head.get("quote_id"):
            row = _q(
                """
                SELECT COALESCE(SUM(qty*precio_u),0) AS subtotal
                FROM quote_items
                WHERE quote_id=%s
                """,
                [head.get("quote_id")],
                one=True,
            ) or {"subtotal": 0}
        subtotal_calc = Decimal(row.get("subtotal") or 0)
        iva_21_calc = subtotal_calc * Decimal("0.21")
        total_calc = subtotal_calc + iva_21_calc
        head["subtotal"], head["iva_21"], head["total"] = subtotal_calc, iva_21_calc, total_calc
    except Exception:
        # Si falla el calculo, continuamos con los valores existentes
        pass
    costo_neto = _exit_order_net_charge(head, rejected_budget_context)
    if costo_neto is None:
        head["subtotal"] = head["iva_21"] = head["total"] = None
        costo_neto_txt = ""
    else:
        head["subtotal"] = costo_neto
        head["iva_21"] = costo_neto * Decimal("0.21")
        head["total"] = costo_neto + head["iva_21"]
        costo_neto_txt = f"$ {money_es(costo_neto)}"
    head["presupuesto_rechazado_summary"] = rejected_quote

        # Ajustes de cliente/propietario para visualizacion (MGBIO y Particular)
    _apply_owner_display(head)

    empresa = _get_empresa_facturar(ingreso_id)
    L1, L2, L3 = _company_header_lines(empresa)
    _LOGO_THIS = _logo_path_for_company(empresa)

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)

    # --- Geometrí­a A4 ---
    W, H = A4
    margin = 12 * mm
    gap = 6 * mm
    GRID_DOWN = 4 * mm  # bajar grilla medio cm

    usable_h = H - 2 * margin
    part = (usable_h - 2 * gap) / 5.0      # 5 partes -> 2-2-1
    h_each_form = 2 * part
    h_label     = 1 * part

    # ---- Dimensiones de campos ----
    ROW_H   = 5 * mm          # alto de las cajas
    ROW_GAP = 4.4 * mm        # <<< antes ~1.4mm; +3mm para más aire
    SIGN_H  = 5 * mm          # alto caja de firma
    F_FIELD = 7.4             # fuente dentro de las cajas
    F_LABEL = 6.8             # fuente de etiquetas
    P_LH    = 3.6 * mm        # leading de párrafo en Observaciones

    def draw_logo(x, y, w=24 * mm):
        # Probar varias rutas posibles para aumentar la robustez
        candidates = []
        if _LOGO_THIS:
            candidates.append(_LOGO_THIS)
        candidates.append(os.environ.get("LOGO_PATH"))
        if LOGO_PATH:
            candidates.append(LOGO_PATH)
        # rutas dentro del repo por si el env está mal configurado en dev
        candidates += [
            os.path.join(settings.BASE_DIR, "web", "public", "branding", "logo-empresa.png"),
            os.path.join(settings.BASE_DIR, "..", "web", "public", "branding", "logo-empresa.png"),
        ]
        for p in candidates:
            try:
                if p and os.path.exists(p):
                    c.drawImage(ImageReader(p), x, y, width=w, height=w/2.62,
                                preserveAspectRatio=True, mask='auto')
                    return
            except Exception:
                continue

    def box(x, y, w, h):
        c.rect(x, y, w, h, stroke=1, fill=0)

    def _truncate_to_width(text, font, fsz, max_w):
        try:
            if pdfmetrics.stringWidth(text, font, fsz) <= max_w:
                return text
        except Exception:
            return text

        ell = "..."
        try:
            ell_w = pdfmetrics.stringWidth(ell, font, fsz)
        except Exception:
            ell_w = 0
        if max_w <= ell_w:
            return ell

        max_txt_w = max_w - ell_w
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            try:
                w_mid = pdfmetrics.stringWidth(text[:mid], font, fsz)
            except Exception:
                w_mid = 0
            if w_mid <= max_txt_w:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo] + ell

    def label_value(x, y, w, h, label, value, fsz=F_FIELD, bold=False, label_fsz=F_LABEL):
        c.setFont("Helvetica", label_fsz); c.setFillColor(colors.grey)
        c.drawString(x, y + h + 1.4 * mm, label)
        c.setFillColor(colors.black)
        box(x, y, w, h)

        font = "Helvetica-Bold" if bold else "Helvetica"
        text = str(value or "-")
        max_w = w - 2.8 * mm  # 1.4mm padding left + right
        draw_fsz = fsz
        try:
            text_w = pdfmetrics.stringWidth(text, font, draw_fsz)
        except Exception:
            text_w = None
        if text_w and text_w > max_w:
            min_fsz = 5.2
            draw_fsz = max(min_fsz, draw_fsz * (max_w / text_w))
            try:
                text_w = pdfmetrics.stringWidth(text, font, draw_fsz)
            except Exception:
                text_w = None
            if text_w and text_w > max_w:
                text = _truncate_to_width(text, font, draw_fsz, max_w)

        c.setFont(font, draw_fsz)
        c.drawString(x + 1.4 * mm, y + 1.2 * mm, text)

    def observations_box(x, y, w, h, title, blocks, fsz=F_FIELD):
        """Observaciones a dos columnas: el texto largo ya no se corta a la mitad."""
        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(x, y + h + 1.4 * mm, title)
        c.setFillColor(colors.black)
        box(x, y, w, h)

        columns, size, leading, col_w = _layout_observation_columns(
            blocks, w, h, base_size=fsz, base_leading=P_LH
        )
        if len(columns) > 1 and columns[1]:
            # Sin la guía, el salto de la columna izquierda a la derecha no se lee.
            sep_x = x + OBS_PAD_X + col_w + OBS_COL_GAP / 2
            c.saveState()
            c.setStrokeColor(colors.HexColor("#c8c8c8"))
            c.setLineWidth(0.3)
            c.line(sep_x, y + 1.6 * mm, sep_x, y + h - 1.6 * mm)
            c.restoreState()
        for idx, column in enumerate(columns):
            cx = x + OBS_PAD_X + idx * (col_w + OBS_COL_GAP)
            ty = y + h - OBS_PAD_TOP
            for text, bold, indent in column:
                if text:
                    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
                    c.drawString(cx + indent, ty, text)
                ty -= leading

    def big_title(y_top):
        x = margin + 6 * mm
        # Tí­tulo y número de OS juntos
        c.setFont("Helvetica", 10.2)
        title_txt = "Orden Interna de Servicio :"
        c.drawString(x, y_top - 5 * mm, title_txt)
        # Calcular ancho del tí­tulo para ubicar el número pegado a la derecha
        try:
            title_w = pdfmetrics.stringWidth(title_txt, "Helvetica", 10.2)
        except Exception:
            title_w = 75  # fallback aproximado
        c.setFont("Helvetica-Bold", 12.8)
        c.drawString(x + title_w + 3 * mm, y_top - 5 * mm, f"{head['ingreso_id']}")
        # Logo arriba a la derecha (sin nombre de empresa ni dirección para evitar solapes)
        draw_logo(W - margin - 26 * mm, y_top - 10 * mm, w=24 * mm)

        # No dibujar nombre ni dirección; opcionalmente podrí­a mostrarse el CUIT si se desea.
        # Lo omitimos para asegurar que no tape los campos superiores.

        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(x, y_top - 11.5 * mm, "ENTREGA DE EQUIPO")
        c.setFont("Helvetica", 9.2)
        date_label, date_value = _exit_order_date_context(head)
        c.drawString(x + 35 * mm, y_top - 11.5 * mm, f"  —    {date_label}: ")
        c.drawString(x + 70 * mm, y_top - 11.5 * mm, date_value)
        c.setFont("Helvetica-Bold", 12.8)

    def field_grid(y_top, height):
        inner_x = margin + 6 * mm
        inner_w = W - 2 * margin - 12 * mm

        header_h = 10 * mm
        footer_h = 5 * mm
        content_h = height - header_h - footer_h

        # punto inicial (bajado) para la grilla
        y = y_top - header_h - 2 * mm - GRID_DOWN

        # alto de Observaciones ajustado al nuevo ROW_GAP
        obs_h = max(
            9 * mm,
            content_h - GRID_DOWN - (ROW_H + ROW_GAP) * 4 - SIGN_H - 7 * mm
        )

        # r1: Cliente | Fecha | CUIT (si Particular usa CUIT del propietario)
        cliente_rs = _customer_display_name(head)
        cliente_legal = _first_non_empty(head.get("cliente_razon_social"), head.get("cliente"))
        is_particular = (cliente_legal.lower() == "particular")
        comp_cliente = cliente_rs
        if is_particular:
            owner_nm = (head.get("propietario_nombre") or "").strip()
            if owner_nm:
                comp_cliente = f"Particular - {owner_nm}"
        label_value(inner_x, y - ROW_H, 74 * mm, ROW_H, "Cliente", comp_cliente)
        cuit_val = None
        if is_particular:
            cuit_val = (head.get("propietario_doc") or "").strip()
        else:
            cuit_val = (head.get("cliente_cuit") or "").strip()
        label_value(inner_x + 76 * mm, y - ROW_H, 25 * mm, ROW_H, "CUIT",
                    cuit_val or "")
        label_value(inner_x + 104 * mm, y - ROW_H, 66 * mm, ROW_H, "Contacto",
            head['cliente_contacto'], bold=False)
        
        y -= (ROW_H + ROW_GAP)

        # r2: Tipo de equipo | Marca | Modelo (agrandados; NS pasa al r3)
        r2_gap = 2 * mm
        r2_w1 = 64 * mm  # Tipo de equipo (antes 50mm)
        r2_w2 = 26 * mm  # Marca
        r2_w3 = inner_w - (r2_w1 + r2_w2 + 2 * r2_gap)  # Modelo (resto)
        r2_x1 = inner_x
        r2_x2 = r2_x1 + r2_w1 + r2_gap
        r2_x3 = r2_x2 + r2_w2 + r2_gap

        modelo_comp = _compose_modelo_variante(head)

        label_value(r2_x1, y - ROW_H, r2_w1, ROW_H, "Tipo de equipo", head.get("equipo"))
        label_value(r2_x2, y - ROW_H, r2_w2, ROW_H, "Marca", head.get("marca"))
        label_value(r2_x3, y - ROW_H, r2_w3, ROW_H, "Modelo", modelo_comp or head.get("modelo"))
        y -= (ROW_H + ROW_GAP)

        # r3: Número Serie | Número interno (a la izquierda de Motivo) | Motivo | Garantía | Resolución
        serial_comp = _compose_serial_internal(head.get("numero_serie"), head.get("numero_interno"))
        r3_gap = 2 * mm
        r3_w1 = 62 * mm  # mantener ancho (antes era ~62mm en r2)
        r3_w3 = 18 * mm  # garantía (Sí/No)
        r3_w4 = 38 * mm  # resolución
        r3_w2 = inner_w - (r3_w1 + r3_w3 + r3_w4 + 3 * r3_gap)  # motivo (resto)
        r3_x1 = inner_x
        r3_x2 = r3_x1 + r3_w1 + r3_gap
        r3_x3 = r3_x2 + r3_w2 + r3_gap
        r3_x4 = r3_x3 + r3_w3 + r3_gap

        # En un cambio de equipo este campo mostraba sólo el equipo que ingresó, que es
        # justamente el que NO se lleva el cliente. Se muestran los dos, con la etiqueta
        # diciendo cuál es cuál.
        serial_label = "Número Serie | Número interno"
        if (head.get("resolucion") or "").strip().lower() == "cambio":
            entregado = (head.get("serial_cambio") or "").strip()
            if entregado:
                serial_label = "Recibido | Entregado"
                serial_comp = f"{serial_comp}  ->  {entregado}"
        label_value(r3_x1, y - ROW_H, r3_w1, ROW_H, serial_label, serial_comp, fsz=6.8, label_fsz=6.2)
        label_value(r3_x2, y - ROW_H, r3_w2, ROW_H, "Motivo", head.get("motivo"))
        garantia_txt = "Sí" if head.get("garantia") else "No"
        label_value(r3_x3, y - ROW_H, r3_w3, ROW_H, "Garantía", garantia_txt)
        label_value(r3_x4, y - ROW_H, r3_w4, ROW_H, "Resolución", resolution_label(head.get("resolucion")))
        y -= (ROW_H + ROW_GAP)

        # r4: Accesorios (ancho completo)
        label_value(inner_x, y - ROW_H, inner_w, ROW_H, "Accesorios", head.get("accesorios"))
        y -= (ROW_H + ROW_GAP)

        # Observaciones (Descripción + Trabajos)
        obs_blocks = _exit_order_observation_blocks(head)
        try:
            if (head.get("resolucion") or "").strip().lower() == "cambio":
                sc_val = (head.get("serial_cambio") or "").strip()
                if sc_val:
                    recibido = _compose_serial_internal(
                        head.get("numero_serie"), head.get("numero_interno")
                    )
                    # El cliente se lleva otro equipo y el suyo queda acá: conviene que el
                    # papel que firma lo diga con todas las letras.
                    aviso = f"Cambio de equipo. Se entrega: {sc_val}."
                    if recibido:
                        aviso += f" El equipo recibido ({recibido}) queda en SEPID."
                    obs_blocks.insert(0, {"title": "", "body": aviso})
        except Exception:
            pass
        observations_box(inner_x, y - obs_h, inner_w, obs_h, "Observaciones", obs_blocks)
        y -= (obs_h + 2.6 * mm)

        rejected_summary = head.get("presupuesto_rechazado_summary")
        if rejected_summary:
            try:
                resumen_txt = (
                    f"Neto $ {money_es(Decimal(rejected_summary.get('subtotal') or 0))}"
                    f" | IVA 21% $ {money_es(Decimal(rejected_summary.get('iva_21') or 0))}"
                    f" | Total $ {money_es(Decimal(rejected_summary.get('total') or 0))}"
                )
            except Exception:
                resumen_txt = ""
            if resumen_txt:
                c.setFont("Helvetica", 6.8)
                c.setFillColor(colors.grey)
                c.drawString(inner_x, y, "Presupuesto rechazado:")
                c.setFillColor(colors.black)
                c.setFont("Helvetica-Bold", 6.8)
                c.drawString(inner_x + 33 * mm, y, resumen_txt)
                y -= 5.5 * mm

        # Firma y costo
        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(inner_x, y, "Recibido:")
        c.setFillColor(colors.black); box(inner_x + 18 * mm, y - (SIGN_H/2), 60 * mm, SIGN_H)

        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(inner_x + 111 * mm, y - 1 * mm, "Costo neto (SIN IVA):")
        # Draw box and value for net cost (subtotal)
        x_box = inner_x + 138 * mm
        w_box = 24 * mm
        y_box = y - (SIGN_H/2)
        c.setFillColor(colors.black)
        box(x_box, y_box, w_box, SIGN_H)
        c.setFont("Helvetica-Bold", F_FIELD)
        c.drawRightString(x_box + w_box - 1.4 * mm, y_box + 1.2 * mm, costo_neto_txt)

    def draw_form(y_top, height, leyenda):
        c.rect(margin, y_top - height, W - 2 * margin, height, stroke=1, fill=0)
        big_title(y_top)
        field_grid(y_top, height)
        c.setFont("Helvetica", 7.0)
        c.drawRightString(W - margin - 2 * mm, y_top - height + 3.5 * mm, leyenda)
        if printed_by:
            c.drawString(margin + 6 * mm, y_top - height + 3.5 * mm, f"Impreso por: {printed_by}")

    def draw_label(y_top, height):
        c.setDash(3, 2)
        c.line(margin, y_top, W - margin, y_top)
        c.setDash()
        c.rect(margin, y_top - height, W - 2 * margin, height, stroke=1, fill=0)
        x = margin + 6 * mm
        y = y_top - 10 * mm

        # Logo en la esquina superior derecha del recuadro de etiqueta
        draw_logo(W - margin - 26 * mm, y_top - 10 * mm, w=24 * mm)

        c.setFont("Helvetica-Bold", 13.0); c.drawString(x, y, f"OS {head['ingreso_id']}")
        y -= 8.5 * mm
        c.setFont("Helvetica", 10.0)
        c.drawString(x, y, f"Cliente: {_customer_display_name(head) or '-'}"); y -= 6.5 * mm
        serial_comp = _compose_serial_internal(head.get("numero_serie"), head.get("numero_interno"))
        c.drawString(x, y, f"Número Serie | Número interno: {serial_comp or '-'}"); y -= 6.5 * mm
        c.drawString(x, y, f"Equipo: {_compose_equipment_label(head) or (head.get('equipo') or '-')}"); y -= 10 * mm

        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(x, y, "Recibido:")
        c.setFillColor(colors.black); box(x + 18 * mm, y - (SIGN_H/2), 60 * mm, SIGN_H)

        c.setFont("Helvetica", F_LABEL); c.setFillColor(colors.grey)
        c.drawString(x + 118 * mm, y, "Costo Neto:")
        # Draw box and value for net cost (subtotal)
        x_box = x + 138 * mm
        w_box = 24 * mm
        y_box = y - (SIGN_H/2)
        c.setFillColor(colors.black)
        box(x_box, y_box, w_box, SIGN_H)
        c.setFont("Helvetica-Bold", F_FIELD)
        c.drawRightString(x_box + w_box - 1.4 * mm, y_box + 1.2 * mm, costo_neto_txt)

        base = getattr(settings, 'PUBLIC_WEB_URL', '').rstrip('/')
        url = f"{base}/ingresos/{head['ingreso_id']}"
        code = qr.QrCodeWidget(url)
        d = Drawing(60, 60); d.add(code)
        # Correr el QR a la izquierda para no superponer con el logo
        renderPDF.draw(d, c, W - margin - 80 * mm, y_top - height + 20 * mm)

    # --- 2-2-1 ---
    y = H - margin
    draw_form(y, h_each_form, "ORIGINAL")
    y -= (h_each_form + gap)
    draw_form(y, h_each_form, "DUPLICADO")
    y -= (h_each_form + gap)
    draw_label(y, h_label)

    c.showPage(); c.save()
    pdf_bytes = buf.getvalue(); buf.close()
    return pdf_bytes, f"Remito_{ingreso_id}.pdf"







