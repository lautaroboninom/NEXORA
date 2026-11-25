import test from "node:test";
import assert from "node:assert/strict";
import { cumpleDepositoRepuesto, cumpleDisponibilidadRepuesto, cumpleTipoRepuesto, etiquetaDeposito, etiquetaTipoArticulo, fechaLote } from "./repuestos-inventario.js";

test("filtra por disponibilidad del depósito elegido y conserva fracciones", () => {
  const repuesto = { bejerman_vinculado: true, controla_stock: true, disponible: -2.5, stock_depositos: [{ deposito: "VAL", disponible: 0.5 }, { deposito: "SAR", disponible: -3 }] };
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "disponible", "VAL"), true);
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "agotado", "SAR"), true);
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "disponible"), false);
});

test("stock sin consultar no se muestra como agotado ni bajo mínimo", () => {
  const repuesto = { bejerman_vinculado: true, disponible: null, stock_min: 5 };
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "agotado"), false);
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "bajo"), false);
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "agotado", "VAL"), false);
  assert.equal(cumpleDisponibilidadRepuesto({ ...repuesto, disponible: 0 }, "agotado"), true);
});

test("una ficha pendiente o sin control de stock no aparece como disponible", () => {
  assert.equal(cumpleDisponibilidadRepuesto({ bejerman_vinculado: false, disponible: 10 }, "disponible"), false);
  assert.equal(cumpleDisponibilidadRepuesto({ bejerman_vinculado: false }, "pendiente"), true);
  assert.equal(cumpleDisponibilidadRepuesto({ bejerman_vinculado: true, controla_stock: false, disponible: 0 }, "agotado"), false);
  assert.equal(cumpleDisponibilidadRepuesto({ bejerman_vinculado: true, controla_stock: false, estado_sync: "sin_control_stock" }, "sync"), false);
});

test("bajo mínimo compara el disponible después de las reservas", () => {
  const repuesto = { bejerman_vinculado: true, stock_bejerman: 20, reservado_nexora: 18, disponible: 2, stock_min: 2 };
  assert.equal(cumpleDisponibilidadRepuesto(repuesto, "bajo"), true);
});

test("un usado no está pendiente de vínculo y su disponibilidad sale del taller", () => {
  const usado = { tipo_articulo: "usado", bejerman_vinculado: false, disponible: 3, stock_min: 1,
    stock_depositos: [{ deposito: "TALLER", disponible: 3 }] };
  assert.equal(cumpleDisponibilidadRepuesto(usado, "pendiente"), false);
  assert.equal(cumpleDisponibilidadRepuesto(usado, "sync"), false);
  assert.equal(cumpleDisponibilidadRepuesto(usado, "disponible"), true);
  assert.equal(cumpleDisponibilidadRepuesto(usado, "disponible", "TALLER"), true);
  assert.equal(cumpleDisponibilidadRepuesto(usado, "disponible", "VAL"), false);
});

test("Taller filtra sólo usados y VAL o SAR sólo nuevos", () => {
  const usado = { tipo_articulo: "usado" };
  const nuevo = { tipo_articulo: "nuevo" };
  assert.equal(cumpleDepositoRepuesto(usado, "TALLER"), true);
  assert.equal(cumpleDepositoRepuesto(nuevo, "TALLER"), false);
  assert.equal(cumpleDepositoRepuesto(nuevo, "SAR"), true);
  assert.equal(cumpleDepositoRepuesto(usado, ""), true);
  assert.equal(cumpleTipoRepuesto(usado, "nuevo"), false);
  assert.equal(cumpleTipoRepuesto({}, "nuevo"), true);
  assert.equal(etiquetaDeposito("TALLER"), "Taller");
});

test("el tipo de artículo se muestra entre paréntesis y sólo si viene", () => {
  assert.equal(etiquetaTipoArticulo({ tipo_articulo: "usado" }), "(usado)");
  assert.equal(etiquetaTipoArticulo({ tipo_articulo: "Nuevo " }), "(nuevo)");
  assert.equal(etiquetaTipoArticulo({ tipo_articulo: null }), "");
  assert.equal(etiquetaTipoArticulo({ tipo_articulo: "otro" }), "");
  assert.equal(etiquetaTipoArticulo(undefined), "");
});

test("la fecha del lote se muestra día, mes y año", () => {
  assert.equal(fechaLote("2023-12-05"), "05/12/2023");
  assert.equal(fechaLote(null), "");
});
