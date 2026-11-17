"""Lectura acotada de identificadores desde planillas XLS, sin persistencia."""

import math
import re
import struct

import xlrd


MAX_XLS_BYTES = 5 * 1024 * 1024
MAX_XLS_ROWS = 5_000


class PlanillaXlsError(ValueError):
    def __init__(self, message, *, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _number_text(value, number_format=""):
    if not math.isfinite(value):
        raise PlanillaXlsError("La planilla contiene un número inválido.")
    # Excel conserva como máximo 15 cifras significativas. No presentar una serie
    # larga como si fuera exacta: la notación científica activa la advertencia del alta.
    if abs(value) >= 10**15:
        return format(value, ".15e")
    mask = number_format.split(";", 1)[0].strip()
    if value.is_integer():
        integer = int(value)
        if re.fullmatch(r"0+", mask):
            return ("-" if integer < 0 else "") + str(abs(integer)).zfill(len(mask))
        return str(integer)
    return format(value, ".15g")


def _cell_text(book, cell):
    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    if cell.ctype == xlrd.XL_CELL_TEXT:
        return cell.value
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        number_format = ""
        if cell.xf_index is not None:
            xf = book.xf_list[cell.xf_index]
            number_format = book.format_map[xf.format_key].format_str
        return _number_text(float(cell.value), number_format)
    if cell.ctype == xlrd.XL_CELL_DATE:
        value = xlrd.xldate_as_datetime(cell.value, book.datemode)
        return value.isoformat(sep=" ").removesuffix(" 00:00:00")
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if cell.value else "FALSE"
    if cell.ctype == xlrd.XL_CELL_ERROR:
        raise PlanillaXlsError("La planilla contiene una celda con error de Excel.")
    return str(cell.value)


def leer_planilla_xls(contents):
    """Devuelve dos columnas de la primera hoja y conserva las filas vacías."""
    if not contents:
        raise PlanillaXlsError("El archivo está vacío.")
    if len(contents) > MAX_XLS_BYTES:
        raise PlanillaXlsError("El archivo supera el máximo de 5 MiB.", status_code=413)

    book = None
    try:
        book = xlrd.open_workbook(
            file_contents=contents, formatting_info=True, on_demand=True
        )
        if not book.nsheets:
            return []
        sheet = book.sheet_by_index(0)
        if sheet.nrows > MAX_XLS_ROWS:
            raise PlanillaXlsError("La primera hoja supera el máximo de 5.000 filas.")
        return [
            [
                _cell_text(book, sheet.cell(row, col)) if col < sheet.ncols else ""
                for col in range(2)
            ]
            for row in range(sheet.nrows)
        ]
    except PlanillaXlsError:
        raise
    except xlrd.XLRDError as exc:
        if "encrypt" in str(exc).lower() or "password" in str(exc).lower():
            raise PlanillaXlsError("No se admiten archivos XLS cifrados o protegidos con contraseña.") from exc
        raise PlanillaXlsError("El archivo no es una planilla XLS válida o está dañado.") from exc
    except (
        xlrd.compdoc.CompDocError, struct.error, IndexError, KeyError, TypeError,
        ValueError, OverflowError, EOFError, OSError, NotImplementedError, AssertionError,
    ) as exc:
        raise PlanillaXlsError("No se pudo leer la planilla XLS: el archivo está dañado.") from exc
    finally:
        if book is not None:
            book.release_resources()
