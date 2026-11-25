import test from "node:test";
import assert from "node:assert/strict";
import { equiposSinCubrir, hayEquiposYaAgregados, motivoEquipoCubierto } from "./repuestos-equipos.js";

const opciones = [
  "BMC",
  "BMC | AUTO BPAP G2",
  "BMC | AUTO BPAP G2 | T-25A",
  "BMC | AUTO BPAP G2 | Y-25T",
  "BMC | AUTO BPAP G2S",
  "BMC | AUTO BPAP G2S | T-25A",
  "BMC | AUTO CPAP G2",
  "LONGFIAN | JAY-5",
  "LONGFIAN | JAY-5 | ZGK350",
  "LONGFIAN | JAY-5Q",
];

test("sin equipos agregados se ofrece todo, en el mismo orden", () => {
  assert.deepEqual(equiposSinCubrir(opciones, []), opciones);
  assert.deepEqual(equiposSinCubrir(opciones, ["  ", ""]), opciones);
});

test("un equipo agregado deja de ofrecerse", () => {
  assert.deepEqual(
    equiposSinCubrir(opciones, ["BMC | AUTO CPAP G2"]),
    opciones.filter((opcion) => opcion !== "BMC | AUTO CPAP G2"),
  );
});

test("un modelo agregado oculta todas sus variantes", () => {
  const libres = equiposSinCubrir(opciones, ["BMC | AUTO BPAP G2"]);
  assert.ok(!libres.includes("BMC | AUTO BPAP G2"));
  assert.ok(!libres.includes("BMC | AUTO BPAP G2 | T-25A"));
  assert.ok(!libres.includes("BMC | AUTO BPAP G2 | Y-25T"));
});

test("el nombre se compara completo: G2 no cubre G2S ni JAY-5 cubre JAY-5Q", () => {
  const libres = equiposSinCubrir(opciones, ["BMC | AUTO BPAP G2", "LONGFIAN | JAY-5"]);
  assert.ok(libres.includes("BMC | AUTO BPAP G2S"));
  assert.ok(libres.includes("BMC | AUTO BPAP G2S | T-25A"));
  assert.ok(libres.includes("LONGFIAN | JAY-5Q"));
  assert.ok(!libres.includes("LONGFIAN | JAY-5 | ZGK350"));
});

test("una variante agregada no oculta su modelo ni las otras variantes", () => {
  const libres = equiposSinCubrir(opciones, ["BMC | AUTO BPAP G2 | T-25A"]);
  assert.ok(libres.includes("BMC"));
  assert.ok(libres.includes("BMC | AUTO BPAP G2"));
  assert.ok(libres.includes("BMC | AUTO BPAP G2 | Y-25T"));
  assert.ok(!libres.includes("BMC | AUTO BPAP G2 | T-25A"));
});

test("una marca agregada oculta todos sus modelos y variantes", () => {
  assert.deepEqual(equiposSinCubrir(opciones, ["BMC"]), ["LONGFIAN | JAY-5", "LONGFIAN | JAY-5 | ZGK350", "LONGFIAN | JAY-5Q"]);
});

test("no importan mayúsculas, acentos ni espacios de más", () => {
  const libres = equiposSinCubrir(["Bmc | Auto  Bpap G2 | T-25A", "Bmc | Línea"], ["BMC|  auto bpap g2 ", "bmc | linea"]);
  assert.deepEqual(libres, []);
});

test("el motivo distingue lo ya agregado de lo incluido en otra línea", () => {
  assert.equal(motivoEquipoCubierto("BMC | AUTO BPAP G2", ["BMC | AUTO BPAP G2"]), "Ese equipo ya está agregado.");
  assert.equal(
    motivoEquipoCubierto("BMC | AUTO BPAP G2 | T-25A", ["BMC | AUTO BPAP G2"]),
    "Ese equipo ya está incluido en «BMC | AUTO BPAP G2».",
  );
  assert.equal(motivoEquipoCubierto("BMC | AUTO BPAP G2S", ["BMC | AUTO BPAP G2"]), "");
  assert.equal(motivoEquipoCubierto("BMC", []), "");
});

test("avisa cuando lo escrito sólo coincide con equipos ya agregados", () => {
  const lineas = ["BMC | AUTO BPAP G2"];
  assert.equal(hayEquiposYaAgregados(opciones, lineas, "T-25A"), true);
  assert.equal(hayEquiposYaAgregados(opciones, lineas, "jay"), false);
  assert.equal(hayEquiposYaAgregados(opciones, [], "T-25A"), false);
});
