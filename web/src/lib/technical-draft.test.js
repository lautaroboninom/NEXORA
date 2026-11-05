import test from "node:test";
import assert from "node:assert/strict";
import { clearDraft, draftAction, loadDraft, mergeDraft, saveDraft } from "./technical-draft.js";

function memoryStorage() {
  const values = new Map();
  return { getItem: (key) => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: (key) => values.delete(key) };
}

test("conserva la copia sin guardar hasta que se borra después del guardado", () => {
  const storage = memoryStorage();
  saveDraft(storage, 12, 4, { diagnostico: "No enciende", horas_mano_obra: "1," });
  assert.deepEqual(loadDraft(storage, 12).form, { diagnostico: "No enciende", horas_mano_obra: "1," });
  assert.equal(loadDraft(storage, 13), null);
  clearDraft(storage, 12);
  assert.equal(loadDraft(storage, 12), null);
});

test("sin almacenamiento local no falla", () => {
  const broken = { getItem() { throw new Error("bloqueado"); }, setItem() { throw new Error("bloqueado"); }, removeItem() { throw new Error("bloqueado"); } };
  saveDraft(broken, 1, 1, { diagnostico: "x" });
  assert.equal(loadDraft(broken, 1), null);
  clearDraft(broken, 1);
  assert.equal(loadDraft(null, 1), null);
});

test("retoma la copia en la misma revisión y pregunta si otra persona guardó", () => {
  assert.equal(draftAction(null, 3), "none");
  assert.equal(draftAction({ revision: 3, form: {} }, 3), "restore");
  assert.equal(draftAction({ revision: 3, form: {} }, 4), "conflict");
});

test("recuperar sobre otra revisión conserva lo escrito y agrega como nuevos los artículos que ya no están", () => {
  const server = { revision: 5, diagnostico: "Viejo", items: [{ id: 1, tipo: "trabajo" }] };
  const draft = { revision: 4, diagnostico: "Nuevo", horas_mano_obra: "2", sin_falla: false, observaciones: "",
    items: [{ id: 1, tipo: "trabajo" }, { id: 9, tipo: "repuesto" }] };
  const merged = mergeDraft(server, draft);
  assert.equal(merged.revision, 5);
  assert.equal(merged.diagnostico, "Nuevo");
  assert.deepEqual(merged.items.map((item) => item.id), [1, undefined]);
});
