import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import { createXlsxBuffer, readSpreadsheetFile } from "./spreadsheets.js";
import { looksLikeScientificNotation } from "./alta-masiva.js";

const fileFrom = (name, data) => {
  const blob = new Blob([data]);
  return { name, arrayBuffer: () => blob.arrayBuffer() };
};

async function workbookLibrary() {
  const module = await import("../../.vite/exceljs-browser.mjs");
  return module.default || module;
}

test("el bundle del navegador acredita UUID corregido y excluye el dist precompilado", async () => {
  const metadata = JSON.parse(await fs.readFile(new URL("../../.vite/exceljs-browser.meta.json", import.meta.url), "utf8"));
  const bundle = await fs.readFile(new URL("../../.vite/exceljs-browser.mjs", import.meta.url));
  assert.equal(metadata.exceljs, "4.4.0");
  assert.equal(metadata.uuid, "11.1.1");
  assert.equal(metadata.sha256, createHash("sha256").update(bundle).digest("hex"));
  assert.ok(Object.keys(metadata.sources).length > 0);
  assert.equal(metadata.inputs.some((input) => input.includes("exceljs/dist/")), false);
  for (const [source, hash] of Object.entries(metadata.sources)) {
    const bytes = await fs.readFile(new URL("../../" + source, import.meta.url));
    assert.equal(hash, createHash("sha256").update(bytes).digest("hex"));
  }
});

test("el bundle sólo admite las operaciones de planillas en memoria", async () => {
  const ExcelJS = await workbookLibrary();
  const workbook = new ExcelJS.Workbook();
  workbook.addWorksheet("Equipos");
  assert.throws(() => workbook.csv, /Papa Parse/);
  await assert.rejects(workbook.xlsx.readFile("no-existe.xlsx"), /sistema de archivos/);
  await assert.rejects(workbook.worksheets[0].protect("clave"), /protección criptográfica/);
});

test("ExcelJS genera sus identificadores de formato con UUID corregido en el navegador", async () => {
  const ExcelJS = await workbookLibrary();
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet("Formato");
  sheet.addRow([1]);
  const rule = {
    type: "iconSet", iconSet: "3Triangles",
    cfvo: [{ type: "percent", value: 0 }, { type: "percent", value: 33 }, { type: "percent", value: 67 }],
  };
  sheet.addConditionalFormatting({ ref: "A1", rules: [rule] });
  await workbook.xlsx.writeBuffer();
  assert.match(rule.x14Id, /^\{[0-9A-F]{8}-[0-9A-F]{4}-4[0-9A-F]{3}-[89AB][0-9A-F]{3}-[0-9A-F]{12}\}$/);
});

test("CSV conserva ceros, columnas vacías, tildes y filas físicas", async () => {
  const file = fileFrom("equipos.csv", '\ufeffN/S;MG\r\n00123;MG 0001\r\n;\r\n"Serie; Ñ";MG 0002');
  const rows = await readSpreadsheetFile(file);
  assert.deepEqual(rows, [["N/S", "MG"], ["00123", "MG 0001"], ["", ""], ["Serie; Ñ", "MG 0002"]]);
});

test("CSV de una columna y codificación Windows conserva las series como texto", async () => {
  assert.deepEqual(await readSpreadsheetFile(fileFrom("series.csv", "00123\n00002")), [
    ["00123", ""], ["00002", ""],
  ]);
  const legacyText = Uint8Array.from([78, 47, 83, 59, 77, 71, 10, 78, 209, 48, 48, 49, 59, 77, 71, 32, 49]);
  assert.deepEqual(await readSpreadsheetFile(fileFrom("series.csv", legacyText)), [
    ["N/S", "MG"], ["NÑ001", "MG 1"],
  ]);
});

test("un CSV inválido no deja cargar un resultado parcial", async () => {
  await assert.rejects(readSpreadsheetFile(fileFrom("equipos.csv", 'N/S,MG\n"serie sin cerrar,MG 1')), /CSV/);
});

test("XLSX lee la primera hoja sin perder máscaras, filas vacías ni resultados de fórmulas", async () => {
  const ExcelJS = await workbookLibrary();
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet("Equipos");
  sheet.addRow(["N/S", "MG", "No se importa"]);
  sheet.addRow([123, "MG 0001"]);
  sheet.getCell("A2").numFmt = "00000";
  sheet.addRow([]);
  sheet.addRow(["001234567890123456789", "Ñandú"]);
  sheet.addRow([{ formula: '"ABC"&"001"', result: "ABC001" }, ""]);
  workbook.addWorksheet("Otra hoja").addRow(["No se importa"]);
  const rows = await readSpreadsheetFile(fileFrom("equipos.xlsx", await workbook.xlsx.writeBuffer()));
  assert.deepEqual(rows, [
    ["N/S", "MG"], ["00123", "MG 0001"], ["", ""],
    ["001234567890123456789", "Ñandú"], ["ABC001", ""],
  ]);
});

test("un número ya inseguro en Excel conserva la advertencia de notación científica", async () => {
  const buffer = await createXlsxBuffer([["N/S"], [12345678901234568], [1234567890123456]]);
  const rows = await readSpreadsheetFile(fileFrom("serie.xlsx", buffer));
  assert.equal(looksLikeScientificNotation(rows[1][0]), true);
  assert.equal(looksLikeScientificNotation(rows[2][0]), true);
});

test("las plantillas conservan ancho y formato Texto hasta la última fila editable", async () => {
  const ExcelJS = await workbookLibrary();
  for (const spec of [
    { rows: [["N/S", "MG"]], sheetName: "Equipos", widths: [24, 14], textRows: 100 },
    { rows: [["NS"]], sheetName: "NS", widths: [28], textRows: 500 },
    { rows: [["Partida"]], sheetName: "Partidas", widths: [28], textRows: 500 },
  ]) {
    const workbook = new ExcelJS.Workbook();
    await workbook.xlsx.load(await createXlsxBuffer(spec.rows, spec));
    const sheet = workbook.worksheets[0];
    assert.equal(sheet.name, spec.sheetName);
    spec.widths.forEach((width, index) => {
      assert.equal(sheet.getColumn(index + 1).width, width);
      assert.equal(sheet.getRow(spec.textRows + 1).getCell(index + 1).numFmt, "@");
    });
    sheet.getCell("A2").value = "00123";
    const rows = await readSpreadsheetFile(fileFrom("plantilla.xlsx", await workbook.xlsx.writeBuffer()));
    assert.equal(rows[1][0], "00123");
  }
});

test("la exportación de Repuestos conserva textos, números y columnas adicionales", async () => {
  const ExcelJS = await workbookLibrary();
  const workbook = new ExcelJS.Workbook();
  await workbook.xlsx.load(await createXlsxBuffer([
    ["Código", "Descripción", "Cantidad", "Costo"], ["00123", "Repuesto Ñ", 2, 1234.5],
  ], { sheetName: "Repuestos" }));
  const sheet = workbook.getWorksheet("Repuestos");
  assert.equal(sheet.getCell("A2").value, "00123");
  assert.equal(sheet.getCell("B2").value, "Repuesto Ñ");
  assert.equal(sheet.getCell("C2").value, 2);
  assert.equal(sheet.getCell("D2").value, 1234.5);
});

test("sólo XLS usa el lector autenticado con su contexto", async () => {
  const file = fileFrom("antiguo.XLS", "archivo");
  const calls = [];
  const rows = await readSpreadsheetFile(file, {
    contexto: "alta_equipos",
    readXls: async (...args) => { calls.push(args); return { filas: [["00123", "MG 1"], ["", ""]] }; },
  });
  assert.deepEqual(calls, [[file, "alta_equipos"]]);
  assert.deepEqual(rows, [["00123", "MG 1"], ["", ""]]);
  const localRows = await readSpreadsheetFile(fileFrom("series.csv", "00123"), {
    readXls: () => { throw new Error("CSV no debe subirse"); },
  });
  assert.equal(localRows[0][0], "00123");
});

test("archivos corruptos y formatos no admitidos devuelven un error", async () => {
  await assert.rejects(readSpreadsheetFile(fileFrom("incorrecto.xlsx", "no es un ZIP")), /archivo XLSX no es válido/);
  await assert.rejects(readSpreadsheetFile(fileFrom("incorrecto.txt", "00123")), /XLSX, XLS o CSV/);
  await assert.rejects(readSpreadsheetFile(fileFrom("incorrecto.xls", "archivo"), {
    readXls: async () => ({}),
  }), /API devolvió/);
});

test("una celda con error de Excel no se presenta como un identificador válido", async () => {
  const buffer = await createXlsxBuffer([["N/S"], [{ error: "#N/A" }]]);
  await assert.rejects(readSpreadsheetFile(fileFrom("error.xlsx", buffer)), /celda con error de Excel/);
});
