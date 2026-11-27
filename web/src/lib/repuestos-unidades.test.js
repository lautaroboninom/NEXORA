import test from "node:test";
import assert from "node:assert/strict";
import {
  aCarga, aStock, esPorLargo, normalizarUnidad, pasoDeCarga, solicitudCompatible, textoCantidad, textoStock,
} from "./repuestos-unidades.js";

test("un repuesto en metros se carga en centímetros y se guarda en metros", () => {
  assert.equal(aCarga("0.07", "metro"), "7");
  assert.equal(aStock("7", "metro"), "0.07");
  // Sin restos binarios: 0,57 × 100 no es 56,999…
  assert.equal(aCarga("0.57", "metro"), "57");
  assert.equal(aCarga(aStock("29", "metro"), "metro"), "29");
  assert.equal(aCarga("", "metro"), "");
  assert.equal(aStock("", "metro"), "");
});

test("las unidades y los kilos no se convierten", () => {
  assert.equal(aCarga("2", "unidad"), "2");
  assert.equal(aStock("0.5", "kilo"), "0.5");
  assert.equal(aCarga("3", null), "3");
});

test("los textos dicen la unidad de carga o la del stock", () => {
  assert.equal(textoCantidad("0.07", "metro"), "7 cm");
  assert.equal(textoCantidad("1", "metro"), "100 cm");
  assert.equal(textoCantidad("0.5", "kilo"), "0,5 kg");
  assert.equal(textoCantidad("2", "unidad"), "2");
  assert.equal(textoStock("30", "metro"), "30 m");
  assert.equal(textoStock("4", "unidad"), "4");
});

test("una unidad desconocida cuenta como unidades", () => {
  assert.equal(normalizarUnidad("Metros"), "unidad");
  assert.equal(normalizarUnidad("METRO"), "metro");
  assert.equal(esPorLargo(undefined), false);
  assert.deepEqual(pasoDeCarga("metro"), { step: "1", min: "1" });
});

test("la solicitud en cm sólo sirve para un repuesto en metros", () => {
  assert.equal(solicitudCompatible("cm", "metro"), true);
  assert.equal(solicitudCompatible("unidad", "metro"), false);
  assert.equal(solicitudCompatible("cm", "unidad"), false);
  assert.equal(solicitudCompatible("unidad", "kilo"), true);
});
