import test from "node:test";
import assert from "node:assert/strict";
import { filtrarRepuestos } from "./repuestos-filtro.js";

const repuestos = [
  { id: 1, codigo: "1208001", nombre: "Filtro aspirador generico FA550 (Movi-vac)" },
  { id: 2, codigo: "1509011", nombre: "BATERÍA 3,6V 80mA pack Kangaroo" },
  { id: 3, codigo: "1514005", nombre: "Labio sello de compresor de 72 MM JAY-5 / JAY-10" },
  { id: 4, codigo: "1524001", nombre: "Carcasa posterior para concentrador JAY-5 (usada)" },
  { id: 5, codigo: "1509012", nombre: "Batería 13,6V 180mAh" },
];
const ids = (result) => result.rows.map((row) => row.id);

test("sin texto devuelve todos, en el mismo orden", () => {
  assert.deepEqual(filtrarRepuestos(repuestos, "  "), { rows: repuestos, parecidos: false });
});

test("cada palabra por separado, en el código o el nombre, sin acentos ni mayúsculas", () => {
  assert.deepEqual(ids(filtrarRepuestos(repuestos, "movi filtro")), [1]);
  assert.deepEqual(ids(filtrarRepuestos(repuestos, "bateria")), [2, 5]);
  assert.deepEqual(ids(filtrarRepuestos(repuestos, "1514")), [3]);
  assert.deepEqual(ids(filtrarRepuestos(repuestos, "jay-5")), [3, 4]);
});

test("el separador decimal da lo mismo", () => {
  assert.deepEqual(ids(filtrarRepuestos(repuestos, "3.6v kangaroo")), [2]);
});

test("sin coincidencia completa ofrece parecidos y compara los números como números", () => {
  const result = filtrarRepuestos(repuestos, "pila 3.6V 80mAh");
  assert.equal(result.parecidos, true);
  assert.deepEqual(ids(result), [2]);
  assert.deepEqual(filtrarRepuestos(repuestos, "xyz"), { rows: [], parecidos: false });
});
