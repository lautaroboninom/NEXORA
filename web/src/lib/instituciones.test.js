import test from "node:test";
import assert from "node:assert/strict";
import {
  matchesInstitution, institutionRows, institutionPeriod, institutionPlanPayload, changedRevisionItems, saveRevisionDraft,
  addInstitutionPeriod, institutionDueText, nextRevisionPreview, revisionProgress, revisionHeaderPayload,
  matchesRevisionItem,
} from "./instituciones.js";

const customer = { customer_id: 1, razon_social: "Clínica ALCLA", alias_interno: "Rehabilitación", cod_empresa: "ALC01", cuit: "30-12345678-9" };
const item = { id: 1, equipo_snapshot: "Respirador", estado_item: "pendiente", arrastrar_proxima: true };

test("busca por razón social, alias sin tildes, código y CUIT con o sin guiones", () => {
  for (const query of ["alcla", "clinica", "REHABILITACION", "alc01", "30-12345678-9", "30123456789", "clinica alcla"]) assert.equal(matchesInstitution(customer, query), true, query);
  assert.equal(matchesInstitution(customer, "alcla inexistente"), false);
});

test("distingue clientes con el mismo nombre por su ID y código", () => {
  const others = [customer, { ...customer, customer_id: 2, cod_empresa: "ALC02" }];
  assert.deepEqual(others.filter((row) => matchesInstitution(row, "ALC02")).map((row) => row.customer_id), [2]);
});

test("solo lista planes activos y ordena vencidos, próximos y al día por fecha", () => {
  const rows = institutionRows([
    { ...customer, customer_id: 5 },
    { ...customer, customer_id: 1, plan: { id: 1, proxima_revision_fecha: "2026-12-01" }, preventivo_estado: "al_dia" },
    { ...customer, customer_id: 2, plan: { id: 2, proxima_revision_fecha: "2026-10-20" }, preventivo_estado: "proximo" },
    { ...customer, customer_id: 3, plan: { id: 3, proxima_revision_fecha: "2026-10-10" }, preventivo_estado: "vencido" },
    { ...customer, customer_id: 4, plan: { id: 4, proxima_revision_fecha: "2026-10-01" }, preventivo_estado: "vencido", borrador_revision_id: 8 },
  ]);
  assert.deepEqual(rows.map((row) => row.customer_id), [4, 3, 2, 1]);
  assert.deepEqual(institutionRows(rows, { state: "vencido", draftsOnly: true, query: "alcla" }).map((row) => row.customer_id), [4]);
});

test("los planes sin fecha quedan después de los fechados dentro de su estado", () => {
  const rows = institutionRows([
    { ...customer, customer_id: 2, plan: { id: 2 }, preventivo_estado: "al_dia" },
    { ...customer, plan: { id: 1, proxima_revision_fecha: "2026-12-01" }, preventivo_estado: "al_dia" },
  ]);
  assert.deepEqual(rows.map((row) => row.customer_id), [1, 2]);
});

test("formatea periodicidad en español y admite cero días de aviso", () => {
  assert.equal(institutionPeriod({ periodicidad_valor: 1, periodicidad_unidad: "meses" }), "Cada 1 mes");
  assert.equal(institutionPeriod({ periodicidad_valor: 2, periodicidad_unidad: "anios" }), "Cada 2 años");
  const payload = institutionPlanPayload({ periodicidad_valor: "6", periodicidad_unidad: "meses", aviso_anticipacion_dias: "0", activa: true });
  assert.equal(payload.aviso_anticipacion_dias, 0);
  assert.equal(payload.ultima_revision_fecha, null);
  const calculated = institutionPlanPayload({ periodicidad_valor: "6", periodicidad_unidad: "meses", aviso_anticipacion_dias: "30", activa: true, ultima_revision_fecha: "2026-10-16", proxima_revision_fecha: "" });
  assert.equal(Object.hasOwn(calculated, "proxima_revision_fecha"), false);
});

test("rechaza periodicidades vacías, fraccionarias o inválidas y avisos negativos", () => {
  const form = { periodicidad_valor: "6", periodicidad_unidad: "meses", aviso_anticipacion_dias: "30" };
  for (const value of ["", "0", "-1", "1.5", "abc"]) assert.throws(() => institutionPlanPayload({ ...form, periodicidad_valor: value }));
  assert.throws(() => institutionPlanPayload({ ...form, aviso_anticipacion_dias: -1 }));
  assert.throws(() => institutionPlanPayload({ ...form, aviso_anticipacion_dias: "" }));
});

test("solo considera cambios editables y conserva el arrastre explícito", () => {
  assert.equal(changedRevisionItems([{ ...item, updated_at: "nuevo" }], [item]).length, 0);
  assert.equal(changedRevisionItems([{ ...item, arrastrar_proxima: false }], [item]).length, 1);
});

test("un fallo parcial conserva las confirmaciones y permite reintentar solo lo pendiente", async () => {
  const originals = [item, { ...item, id: 2 }];
  const items = originals.map((row) => ({ ...row, estado_item: "ok" }));
  const confirmed = [];
  const attempts = [];
  await assert.rejects(saveRevisionDraft({ items, originalItems: originals,
    saveItem: async (id) => { attempts.push(id); if (id === 2) throw new Error("Sin conexión"); return { item: items[0] }; },
    onSaved: (row) => confirmed.push(row),
  }), /Sin conexión/);
  assert.deepEqual(attempts, [1, 2]);
  assert.deepEqual(confirmed.map((row) => row.id), [1]);
  const retry = [];
  await saveRevisionDraft({ items, originalItems: [confirmed[0], originals[1]], saveItem: async (id) => { retry.push(id); return { item: items[1] }; }, onSaved: () => {} });
  assert.deepEqual(retry, [2]);
});

test("calcula la próxima revisión igual que la API, sin pasarse de fin de mes", () => {
  assert.equal(addInstitutionPeriod("2026-05-01", 6, "meses"), "2026-11-01");
  assert.equal(addInstitutionPeriod("2026-08-31", 6, "meses"), "2027-02-28");
  assert.equal(addInstitutionPeriod("2027-11-30", 3, "meses"), "2028-02-29");
  assert.equal(addInstitutionPeriod("2028-02-29", 1, "anios"), "2029-02-28");
  assert.equal(addInstitutionPeriod("2026-12-20", 15, "dias"), "2027-01-04");
  for (const [value, count, unit] of [["", 6, "meses"], ["2026-05-01", 0, "meses"], ["2026-05-01", 1.5, "meses"], ["2026-05-01", 6, "semanas"]]) {
    assert.equal(addInstitutionPeriod(value, count, unit), "", `${value} ${count} ${unit}`);
  }
});

test("explica el vencimiento en días, en singular y en plural", () => {
  assert.equal(institutionDueText(-12), "Venció hace 12 días");
  assert.equal(institutionDueText(-1), "Venció ayer");
  assert.equal(institutionDueText(0), "Vence hoy");
  assert.equal(institutionDueText(1), "Vence mañana");
  assert.equal(institutionDueText(43), "Vence en 43 días");
  assert.equal(institutionDueText(null), "");
});

test("una visita más vieja que la última registrada no mueve la próxima revisión", () => {
  const plan = { periodicidad_valor: 6, periodicidad_unidad: "meses", ultima_revision_fecha: "2026-10-15", proxima_revision_fecha: "2027-04-15" };
  assert.deepEqual(nextRevisionPreview(plan, "2026-11-02"), { date: "2027-05-02", moves: true });
  assert.deepEqual(nextRevisionPreview(plan, "2026-10-15"), { date: "2027-04-15", moves: true });
  assert.deepEqual(nextRevisionPreview(plan, "2026-09-01"), { date: "2027-04-15", moves: false });
  assert.deepEqual(nextRevisionPreview({ ...plan, ultima_revision_fecha: null }, "2026-09-01"), { date: "2027-03-01", moves: true });
});

test("cuenta el avance de la revisión por resultado", () => {
  const progress = revisionProgress([{ estado_item: "ok" }, { estado_item: "pendiente" }, { estado_item: "retirado" }, { estado_item: "no_controlado" }, { estado_item: "ok" }]);
  assert.deepEqual(progress, { total: 5, done: 4, counts: { pendiente: 1, ok: 2, no_controlado: 1, retirado: 1 } });
});

test("la corrección de la cabecera sólo manda lo que cambió", () => {
  const original = { fecha_realizada: "2026-10-15", resumen: "Todo bien" };
  assert.deepEqual(revisionHeaderPayload({ fecha_realizada: "2026-10-15", resumen: " Todo bien " }, original), {});
  assert.deepEqual(revisionHeaderPayload({ fecha_realizada: "2026-10-16", resumen: "Todo bien" }, original), { fecha_realizada: "2026-10-16" });
  assert.deepEqual(revisionHeaderPayload({ fecha_realizada: "2026-10-15", resumen: "" }, original), { resumen: "" });
});

test("encuentra el equipo de la revisión por nombre, N/S, interno o ubicación", () => {
  const monitor = { equipo_snapshot: "Monitor multiparamétrico | Meditech | G3G", serie_snapshot: "G3GL70095", interno_snapshot: "MG 3012", ubicacion_detalle: "Guardia" };
  for (const query of ["", "3012", "mg 3012", "g3gl70095", "multiparametrico meditech", "GUARDIA"]) assert.equal(matchesRevisionItem(monitor, query), true, query);
  assert.equal(matchesRevisionItem(monitor, "3013"), false);
  assert.equal(matchesRevisionItem({ equipo_snapshot: "Lámpara" }, "lampara"), true);
});

test("guarda de a varios a la vez y, si uno falla, no arranca los que faltan", async () => {
  const originals = Array.from({ length: 10 }, (_, index) => ({ ...item, id: index + 1 }));
  const items = originals.map((row) => ({ ...row, estado_item: "ok" }));
  let running = 0;
  let peak = 0;
  const saved = [];
  await saveRevisionDraft({ items, originalItems: originals, onSaved: (row) => saved.push(row.id),
    saveItem: async (id) => { running++; peak = Math.max(peak, running); await new Promise((resolve) => setTimeout(resolve, 5)); running--; return { item: { id } }; },
  });
  assert.equal(peak, 4);
  assert.deepEqual(saved.sort((a, b) => a - b), originals.map((row) => row.id));
  const attempts = [];
  await assert.rejects(saveRevisionDraft({ items, originalItems: originals, onSaved: () => {},
    saveItem: async (id) => { attempts.push(id); if (id === 1) throw new Error("Sin conexión"); await new Promise((resolve) => setTimeout(resolve, 5)); },
  }), /Sin conexión/);
  assert.deepEqual(attempts, [1, 2, 3, 4]);
});

test("valida todos los motivos antes de empezar a guardar", async () => {
  let calls = 0;
  await assert.rejects(saveRevisionDraft({ items: [{ ...item, estado_item: "ok" }, { ...item, id: 2, estado_item: "no_controlado", motivo_no_control: "  " }],
    originalItems: [item, { ...item, id: 2 }], saveItem: async () => { calls++; }, onSaved: () => {},
  }), /motivo de no control/);
  assert.equal(calls, 0);
});
