import test from "node:test";
import assert from "node:assert/strict";
import { hoursTextFromMinutes, laborAmount, minutesFromHoursText } from "./labor-hours.js";

test("calcula la mano de obra con los mismos tramos que el servidor", () => {
  for (const [minutes, expected] of [[30, 100], [60, 100], [80, 120], [360, 400], [361, 400.5], [390, 415], [420, 430], [480, 460]]) {
    assert.equal(laborAmount(minutes, "100.00", "60.00", "30.00"), expected, String(minutes));
  }
  assert.equal(laborAmount(420, "100", "60", null), 460);
  // Tarifa de aspiradores: 3 horas.
  assert.equal(laborAmount(180, "24909.21", "10073.57", "6959.92"), 45056.35);
  // Redondeo al centavo, como el servidor: 61 minutos de un tramo de $ 10 son $ 0,1666….
  assert.equal(laborAmount(61, "0", "10", "10"), 0.17);
});

test("sin horas o sin tarifa no hay importe", () => {
  for (const args of [[0, 100, 60, 30], [null, 100, 60, 30], [60, null, 60, 30], [60, "", 60, 30], [60, 100, "abc", 30]]) {
    assert.equal(laborAmount(...args), null, JSON.stringify(args));
  }
});

test("admite horas con coma o punto y convierte a minutos enteros", () => {
  for (const [text, minutes] of [["0", 0], ["0,5", 30], ["1,25", 75], ["1,5", 90],
    ["2.75", 165], [",5", 30], ["1,", 60], [" 1,5 ", 90], ["1,3333", 80], ["8760", 525600]]) {
    assert.equal(minutesFromHoursText(text), minutes, text);
  }
});

test("rechaza valores incompletos o inválidos sin reutilizar el tiempo anterior", () => {
  for (const text of ["", " ", ",", "-1", "1,2,3", "1,2.3", "abc", "1e3", "Infinity", "NaN", "8760,01", "0,001", null]) {
    assert.equal(minutesFromHoursText(text), null, String(text));
  }
});

test("abrir y guardar las horas de registros anteriores conserva sus minutos", () => {
  for (let minutes = 0; minutes <= 1440; minutes += 1) {
    assert.equal(minutesFromHoursText(hoursTextFromMinutes(minutes)), minutes);
  }
  assert.equal(hoursTextFromMinutes(90), "1,5");
  assert.equal(minutesFromHoursText(hoursTextFromMinutes(525600)), 525600);
});
