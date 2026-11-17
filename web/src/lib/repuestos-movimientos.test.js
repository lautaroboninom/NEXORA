import test from "node:test";
import assert from "node:assert/strict";
import { cantidadConSigno, estadoMovimiento, etiquetaTipoMovimiento } from "./repuestos-movimientos.js";

test("la cantidad muestra el sentido del movimiento", () => {
  assert.equal(cantidadConSigno(20), "+20");
  assert.equal(cantidadConSigno("-2.5"), "−2,5");
  assert.equal(cantidadConSigno(0), "0");
  assert.equal(cantidadConSigno(null), "—");
});

test("tipos y estados conocidos tienen etiqueta en castellano", () => {
  assert.equal(etiquetaTipoMovimiento("ajuste_conteo"), "Ajuste por conteo");
  assert.equal(estadoMovimiento("pendiente").label, "Pendiente de Bejerman");
  assert.equal(estadoMovimiento("local").tone, "blue");
  assert.equal(estadoMovimiento("desconocido").label, "desconocido");
});
