"""Preparación de entrada de equipo terminado MoviVac.

Este módulo prepara renglones; no emite comprobantes ni crea fichas de equipo.
La confirmación debe validar maestro, identidad, stock y evidencia antes de usarlos.
"""
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .device_identity import equipment_serial_key
from .repuestos_movimientos import CAUSA_KEY, verify_evidence


SUPPORTED_PRODUCTS = frozenset({"1101003", "1101005"})


def validate_finished_units(product_code, quantity, serials, *, controls_lot, max_lot_length):
    code = str(product_code or "").strip().upper()
    if code not in SUPPORTED_PRODUCTS:
        raise ValidationError("El artículo terminado no es un equipo MoviVac admitido.")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 10000:
        raise ValidationError({"cantidad": "La cantidad debe ser un entero entre 1 y 10000."})
    if controls_lot is not True:
        raise ValidationError("El equipo terminado debe controlar partidas en Bejerman.")
    if not isinstance(serials, (list, tuple)):
        raise ValidationError({"series": "Ingresá una lista de números de serie."})
    if isinstance(max_lot_length, bool) or not isinstance(max_lot_length, int) or max_lot_length <= 0:
        raise ValidationError("No se pudo verificar el largo permitido para la partida en Bejerman.")
    if len(serials) != quantity:
        raise ValidationError({"series": "Ingresá el número de serie físico de cada equipo terminado."})
    clean, seen = [], set()
    for value in serials:
        if not isinstance(value, str):
            raise ValidationError({"series": "Cada serie debe ser texto para conservar sus ceros iniciales."})
        value = value.strip()
        if not value or len(value) > max_lot_length or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValidationError({"series": "Hay una serie vacía, demasiado larga o con caracteres inválidos."})
        identity = equipment_serial_key(value)
        if not identity or identity in seen:
            raise ValidationError({"series": "Hay series repetidas o inválidas en la orden."})
        seen.add(identity)
        clean.append(value)
    return clean


def prepare_finished_entry(order_id, product_code, quantity, serials, *, controls_lot,
                           factor_conversion, max_lot_length, document_number):
    """Construye un borrador ENT/FAB con costo cero provisional; no lo envía."""
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id <= 0:
        raise ValidationError("La orden de producción no es válida.")
    code = str(product_code or "").strip().upper()
    units = validate_finished_units(code, quantity, serials, controls_lot=controls_lot,
                                    max_lot_length=max_lot_length)
    try:
        factor = Decimal(str(factor_conversion))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError("Falta verificar el factor de conversión del producto terminado.")
    if not factor.is_finite() or factor != Decimal(1):
        raise ValidationError("El producto terminado requiere revisar su segunda unidad de medida.")
    number = str(document_number or "").strip()
    if len(number) != 8 or not number.isascii() or not number.isdigit():
        raise ValidationError("Falta un número de comprobante ENT de ocho dígitos validado.")
    origin = f"NEXORA-PROD-{order_id}-ENT-VAL"
    if len(origin) > 50:
        raise ValidationError("La identificación de origen excede el largo permitido.")
    payload = [{
        "Comprobante_FechaEmision": timezone.localdate().isoformat(),
        "Comprobante_Tipo": "ENT", "Comprobante_Letra": "",
        "Comprobante_PtoVenta": "", "Comprobante_Numero": number,
        "Comprobante_Art_CodGen": code, "Comprobante_ArtCodTipo": "1",
        "Comprobante_ArtPartida": serial, "Comprobante_ArtDeposito": "VAL",
        "Comprobante_CantidadUM1": 1, "Comprobante_CantidadUM2": 1,
        "Comprobante_PrecioTotalMonLocal": 0, CAUSA_KEY: "FAB",
        "Comprobante_IdOrigen": origin,
    } for serial in units]
    return {
        "renglones": payload,
        "valuacion": {
            "tipo": "costo_cero_provisional",
            "costo_unitario_moneda_local": "0.00",
            "motivo": "pendiente_calculo_costo_real_componentes",
        },
        "registrar_ficha_nexora": False,
    }


def verify_finished_document(evidence, payload):
    """Comprueba documento; la valuación y la variación real se verifican aparte."""
    if not payload or any(row.get("Comprobante_Tipo") != "ENT" or
                          row.get(CAUSA_KEY) != "FAB" for row in payload):
        raise ValidationError("El borrador de entrada no es válido.")
    if not verify_evidence(evidence, payload):
        return False
    expected_number = str(payload[0].get("Comprobante_Numero") or "").strip()
    if any(str(row.get("document_number") or "").strip() != expected_number for row in evidence):
        raise ValueError("El n\u00famero del comprobante de entrada no coincide.")
    if any(str(row.get("cause") or "").strip().upper() != "FAB" for row in evidence):
        raise ValueError("El comprobante de entrada no registra la causa FAB.")
    return True



def inspect_finished_product(product_code, quantity, serials, *, reader):
    """Lee maestro y partidas históricas sin escribir ni confiar en valores faltantes."""
    code = str(product_code or "").strip().upper()
    if code not in SUPPORTED_PRODUCTS:
        raise ValidationError("La producción de placas no admite todavía ingreso de equipo terminado.")
    if reader is None:
        raise ValidationError("Falta el lector de Bejerman para validar el equipo terminado.")
    master_sql = """
        SELECT RTRIM(art_CodGen) AS codigo, RTRIM(art_CodEle1) AS elemento1,
               RTRIM(art_CodEle2) AS elemento2, RTRIM(art_CodEle3) AS elemento3,
               art_CtrlStock AS controla_stock, art_StockPart AS controla_partida,
               art_FactorConv AS factor_conversion
          FROM {database}.dbo.Articulos
         WHERE UPPER(RTRIM(art_CodGen))='__CODE__'
    """.replace("__CODE__", code)
    masters = reader(master_sql)
    if not isinstance(masters, list) or len(masters) != 1:
        raise ValidationError("El maestro del equipo terminado está ausente o es ambiguo.")
    master = masters[0]
    if str(master.get("codigo") or "").strip().upper() != code or any(
        str(master.get(field) or "").strip() for field in ("elemento1", "elemento2", "elemento3")
    ):
        raise ValidationError("El artículo terminado tiene variantes ambiguas en Bejerman.")
    positive = lambda value: str(value).strip().lower() in ("1", "true", "s", "si", "sí")
    if not positive(master.get("controla_stock")) or not positive(master.get("controla_partida")):
        raise ValidationError("El equipo terminado debe controlar stock y partida en Bejerman.")
    columns = reader("""
        SELECT CHARACTER_MAXIMUM_LENGTH AS longitud, DATA_TYPE AS tipo
          FROM {database}.INFORMATION_SCHEMA.COLUMNS
         WHERE TABLE_SCHEMA='dbo' AND TABLE_NAME='StockPar' AND COLUMN_NAME='stp_Partida'
    """)
    if not isinstance(columns, list) or len(columns) != 1:
        raise ValidationError("No se pudo verificar el largo de partida en Bejerman.")
    try:
        length = int(columns[0].get("longitud"))
    except (ValueError, TypeError):
        raise ValidationError("El largo de partida en Bejerman no es válido.")
    if str(columns[0].get("tipo") or "").strip().lower() not in ("varchar", "nvarchar", "char", "nchar"):
        raise ValidationError("El tipo de partida en Bejerman no es compatible.")
    cleaned = validate_finished_units(code, quantity, serials, controls_lot=True, max_lot_length=length)
    previous = reader("""
        SELECT RTRIM(stp_Partida) AS partida
          FROM {database}.dbo.StockPar
         WHERE UPPER(RTRIM(stpart_CodGen))='__CODE__'
           AND RTRIM(stpart_CodEle1)='' AND RTRIM(stpart_CodEle2)='' AND RTRIM(stpart_CodEle3)=''
    """.replace("__CODE__", code))
    if not isinstance(previous, list):
        raise ValidationError("No se pudo comprobar el historial de partidas del equipo terminado.")
    historical = reader("""
        SELECT DISTINCT RTRIM(mststp_Partida) AS partida
          FROM {database}.dbo.MovStock
         WHERE UPPER(RTRIM(mstart_CodGen))='__CODE__'
           AND RTRIM(mstart_CodEle1)='' AND RTRIM(mstart_CodEle2)='' AND RTRIM(mstart_CodEle3)=''
           AND RTRIM(mststp_Partida)<>''
    """.replace("__CODE__", code))
    if not isinstance(historical, list):
        raise ValidationError("No se pudo comprobar el historial de movimientos del equipo terminado.")
    keys = {equipment_serial_key(item) for item in cleaned}
    if any(equipment_serial_key(row.get("partida")) in keys for row in previous + historical):
        raise ValidationError({"series": "Un número de serie ya existe para este artículo en Bejerman."})
    return {"serials": cleaned, "controls_lot": True,
            "factor_conversion": master.get("factor_conversion"), "max_lot_length": length}


def require_unused_finished_number(document_number, *, reader, kind):
    number = str(document_number or "").strip()
    if len(number) != 8 or not number.isascii() or not number.isdigit() or kind not in ("SAL", "ENT"):
        raise ValidationError("El número o tipo de comprobante no es válido.")
    rows = reader("""
        SELECT TOP 1 RTRIM(cms_Nro) AS numero
          FROM {database}.dbo.CabMovS
         WHERE RTRIM(cmstco_Cod)='__KIND__' AND RTRIM(cms_Nro)='__NUMBER__'
    """.replace("__NUMBER__", number).replace("__KIND__", kind))
    if not isinstance(rows, list):
        raise ValidationError("No se pudo comprobar el número de comprobante en Bejerman.")
    if rows:
        raise ValidationError(f"El número de {kind} ya existe en Bejerman; requiere revisión.")


def finished_stock_snapshot(payload, rows, *, allow_absent=False):
    """Lee UM1 y UM2 reales por artículo y serie; nunca calcula una unidad desde otra."""
    from .bejerman_sdk import first_value
    from .repuestos_stock import decimal

    expected = {(str(item.get("Comprobante_Art_CodGen") or "").strip().upper(),
                 str(item.get("Comprobante_ArtPartida") or "").strip()) for item in payload}
    if not expected or len(expected) != len(payload):
        raise ValueError("Las partidas de entrada son inválidas o están duplicadas.")
    seen = {}
    for row in rows:
        key = (str(row.get("articleCode") or "").strip().upper(),
               str(row.get("partida") or "").strip())
        if key not in expected:
            continue
        if key in seen:
            raise ValueError("Bejerman devolvió varias filas para la misma partida de equipo.")
        raw = row.get("raw") or {}
        um2 = first_value(raw, ("Art_RealUM2", "ArtRealUM2", "RealUM2", "realQuantityUM2"))
        if um2 is None:
            um2 = row.get("realQuantityUM2")
        if row.get("realQuantity") is None or um2 is None:
            raise ValueError("Bejerman no informa ambas unidades de stock real del equipo.")
        value1, value2 = decimal(row["realQuantity"]), decimal(um2)
        if value1 < 0 or value2 < 0:
            raise ValueError("Bejerman informa stock negativo del equipo terminado.")
        seen[key] = (value1, value2)
    result = []
    for code, serial in sorted(expected):
        if (code, serial) not in seen:
            if not allow_absent:
                raise ValueError("Bejerman no informa el stock real de una partida ingresada.")
            # Ausencia solo se admite para la lectura previa a una partida comprobada como nueva.
            seen[(code, serial)] = (Decimal(0), Decimal(0))
        value1, value2 = seen[(code, serial)]
        result.append({"codigo": code, "partida": serial, "stock_real": str(value1),
                       "stock_real_um2": str(value2)})
    return result


def finished_stock_increased_exactly(before, after):
    old = {(row["codigo"], row["partida"]): row for row in before}
    new = {(row["codigo"], row["partida"]): row for row in after}
    if not old or len(old) != len(before) or len(new) != len(after) or set(old) != set(new):
        return False
    return all(Decimal(str(new[key]["stock_real"])) == Decimal(str(row["stock_real"])) + 1 and
               Decimal(str(new[key]["stock_real_um2"])) == Decimal(str(row["stock_real_um2"])) + 1
               for key, row in old.items())
