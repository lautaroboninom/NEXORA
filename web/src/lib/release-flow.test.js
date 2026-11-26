import test from "node:test";
import assert from "node:assert/strict";

import {
  confirmApprovalPrintMessage,
  getReleaseFlow,
  isCompanyOwnedEquipment,
  isUnsoldDemoReturn,
  isUnsoldOwnReturn,
  offersReleaseOrderOnApproval,
} from "./release-flow.js";
import { classifyReleaseSelection } from "./release-bulk.js";

// Caso del 07/09/2026 (OS 29666): la OS llegó a "Listo para liberar" y se liberó con el
// presupuesto todavía en `presupuestado`. Este es el mismo corte que hace el backend en
// RemitoSalidaPdfView; acá se adelanta para que el operador lo vea antes de apretar.

test("no deja liberar con el presupuesto emitido y sin aprobar", () => {
  const flow = getReleaseFlow({ id: 29666, estado: "reparado", presupuesto_estado: "presupuestado" });

  assert.equal(flow.canSubmit, false);
  assert.match(flow.blockedReason, /sin aprobar/);
  assert.equal(flow.statusText, flow.blockedReason);
});

test("el presupuesto aprobado o rechazado sigue liberando", () => {
  for (const presupuesto_estado of ["aprobado", "rechazado"]) {
    const flow = getReleaseFlow({ id: 1, estado: "reparado", presupuesto_estado });
    assert.equal(flow.blockedReason, "", `bloqueó con presupuesto ${presupuesto_estado}`);
    assert.equal(flow.canSubmit, true);
  }
});

// Caso del 09/09/2026 (OS 29639): un aspirador de un cliente, sin garantía, reparado y
// liberado el mismo día con el presupuesto todavía en `pendiente` -ni siquiera emitido-.
// El corte del 07/09 sólo miraba `presupuestado`, así que esta OS pasó de largo.
test("no deja liberar la reparación de un cliente que nadie presupuestó", () => {
  for (const presupuesto_estado of [undefined, "", "pendiente"]) {
    const flow = getReleaseFlow({ id: 29639, estado: "reparado", presupuesto_estado, motivo: "reparación" });

    assert.equal(flow.canSubmit, false, `dejó liberar con presupuesto ${presupuesto_estado}`);
    assert.match(flow.blockedReason, /no está cerrado/);
  }
});

test("el \"No aplica\" es la salida para el trabajo que no se cobra", () => {
  const flow = getReleaseFlow({ id: 1, estado: "reparado", presupuesto_estado: "no_aplica" });

  assert.equal(flow.blockedReason, "");
  assert.equal(flow.canSubmit, true);
});

test("la garantía y el trabajo sin cargo también requieren cerrar el presupuesto", () => {
  const casos = [
    { nombre: "garantía de fábrica", row: { garantia_fabrica: true } },
    { nombre: "garantía de reparación", row: { garantia_reparacion: true } },
    { nombre: "equipo propio", row: { numero_interno: "MG 1234" } },
    // Mismo criterio que el backend (`mg_codes`): sin espacio o con ceros adelante sigue siendo
    // nuestro. Con el tope viejo de 4 dígitos, "MG 001678" pedía presupuesto.
    { nombre: "equipo propio sin espacio", row: { numero_interno: "MG1234" } },
    { nombre: "equipo propio con ceros adelante", row: { numero_interno: "MG 001678" } },
    { nombre: "reparación de alquiler", row: { motivo: "reparación alquiler" } },
    // La devolución de demo no se libera nunca: tiene su propio corte, antes que el
    // presupuesto (ver "getReleaseFlow no deja liberar una devolución de demo").
  ];

  for (const { nombre, row } of casos) {
    const flow = getReleaseFlow({ id: 1, estado: "reparado", presupuesto_estado: "pendiente", ...row });
    assert.match(flow.blockedReason, /no está cerrado/, `dejó liberar ${nombre}`);
    assert.equal(flow.canSubmit, false, `dejó liberar ${nombre}`);
    assert.equal(getReleaseFlow({ id: 1, estado: "reparado", ...row, presupuesto_estado: "aprobado", total: 0 }).canSubmit, true);
  }
});

test("el MG vendido vuelve a necesitar presupuesto", () => {
  // Dejó de ser nuestro: la reparación se le cobra al cliente que lo compró.
  const flow = getReleaseFlow({
    id: 1,
    estado: "reparado",
    presupuesto_estado: "pendiente",
    numero_interno: "MG 1234",
    mg_estado: "inactivo_venta",
  });

  assert.equal(flow.canSubmit, false);
  assert.match(flow.blockedReason, /no está cerrado/);
});

test("la devolución sin reparar también requiere cerrar el presupuesto", () => {
  const flow = getReleaseFlow({ id: 1, estado: "no_se_repara", presupuesto_estado: "pendiente" });
  assert.match(flow.blockedReason, /no está cerrado/);
  assert.equal(flow.canSubmit, false);
  assert.equal(getReleaseFlow({ id: 1, estado: "no_se_repara", presupuesto_estado: "rechazado" }).canSubmit, true);
});

test("controlado sin defecto en equipo de cliente requiere presupuesto cerrado para salir", () => {
  // En clientes, controlar sin defecto tiene trabajo a presupuestar/cobrar (revisión técnica):
  // debe estar aprobado, rechazado o marcado explícitamente como no_aplica.
  const flowPendiente = getReleaseFlow({ id: 1, estado: "controlado_sin_defecto", presupuesto_estado: "pendiente" });
  assert.equal(flowPendiente.canSubmit, false);
  assert.match(flowPendiente.blockedReason, /no está cerrado/);

  const flowNoAplica = getReleaseFlow({ id: 1, estado: "controlado_sin_defecto", presupuesto_estado: "no_aplica" });
  assert.equal(flowNoAplica.blockedReason, "");
  assert.equal(flowNoAplica.canSubmit, true);

  const flowPropio = getReleaseFlow({ id: 1, estado: "controlado_sin_defecto", presupuesto_estado: "pendiente", numero_interno: "MG 1234" });
  assert.match(flowPropio.blockedReason, /no está cerrado/);
  assert.equal(flowPropio.canSubmit, false);
});

test("una OS ya liberada puede reimprimir aunque el presupuesto siga sin aprobar", () => {
  const flow = getReleaseFlow({ id: 29666, estado: "liberado", presupuesto_estado: "presupuestado" });

  assert.equal(flow.isReprint, true);
  assert.equal(flow.blockedReason, "");
  assert.equal(flow.canSubmit, true);
});

// Caso del 08/09/2026 (OS 29643): un MG de alquiler reparado se vendió desde la hoja de
// servicio, la OS saltó a `vendido_pendiente_entrega` y el modal la bloqueaba entera. El
// backend nunca la bloqueó -está en ESTADOS_SALIDA_YA_EMITIDA- y el papel del trabajo hecho
// hace falta en el mostrador, así que se imprime sin tocar la OS.
test("una venta pendiente de entrega imprime la orden sin liberar", () => {
  const flow = getReleaseFlow({ id: 29643, estado: "vendido_pendiente_entrega", resolucion: "reparado" });

  assert.equal(flow.blockedReason, "");
  assert.equal(flow.isSalePending, true);
  assert.equal(flow.isReprint, true);
  assert.equal(flow.canSubmit, true);
  assert.match(flow.statusText, /Marcar venta entregada/);
});

test("el lote no barre una venta pendiente de entrega", () => {
  const { ready, blocked } = classifyReleaseSelection([
    { id: 1, estado: "reparado", presupuesto_estado: "aprobado" },
    { id: 29643, estado: "vendido_pendiente_entrega", resolucion: "reparado" },
  ]);

  assert.deepEqual(ready.map((item) => item.id), [1]);
  assert.deepEqual(blocked.map((item) => item.id), [29643]);
  assert.match(blocked[0].reason, /venta pendiente de entrega/);
  assert.match(blocked[0].reason, /RT/);
});

test("el lote también aparta la OS con el presupuesto sin aprobar", () => {
  const rows = [
    { id: 1, estado: "reparado", presupuesto_estado: "aprobado" },
    { id: 2, estado: "reparado", presupuesto_estado: "presupuestado" },
  ];

  const { ready, blocked } = classifyReleaseSelection(rows);

  assert.deepEqual(ready.map((item) => item.id), [1]);
  assert.deepEqual(blocked.map((item) => item.id), [2]);
  assert.match(blocked[0].reason, /sin aprobar/);
});

test("un presupuesto anulado, emitido o desconocido no habilita la reparación cobrable", () => {
  for (const presupuesto_estado of ["anulado", "emitido", "desconocido"]) {
    assert.equal(getReleaseFlow({ id: 1, estado: "reparado", presupuesto_estado }).canSubmit, false);
  }
});

test("una serie con aspecto de MG o una garantía falsa no eximen del presupuesto", () => {
  for (const extra of [{ numero_serie: "MG 1234" }, { garantia_fabrica: "false" }]) {
    assert.equal(getReleaseFlow({ id: 1, estado: "reparado", presupuesto_estado: "pendiente", ...extra }).canSubmit, false);
  }
});

test("el lote aparta también la reparación sin presupuesto", () => {
  const { ready, blocked } = classifyReleaseSelection([
    { id: 1, estado: "reparado", presupuesto_estado: "aprobado" },
    { id: 2, estado: "reparado", presupuesto_estado: "pendiente", numero_interno: null },
  ]);
  assert.deepEqual(ready.map((item) => item.id), [1]);
  assert.deepEqual(blocked.map((item) => item.id), [2]);
});

test("SIED OS 29868 solo queda lista después de aprobar el presupuesto de garantía por $0", () => {
  const row = { id: 29868, estado: "reparado", garantia_reparacion: true, total: 0 };
  for (const presupuesto_estado of ["pendiente", "presupuestado", "emitido"]) {
    assert.equal(getReleaseFlow({ ...row, presupuesto_estado }).canSubmit, false);
    assert.deepEqual(classifyReleaseSelection([{ ...row, presupuesto_estado }]).ready, []);
  }
  assert.equal(getReleaseFlow({ ...row, presupuesto_estado: "aprobado" }).canSubmit, true);
  assert.equal(classifyReleaseSelection([{ ...row, presupuesto_estado: "aprobado" }]).ready[0].id, 29868);
});

test("una resolución anticipada no saltea el presupuesto pendiente", () => {
  assert.equal(getReleaseFlow({ id: 1, estado: "reparar", resolucion: "no_reparado", presupuesto_estado: "pendiente" }).canSubmit, false);
});

test("offersReleaseOrderOnApproval incluye controlados sin defecto igual que reparados para equipos de clientes", () => {
  assert.equal(offersReleaseOrderOnApproval({ id: 1, estado: "reparado" }), true);
  assert.equal(offersReleaseOrderOnApproval({ id: 2, estado: "controlado_sin_defecto" }), true);
  assert.equal(offersReleaseOrderOnApproval({ id: 3, estado: "CONTROLADO_SIN_DEFECTO" }), true);

  // Lote en Presupuestados: 3 reparados + 1 controlado sin defecto -> los 4 imprimen orden de salida
  const lote = [
    { id: 30037, estado: "reparado" },
    { id: 30038, estado: "reparado" },
    { id: 30039, estado: "controlado_sin_defecto" },
    { id: 30040, estado: "reparado" },
  ];
  assert.deepEqual(
    lote.filter(offersReleaseOrderOnApproval).map((r) => r.id),
    [30037, 30038, 30039, 30040],
  );
});

test("offersReleaseOrderOnApproval excluye equipos propios de MG BIO y estados aún no finalizados", () => {
  for (const estado of ["reparado", "controlado_sin_defecto"]) {
    assert.equal(offersReleaseOrderOnApproval({ id: 1, estado, numero_interno: "MG 1234" }), false);
    assert.equal(offersReleaseOrderOnApproval({ id: 1, estado, es_propietario_mg: true }), false);
    assert.equal(offersReleaseOrderOnApproval({ id: 1, estado, es_cliente_mg_owner: true }), false);
    // Un MG vendido pertenece al cliente y sí ofrece orden de salida
    assert.equal(
      offersReleaseOrderOnApproval({ id: 1, estado, numero_interno: "MG 1234", mg_estado: "inactivo_venta" }),
      true,
    );
  }

  for (const estado of ["ingresado", "diagnosticado", "presupuestado", "reparar", "no_se_repara", "liberado", "", null]) {
    assert.equal(offersReleaseOrderOnApproval({ id: 1, estado }), false, `ofreció orden para estado ${estado}`);
  }
});

// OS 29918: devolución de demo de RESPIROXS. El equipo es nuestro (la hoja dice «Propiedad:
// MG BIO»), no tiene código MG y el ingreso sigue mostrando al cliente que lo devolvió. Al
// marcar «No aplica» el sistema ofrecía liberarlo; vuelve a VAL para otra demo o la venta.
test("offersReleaseOrderOnApproval no ofrece liberar una devolución de demo", () => {
  const demo = { id: 29918, numero_serie: "B3C25419012", numero_interno: "", motivo: "devolución demo" };
  for (const estado of ["reparado", "controlado_sin_defecto"]) {
    assert.equal(offersReleaseOrderOnApproval({ ...demo, estado }), false);
    assert.equal(offersReleaseOrderOnApproval({ ...demo, estado, motivo: "Devolucion Demo" }), false);
    assert.equal(offersReleaseOrderOnApproval({ ...demo, estado, presupuesto_estado: "no_aplica" }), false);
    // Vendida la demo, el equipo es del comprador y sí se libera.
    assert.equal(offersReleaseOrderOnApproval({ ...demo, estado, mg_estado: "inactivo_venta" }), true);
    // Otros motivos de un equipo de cliente no cambian.
    assert.equal(offersReleaseOrderOnApproval({ ...demo, estado, motivo: "reparación" }), true);
  }
});

test("getReleaseFlow no deja liberar una devolución de demo, aunque el presupuesto esté pendiente", () => {
  const demo = { id: 29918, numero_serie: "B3C25419012", numero_interno: "", motivo: "devolución demo" };
  for (const estado of ["reparado", "controlado_sin_defecto", "no_se_repara"]) {
    for (const presupuesto_estado of ["no_aplica", "aprobado", "pendiente", undefined]) {
      const flow = getReleaseFlow(
        { ...demo, estado, presupuesto_estado, resolucion: "no_se_encontro_falla" },
        { canManageResolution: true },
      );
      assert.equal(flow.canSubmit, false, `${estado}/${presupuesto_estado}`);
      assert.match(flow.blockedReason, /no se libera/);
      assert.match(flow.blockedReason, /VAL/);
      assert.equal(flow.statusText, flow.blockedReason);
    }
  }
});

test("la demo vendida y la reimpresión no quedan bloqueadas por la demo", () => {
  const demo = { id: 29918, motivo: "devolución demo", presupuesto_estado: "no_aplica" };
  assert.equal(isUnsoldDemoReturn({ ...demo, estado: "vendido_pendiente_entrega" }), false);
  assert.equal(getReleaseFlow({ ...demo, estado: "vendido_pendiente_entrega" }).canSubmit, true);
  assert.equal(getReleaseFlow({ ...demo, estado: "vendido_entregado" }).canSubmit, true);
  // Una orden ya emitida sigue pudiéndose reimprimir.
  const reprint = getReleaseFlow({ ...demo, estado: "liberado", resolucion: "no_se_encontro_falla" });
  assert.equal(reprint.isReprint, true);
  assert.equal(reprint.canSubmit, true);
});

test("el lote deja afuera la devolución de demo", () => {
  const { ready, blocked } = classifyReleaseSelection([
    { id: 1, estado: "controlado_sin_defecto", presupuesto_estado: "no_aplica" },
    { id: 29918, estado: "controlado_sin_defecto", presupuesto_estado: "no_aplica", motivo: "devolución demo" },
  ]);
  assert.deepEqual(ready.map((item) => item.id), [1]);
  assert.deepEqual(blocked.map((item) => item.id), [29918]);
  assert.match(blocked[0].reason, /no se libera/);
});

test("isCompanyOwnedEquipment reconoce demos, equipos MG y devoluciones RDN", () => {
  assert.equal(isCompanyOwnedEquipment({ motivo: "devolución demo" }), true);
  assert.equal(isCompanyOwnedEquipment({ numero_interno: "MG 1234" }), true);
  assert.equal(isCompanyOwnedEquipment({ motivo: "reparación" }), false);
  assert.equal(isCompanyOwnedEquipment({}), false);
  assert.equal(isCompanyOwnedEquipment({ remito_ingreso: "RDN R 00004-00005400" }), true);
});

test("el RDN es propio aunque el motivo no diga demo y no se libera individualmente ni por lote", () => {
  const rdn = { id: 29917, estado: "reparado", motivo: "reparación", presupuesto_estado: "aprobado", remito_ingreso: " rdn R 00004-00005400 " };
  assert.equal(isUnsoldOwnReturn(rdn), true);
  assert.equal(getReleaseFlow(rdn).canSubmit, false);
  assert.match(getReleaseFlow(rdn).blockedReason, /RDN/);
  assert.equal(offersReleaseOrderOnApproval(rdn), false);
  assert.equal(classifyReleaseSelection([rdn]).ready.length, 0);
  assert.equal(isUnsoldOwnReturn({ ...rdn, estado: "vendido_pendiente_entrega" }), false);
  assert.equal(getReleaseFlow({ ...rdn, estado: "vendido_pendiente_entrega" }).canSubmit, true);
  assert.equal(isUnsoldOwnReturn({ ...rdn, remito_ingreso: "RIS R 00004-00005400" }), false);
  assert.equal(isUnsoldOwnReturn({ ...rdn, remito_ingreso: "RDNX" }), false);
});

test("confirmApprovalPrintMessage adapta el texto a reparados, controlados sin defecto y lotes mixtos", () => {
  assert.equal(confirmApprovalPrintMessage([]), "");
  assert.equal(
    confirmApprovalPrintMessage({ id: 30037, estado: "reparado" }),
    "Este equipo ya está reparado. ¿Imprimir orden de salida?",
  );
  assert.equal(
    confirmApprovalPrintMessage([{ id: 30039, estado: "controlado_sin_defecto" }]),
    "Este equipo ya está controlado sin defecto. ¿Imprimir orden de salida?",
  );
  assert.equal(
    confirmApprovalPrintMessage([
      { id: 30037, estado: "reparado" },
      { id: 30038, estado: "reparado" },
    ]),
    "Hay 2 equipos reparados. ¿Imprimir todas las órdenes de salida juntas?",
  );
  assert.equal(
    confirmApprovalPrintMessage([
      { id: 30039, estado: "controlado_sin_defecto" },
      { id: 30041, estado: "controlado_sin_defecto" },
    ]),
    "Hay 2 equipos controlados sin defecto. ¿Imprimir todas las órdenes de salida juntas?",
  );
  assert.equal(
    confirmApprovalPrintMessage([
      { id: 30037, estado: "reparado" },
      { id: 30038, estado: "reparado" },
      { id: 30039, estado: "controlado_sin_defecto" },
      { id: 30040, estado: "reparado" },
    ]),
    "Hay 4 equipos listos para salir (reparados / controlados sin defecto). ¿Imprimir todas las órdenes de salida juntas?",
  );
});


