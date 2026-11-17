// Las planillas modernas se procesan en el navegador; sólo XLS necesita la API.
const XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

async function excelLibrary() {
  const module = await import("../../.vite/exceljs-browser.mjs");
  return module.default || module;
}

function cellText(cell) {
  let value = cell.value;
  if (value && typeof value === "object" && ("formula" in value || "sharedFormula" in value)) {
    value = value.result;
  }
  if (value == null) return "";
  if (typeof value === "object" && "error" in value) {
    throw new Error("La primera hoja contiene una celda con error de Excel.");
  }
  if (typeof value === "object" && Array.isArray(value.richText)) {
    return value.richText.map((part) => part.text || "").join("");
  }
  if (typeof value === "object" && "text" in value) return String(value.text || "");
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  if (typeof value === "number") {
    // Un identificador que Excel ya redondeó no se presenta como una serie confiable.
    // La notación científica activa la advertencia que ya tienen las cargas masivas.
    if (Number.isInteger(value) && (!Number.isSafeInteger(value) || Math.abs(value) >= 1e15)) {
      return value.toExponential();
    }
    const format = String(cell.numFmt || "");
    if (/^0+$/.test(format) && Number.isInteger(value)) {
      return (value < 0 ? "-" : "") + String(Math.abs(value)).padStart(format.length, "0");
    }
    if (/E[+-]0+/i.test(format)) return value.toExponential();
  }
  return String(value);
}

/** Primera hoja, dos columnas y filas vacías conservadas para no cambiar la numeración. */
export async function readSpreadsheetFile(file, { contexto, readXls } = {}) {
  const extension = String(file?.name || "").split(".").pop().toLowerCase();
  if (extension === "xls") {
    if (typeof readXls !== "function") throw new Error("No está disponible la lectura de archivos XLS.");
    const response = await readXls(file, contexto);
    if (!Array.isArray(response?.filas)) throw new Error("La API devolvió una planilla inválida.");
    return response.filas.map((row) => [String(row?.[0] ?? ""), String(row?.[1] ?? "")]);
  }
  if (extension === "csv") {
    const module = await import("papaparse");
    const Papa = module.default || module;
    const bytes = await file.arrayBuffer();
    let text;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      text = new TextDecoder("windows-1252").decode(bytes);
    }
    const result = Papa.parse(text, { dynamicTyping: false, skipEmptyLines: false });
    // Una columna sola es válida; Papa Parse no puede inferir su delimitador.
    const errors = result.errors.filter((error) => error.code !== "UndetectableDelimiter");
    if (errors.length) throw new Error("El archivo CSV tiene comillas o separadores inválidos.");
    return result.data.map((row) => [String(row?.[0] ?? ""), String(row?.[1] ?? "")]);
  }
  if (extension !== "xlsx") throw new Error("Seleccione un archivo XLSX, XLS o CSV.");
  const ExcelJS = await excelLibrary();
  const workbook = new ExcelJS.Workbook();
  try {
    await workbook.xlsx.load(await file.arrayBuffer());
  } catch {
    throw new Error("El archivo XLSX no es válido o está protegido.");
  }
  const sheet = workbook.worksheets[0];
  if (!sheet) return [];
  const rows = [];
  for (let index = 1; index <= sheet.rowCount; index += 1) {
    const row = sheet.getRow(index);
    rows.push([cellText(row.getCell(1)), cellText(row.getCell(2))]);
  }
  return rows;
}

/** Mantiene los números del reporte y permite columnas de texto en las plantillas. */
export async function createXlsxBuffer(rows, { sheetName = "Hoja1", widths = [], textRows = 0 } = {}) {
  const ExcelJS = await excelLibrary();
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(sheetName || "Hoja1");
  for (const values of rows || []) sheet.addRow(values);
  widths.forEach((width, index) => { sheet.getColumn(index + 1).width = width; });
  if (textRows > 0) {
    const columns = Math.max(rows?.[0]?.length || 0, widths.length);
    for (let column = 1; column <= columns; column += 1) {
      sheet.getColumn(column).numFmt = "@";
      for (let row = 2; row <= textRows + 1; row += 1) {
        const cell = sheet.getRow(row).getCell(column);
        cell.value = "";
        cell.numFmt = "@";
      }
    }
  }
  return workbook.xlsx.writeBuffer();
}

export async function downloadXlsx(filename, rows, options = {}) {
  const data = await createXlsxBuffer(rows, options);
  const url = URL.createObjectURL(new Blob([data], { type: XLSX_MIME }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // El navegador puede iniciar la lectura del Blob después de finalizar el click.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
