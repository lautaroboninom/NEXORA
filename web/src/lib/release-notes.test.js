import test from "node:test";
import assert from "node:assert/strict";
import {
  markReleaseSeen,
  pendingReleases,
  readSeenRelease,
  releaseNotesStorageKey,
} from "./release-notes.js";

function memoryStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
}

const releases = [
  { id: "2026-11-03.2", title: "Última actualización" },
  { id: "2026-11-03.1", title: "Actualización intermedia" },
  { id: "2026-11-02.1", title: "Primera actualización" },
];

test("la primera visita muestra solamente las novedades de la última actualización", () => {
  assert.deepEqual(pendingReleases(releases, null), [releases[0]]);
  assert.deepEqual(pendingReleases(releases, ""), [releases[0]]);
});

test("quien se salteó varias actualizaciones recibe todas las novedades pendientes", () => {
  assert.deepEqual(pendingReleases(releases, "2026-11-02.1"), releases.slice(0, 2));
  assert.deepEqual(pendingReleases(releases, "2026-11-03.1"), [releases[0]]);
  assert.equal(releases.length, 3);
});

test("confirmar la actualización actual evita que vuelva a mostrarse automáticamente", () => {
  const store = memoryStorage();
  assert.equal(markReleaseSeen(17, releases[0].id, store), true);
  assert.deepEqual(pendingReleases(releases, readSeenRelease(17, store)), []);
});

test("las confirmaciones de dos usuarios del mismo navegador son independientes", () => {
  const store = memoryStorage();
  markReleaseSeen(17, releases[0].id, store);
  markReleaseSeen(18, releases[2].id, store);
  assert.equal(readSeenRelease(17, store), releases[0].id);
  assert.equal(readSeenRelease(18, store), releases[2].id);
  assert.equal(readSeenRelease(19, store), null);
  assert.equal(releaseNotesStorageKey(17), "nexora:novedades-vistas:17");
  assert.equal(readSeenRelease("17", store), releases[0].id);
});

test("una versión desconocida o posterior al catálogo muestra solamente la última disponible", () => {
  assert.deepEqual(pendingReleases(releases, "versión-retirada"), [releases[0]]);
  assert.deepEqual(pendingReleases(releases, "2026-11-04.1"), [releases[0]]);
});

test("un catálogo vacío o ausente no tiene novedades pendientes", () => {
  assert.deepEqual(pendingReleases([], null), []);
  assert.deepEqual(pendingReleases(null, null), []);
  assert.deepEqual(pendingReleases(undefined, "2026-11-03.1"), []);
});

test("no se lee ni se escribe sin usuario o sin un identificador de actualización válido", () => {
  const store = {
    getItem() { assert.fail("No debe leer sin usuario"); },
    setItem() { assert.fail("No debe escribir datos inválidos"); },
  };
  for (const userId of [null, undefined, "", "  ", false, NaN]) {
    assert.equal(releaseNotesStorageKey(userId), null);
    assert.equal(readSeenRelease(userId, store), null);
    assert.equal(markReleaseSeen(userId, releases[0].id, store), false);
  }
  for (const releaseId of [null, undefined, "", "  ", {}]) {
    assert.equal(markReleaseSeen(17, releaseId, store), false);
  }
});

test("el identificador numérico cero es un usuario válido", () => {
  const store = memoryStorage();
  assert.equal(markReleaseSeen(0, releases[0].id, store), true);
  assert.equal(releaseNotesStorageKey(0), "nexora:novedades-vistas:0");
  assert.equal(readSeenRelease(0, store), releases[0].id);
});

test("el almacenamiento ausente, bloqueado o sin espacio no interrumpe la aplicación", () => {
  const blockedStore = {
    getItem() { throw new Error("Almacenamiento bloqueado"); },
    setItem() { throw new Error("Sin espacio disponible"); },
  };
  for (const store of [null, blockedStore]) {
    assert.equal(readSeenRelease(17, store), null);
    assert.equal(markReleaseSeen(17, releases[0].id, store), false);
  }
});

test("una confirmación vacía almacenada se trata como una primera visita", () => {
  const store = memoryStorage();
  store.setItem(releaseNotesStorageKey(17), "   ");
  assert.equal(readSeenRelease(17, store), null);
});

test("pestañas con distintas versiones conservan ambas confirmaciones sin reabrir novedades", () => {
  const store = memoryStorage();
  const oldCatalog = releases.slice(1);
  markReleaseSeen(17, oldCatalog[0].id, store);
  markReleaseSeen(17, releases[0].id, store);

  // La pestaña vieja recibe el cambio de almacenamiento de la pestaña nueva.
  assert.equal(readSeenRelease(17, store, oldCatalog), oldCatalog[0].id);
  assert.deepEqual(pendingReleases(oldCatalog, readSeenRelease(17, store, oldCatalog)), []);

  // Incluso si la pestaña vieja confirma otra vez, conserva lo visto en la nueva.
  markReleaseSeen(17, oldCatalog[0].id, store);
  assert.equal(readSeenRelease(17, store, releases), releases[0].id);
  assert.deepEqual(pendingReleases(releases, readSeenRelease(17, store, releases)), []);
  assert.deepEqual(JSON.parse(store.getItem(releaseNotesStorageKey(17))), [oldCatalog[0].id, releases[0].id]);
  assert.equal(readSeenRelease(17, store), releases[0].id);
});

test("confirmar primero una versión nueva y luego una vieja no pierde la confirmación nueva", () => {
  const store = memoryStorage();
  markReleaseSeen(17, releases[0].id, store);
  markReleaseSeen(17, releases[1].id, store);
  assert.equal(readSeenRelease(17, store), releases[1].id);
  assert.equal(readSeenRelease(17, store, releases), releases[0].id);
  assert.equal(readSeenRelease(17, store, releases.slice(1)), releases[1].id);
  assert.equal(readSeenRelease(17, store, [{ id: "desconocida" }]), null);
  assert.equal(readSeenRelease(17, store, []), null);
});

test("la confirmación anterior guardada como ID plano se migra al historial al confirmar otra versión", () => {
  const store = memoryStorage();
  const key = releaseNotesStorageKey(17);
  store.setItem(key, releases[1].id);
  assert.equal(readSeenRelease(17, store), releases[1].id);
  assert.equal(readSeenRelease(17, store, releases), releases[1].id);
  assert.equal(markReleaseSeen(17, releases[0].id, store), true);
  assert.deepEqual(JSON.parse(store.getItem(key)), [releases[1].id, releases[0].id]);
});

test("un historial con JSON inválido puede reemplazarse con una confirmación válida", () => {
  const store = memoryStorage();
  const key = releaseNotesStorageKey(17);
  for (const raw of ['["2026-11-03.2"', '{"id":"2026-11-03.2"}', '"sin cerrar']) {
    store.setItem(key, raw);
    assert.equal(readSeenRelease(17, store), null);
    assert.equal(readSeenRelease(17, store, releases), null);
    assert.equal(markReleaseSeen(17, releases[0].id, store), true);
    assert.deepEqual(JSON.parse(store.getItem(key)), [releases[0].id]);
  }
});
