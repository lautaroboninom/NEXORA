import test from "node:test";
import assert from "node:assert/strict";
import { etiquetaSubrubro, filtrarSubrubros } from "./subrubros-busqueda.js";

const subrubros = [
  { codigo: "1208", nombre: "Filtros de aspirador" },
  { codigo: "1504", nombre: "Compresores" },
  { codigo: "1509", nombre: "PILAS Y BATERÍAS 3V" },
  { codigo: "1514", nombre: "Camisas y labios de compresor" },
  { codigo: "1519", nombre: "Válvulas" },
];
const codigos = (lista) => lista.map((row) => row.codigo);

test("sin texto devuelve todos, en el mismo orden", () => {
  assert.deepEqual(filtrarSubrubros(subrubros, ""), subrubros);
  assert.deepEqual(filtrarSubrubros(subrubros, "   "), subrubros);
  assert.deepEqual(filtrarSubrubros(null, "x"), []);
});

test("busca por nombre sin importar mayúsculas ni acentos", () => {
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "baterias")), ["1509"]);
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "VALVULAS")), ["1519"]);
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "compresor")), ["1504", "1514"]);
});

test("busca por código, completo o parcial", () => {
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "1509")), ["1509"]);
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "15")), ["1504", "1509", "1514", "1519"]);
});

test("cada palabra por separado, en cualquier orden y mezclando código y nombre", () => {
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "pila 3v")), ["1509"]);
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "compresor camisas")), ["1514"]);
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "1514 labios")), ["1514"]);
  assert.deepEqual(codigos(filtrarSubrubros(subrubros, "1509 - pilas")), ["1509"]);
});

test("sin coincidencias devuelve una lista vacía", () => {
  assert.deepEqual(filtrarSubrubros(subrubros, "turbina"), []);
});

test("la etiqueta lleva código y nombre, o sólo el código si no hay nombre", () => {
  assert.equal(etiquetaSubrubro({ codigo: "1519", nombre: "Válvulas" }), "1519 - Válvulas");
  assert.equal(etiquetaSubrubro({ codigo: "1519" }), "1519");
});
