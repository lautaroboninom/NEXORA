import test from "node:test";
import assert from "node:assert/strict";
import { technicalItemStatus, technicalReviewView } from "./technical-quote-review.js";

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
