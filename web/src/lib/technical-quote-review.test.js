import test from "node:test";
import assert from "node:assert/strict";
import { chargePreview, normalizedLabor, technicalItemStatus, technicalReviewView } from "./technical-quote-review.js";

const works = [
  { technical_item_id: 1, descripcion: "Calibración", cantidad: "1", precio_catalogo: "500.00", precio: "500.00", cobrar: false },
  { technical_item_id: 2, descripcion: "Limpieza", cantidad: "2", precio_catalogo: null, precio: null, cobrar: false },
];
const fee = { cobrar: true, precio_catalogo: "12800.00", precio_revisado: null, precio: "12800.00" };

test("por trabajos se suma solo lo tildado, empezando por el diagnóstico de una orden sin falla", () => {
  const prices = { 1: "500.00", 2: "" };
  assert.deepEqual(
    (({ count, missing, amount }) => ({ count, missing, amount }))(chargePreview(works, prices, {}, fee, true, "12800.00")),
    { count: 1, missing: 0, amount: 12800 },
  );
  // Tildar un trabajo suma su precio; un importe vacío vuelve al del catálogo.
  assert.equal(chargePreview(works, prices, { 1: true }, fee, true, "").amount, 13300);
  // Un trabajo tildado sin precio deja el total pendiente.
  assert.equal(chargePreview(works, prices, { 2: true }, fee, true, "12800").missing, 1);
  assert.equal(chargePreview(works, { ...prices, 2: "150" }, { 2: true }, fee, true, "12800").amount, 13100);
});

test("sin nada tildado no se cobra ningún trabajo y quedan solo los repuestos", () => {
  const preview = chargePreview(works, {}, {}, fee, false, "12800");
  assert.equal(preview.count, 0);
  assert.equal(preview.amount, 0);
});

test("en una reparación los trabajos sin indicación se cobran, como antes", () => {
  const legacy = [{ technical_item_id: 7, cantidad: "1", precio_catalogo: "300", precio: "300" }];
  assert.equal(chargePreview(legacy, { 7: "300" }, {}, null, false, "").amount, 300);
});

test("un cálculo anterior de una orden sin falla se muestra como cobro por trabajos", () => {
  const labor = normalizedLabor({ sin_falla: true, modo_cobro: "horas", bonificado: true, tarifa_diagnostico: "12800.00", trabajos: [{ technical_item_id: 1 }] });
  assert.equal(labor.modo_cobro, "trabajos");
  assert.deepEqual(labor.diagnostico, { cobrar: false, precio_catalogo: "12800.00", precio_revisado: null, precio: "12800.00" });
  assert.equal(labor.trabajos[0].cobrar, false);
  const current = { sin_falla: true, modo_cobro: "horas", diagnostico: fee, trabajos: [] };
  assert.equal(normalizedLabor(current), current);
  assert.equal(normalizedLabor(null), null);
});

test("el avance actual cambia sin alterar el estado guardado en el presupuesto", () => {
  const initial = { id: 1, tipo: "trabajo", cantidad_prevista: "1", cantidad_realizada: "0" };
  const info = { technical_snapshot: { items: [initial] }, requiere_actualizacion: false, scope_revision: 3, submitted_revision: 3 };
  const current = { items: [{ ...initial, cantidad_realizada: "1" }] };
  const view = technicalReviewView(info, current);
  assert.equal(view.pending, false);
  assert.equal(technicalItemStatus(view.currentItems[0]), "Realizado");
  assert.equal(technicalItemStatus(view.snapshotItems[0]), "Pendiente");
  assert.equal(info.technical_snapshot.items[0].cantidad_realizada, "0");
});

test("una carga posterior se presenta como pendiente y conserva la versión guardada", () => {
  const info = { technical_snapshot: { items: [{ id: 1 }] }, requiere_actualizacion: true, scope_revision: 4, submitted_revision: 3 };
  const view = technicalReviewView(info, { items: [{ id: 2 }] });
  assert.equal(view.pending, true);
  assert.equal(view.currentItems[0].id, 2);
  assert.equal(view.snapshotItems[0].id, 1);
});

test("una versión sin snapshot conserva la carga actual separada", () => {
  const view = technicalReviewView({ technical_snapshot: {}, scope_revision: 0, submitted_revision: null }, { items: [] });
  assert.equal(view.pending, true);
  assert.equal(view.snapshotItems, null);
  assert.deepEqual(view.currentItems, []);
});
