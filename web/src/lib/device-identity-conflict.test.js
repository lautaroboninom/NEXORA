import test from "node:test";
import assert from "node:assert/strict";
import {
  conflictDevices,
  deviceConflictGuidance,
  deviceDescription,
  deviceMismatchLines,
  issueScopeLabel,
} from "./device-identity-conflict.js";

const cpap = {
  id: 24531,
  device_id: 24531,
  tipo_equipo: "CPAP",
  marca: "BMC",
  modelo: "CPAP G1",
  numero_serie: "CSX1881K184",
  numero_interno: "MG 7137",
};

test("el rótulo del problema no muestra campos internos", () => {
  assert.equal(issueScopeLabel({ item_index: 2, scope: "equipo", field: "equipo.device_id" }), "Equipo #3");
  assert.equal(issueScopeLabel({ item_index: 0, scope: "articulo", field: "equipo.modelo_id" }), "Equipo #1 · Artículo de Bejerman");
  assert.equal(issueScopeLabel({ scope: "cliente", field: "cliente.codigo" }), "Cliente");
  assert.equal(issueScopeLabel({ scope: "equipo" }), "Equipo");
  assert.equal(issueScopeLabel({}), "");
});

test("cada dato distinto se explica con lo que dice la ficha", () => {
  const lines = deviceMismatchLines({
    conflict_type: "DEVICE_DATA_MISMATCH",
    current_device: cpap,
    fields: {
      tipo_equipo: { current: "CPAP", received: "Calentador humidificador" },
      modelo_id: { current: 58, received: 1657 },
      numero_interno: { current: "MG 7137", received: "" },
    },
  });
  assert.deepEqual(lines, [
    "Tipo de equipo: la ficha dice «CPAP» y este ingreso dice «Calentador humidificador».",
    "Modelo: la ficha dice «CPAP G1» y en este ingreso se eligió otro modelo.",
    "Número interno: la ficha dice «MG 7137».",
  ]);
  for (const line of lines) assert.doesNotMatch(line, /_id|device|equipo\./);
});

test("sin el nombre de la marca en la ficha igual se entiende la diferencia", () => {
  assert.deepEqual(
    deviceMismatchLines({ fields: { marca_id: { current: 44, received: 6 } } }),
    ["Marca: no es la misma que figura en la ficha."],
  );
  assert.deepEqual(deviceMismatchLines({}), []);
});

test("cada tipo de conflicto dice cómo seguir", () => {
  assert.match(deviceConflictGuidance({ conflict_type: "DEVICE_DATA_MISMATCH" }), /mismos datos que tiene la ficha/);
  assert.match(deviceConflictGuidance({ conflict_type: "DEVICE_IDENTITY_AMBIGUOUS" }), /más de una ficha/);
  assert.match(deviceConflictGuidance({ conflict_type: "NS_MG_MISMATCH" }), /fichas distintas/);
  assert.match(deviceConflictGuidance({}), /volvé a validar/);
});

test("con datos distintos se ofrece abrir sólo la ficha en discusión", () => {
  const humidifier = { id: 29368, tipo_equipo: "Calentador humidificador" };
  const fix = { conflict_type: "DEVICE_DATA_MISMATCH", current_device: cpap, candidates: [cpap, humidifier] };
  assert.deepEqual(conflictDevices(fix, [cpap, humidifier]), [cpap]);
  const ambiguous = { conflict_type: "DEVICE_IDENTITY_AMBIGUOUS", candidates: [cpap, humidifier] };
  assert.deepEqual(conflictDevices(ambiguous), [cpap, humidifier]);
  assert.deepEqual(conflictDevices({ device_id: 24531 }), [{ id: 24531 }]);
  assert.deepEqual(conflictDevices({}), []);
});

test("la ficha se describe como la lee recepción", () => {
  assert.equal(deviceDescription(cpap), "CPAP · BMC · CPAP G1 · MG 7137");
  assert.equal(deviceDescription({ tipo_equipo: "CPAP", numero_serie: "CSX1881K184" }), "CPAP · CSX1881K184");
});
