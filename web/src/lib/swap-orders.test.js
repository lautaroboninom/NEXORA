import test from "node:test";
import assert from "node:assert/strict";

import {
  SWAP_RECEIVED_TITLE,
  SWAP_REMITO_MAX_PRINT_LINES,
  activeReceivedDevices,
  deliveryOrderDefaultDeposit,
  deliveryOrderItemCanOmitPartida,
  formatOsReference,
  isSwapOrder,
  swapOrderPrintLineCount,
  swapOrderState,
  swapReceivedDeviceLine,
  swapReceivedLegendLines,
  wrapRemitoLegend,
} from "./delivery-orders.js";

const recibido = (extra = {}) => ({
  ingresoId: 29012,
  equipmentLabel: "ResMed AirSense 10",
  equipmentSerial: "23161234567",
  status: "pendiente_rt",
  destino: "venta",
  sortOrder: 0,
  ...extra,
});

test("el cambio de equipos sale de VAL como una venta", () => {
  assert.equal(deliveryOrderDefaultDeposit("swap"), "VAL");
  assert.equal(isSwapOrder({ deliveryType: "swap" }), true);
  assert.equal(isSwapOrder("sale"), false);
  assert.equal(
    deliveryOrderItemCanOmitPartida({ deliveryType: "swap" }, { articleRequiresPartida: false }),
    true
  );
});

test("la OS se nombra igual que en la leyenda del backend", () => {
  assert.equal(formatOsReference(29012), "OS 29012");
  assert.equal(formatOsReference("123"), "OS 00123");
  assert.equal(formatOsReference(""), "");
});

test("cada equipo recibido ocupa un renglón con marca, serie y OS", () => {
  assert.equal(swapReceivedDeviceLine(recibido()), "- ResMed AirSense 10 NS 23161234567 (OS 29012)");
  assert.equal(
    swapReceivedDeviceLine(recibido({ equipmentSerial: "", equipmentInternalNumber: "MG 0042" })),
    "- ResMed AirSense 10 Interno MG 0042 (OS 29012)"
  );
});

test("el pie del RT lleva el título y omite los equipos liberados al cancelar", () => {
  const lines = swapReceivedLegendLines({
    receivedDevices: [
      recibido(),
      recibido({ ingresoId: 29013, equipmentSerial: "X1", status: "descartado", sortOrder: 1 }),
    ],
  });
  assert.deepEqual(lines, [SWAP_RECEIVED_TITLE, "- ResMed AirSense 10 NS 23161234567 (OS 29012)"]);
  assert.deepEqual(swapReceivedLegendLines({ receivedDevices: [] }), []);
});

test("las leyendas se cortan en 50 caracteres sin partir palabras", () => {
  const lines = wrapRemitoLegend(
    "- Concentrador de oxígeno Philips EverFlo Q 5 litros NS AB123456789 (OS 29012)"
  );
  assert.ok(lines.length > 1);
  assert.ok(lines.every((line) => line.length <= 50));
  assert.equal(lines.join(" "), "- Concentrador de oxígeno Philips EverFlo Q 5 litros NS AB123456789 (OS 29012)");
  assert.deepEqual(wrapRemitoLegend("x".repeat(60)), ["x".repeat(50), "x".repeat(10)]);
});

test("los renglones del RT suman leyenda general, artículos, descuentos y el pie", () => {
  const order = {
    remitoGeneralLegend: "Venta con equipo en parte de pago",
    items: [
      {
        articleCode: "1105003",
        description: "CPAP",
        remitoArticleLegend: "Con humidificador",
        discountPercent: "10",
        partidas: [{ partida: "A1" }, { partida: "A2" }],
      },
      { articleCode: "1208009", description: "Máscara", partidas: [] },
    ],
    receivedDevices: [recibido()],
  };
  // 1 leyenda general + 1 leyenda de artículo + 2 partidas con su descuento (4) + 1 renglón
  // sin partida + 2 del pie (título y equipo).
  assert.equal(swapOrderPrintLineCount(order), 1 + 1 + 4 + 1 + 2);
  assert.equal(SWAP_REMITO_MAX_PRINT_LINES, 22);
});

test("el estado del cambio dice qué falta antes y después del RT", () => {
  const sinDestino = swapOrderState({
    receivedDevices: [recibido({ status: "sin_destino", destino: "" }), recibido({ ingresoId: 2, status: "pendiente_rt" })],
  });
  assert.equal(sinDestino.destinationsPending, 1);
  assert.match(sinDestino.blockedReason, /destino/);

  const conError = swapOrderState({ receivedDevices: [recibido({ status: "error" })] });
  assert.equal(conError.errors, 1);
  assert.equal(conError.blockedReason, "");

  const aplicado = swapOrderState({ receivedDevices: [recibido({ status: "aplicado" })] });
  assert.equal(aplicado.allApplied, true);
});

test("los equipos activos salen en el orden en que se cargaron", () => {
  const devices = activeReceivedDevices({
    receivedDevices: [recibido({ ingresoId: 2, sortOrder: 1 }), recibido({ ingresoId: 1, sortOrder: 0 })],
  });
  assert.deepEqual(devices.map((device) => device.ingresoId), [1, 2]);
});
