import test from "node:test";
import assert from "node:assert/strict";
import {
  deliveryOrderAppendRentalEquipment,
  deliveryOrderBejermanCustomerLabel,
  deliveryOrderCommercialLabel,
  deliveryOrderDefaultDeposit,
  deliveryOrderFindStockLot,
  deliveryOrderIsOccasionalCustomer,
  deliveryOrderManualRemitoMetadataError,
  deliveryOrderOccasionalCustomerDocument,
  deliveryOrderOccasionalCustomerReady,
  deliveryOrderPartidaIsFixedEquipment,
  deliveryOrderPendingDeliveryDays,
  deliveryOrderRemitoSellerCode,
  deliveryOrderRemitoSellerError,
  deliveryOrderRentalEquipmentKey,
  deliveryOrderRentalLotBlockReason,
  deliveryOrderSelectedRentalKeys,
  deliveryOrderSplitRentalLots,
  deliveryOrderUsedPartidaKeys,
  isDeliveryOrderBlankItem,
  isOccasionalCustomerName,
} from "./delivery-orders.js";

test("la etiqueta comercial muestra el plazo y el TC vigentes, salvo en las fichas que los muestran aparte", () => {
  const order = {
    sellerName: "TOM Tomás Pérez Ávila",
    commercialDeadline: " 30/60/90ff ",
    commercialExchangeRate: "1570",
    priceCurrency: "ARS",
  };
  assert.equal(deliveryOrderCommercialLabel(order), "TOM Tomás Pérez Ávila - 30/60/90ff - $ - TC 1570");
  assert.equal(deliveryOrderCommercialLabel(order, { includeTerms: false }), "TOM Tomás Pérez Ávila - $");
  assert.equal(
    deliveryOrderCommercialLabel({ ...order, commercialDeadline: "", commercialExchangeRate: "", priceCurrency: "USD" }),
    "TOM Tomás Pérez Ávila - U$S",
  );
});

test("la emisión propone el comercial de la orden y nunca Administración", () => {
  assert.equal(deliveryOrderRemitoSellerCode([{ deliveryType: "sale", sellerCode: "tom" }]), "TOM");
  assert.equal(deliveryOrderRemitoSellerCode([{ deliveryType: "sale", sellerCode: "ADM" }]), "");
  assert.equal(
    deliveryOrderRemitoSellerCode([
      { deliveryType: "sale", sellerCode: "TOM" },
      { deliveryType: "sale", sellerCode: "EZE" },
    ]),
    "",
  );
});

test("venta y cambio exigen vendedor comercial antes de emitir el remito", () => {
  const sale = [{ deliveryType: "sale" }];
  assert.equal(deliveryOrderRemitoSellerError(sale, "TOM"), "");
  assert.match(deliveryOrderRemitoSellerError(sale, "ADM"), /vendedor comercial/);
  assert.match(deliveryOrderRemitoSellerError([{ deliveryType: "swap" }], ""), /vendedor comercial/);
  assert.equal(deliveryOrderRemitoSellerError([{ deliveryType: "rental" }], "ADM"), "");
});

test("el remito manual exige la fecha del comprobante y un vendedor comercial", () => {
  const remito = { remitoNumber: "RT R 00001-00024109", issueDate: "2026-10-20" };
  assert.equal(deliveryOrderManualRemitoMetadataError([remito], "TOM", "sale"), "");
  assert.match(deliveryOrderManualRemitoMetadataError([{ ...remito, issueDate: "" }], "TOM", "sale"), /fecha real/);
  assert.match(deliveryOrderManualRemitoMetadataError([remito], "ADM", "sale"), /vendedor comercial/);
  assert.match(deliveryOrderManualRemitoMetadataError([remito], "", "swap"), /vendedor comercial/);
});

test("cada remito manual pendiente necesita una fecha de calendario válida", () => {
  const remito = { remitoNumber: "RT R 00001-00024109", issueDate: "2024-02-29" };
  assert.equal(deliveryOrderManualRemitoMetadataError([remito], "EZE"), "");
  for (const issueDate of ["2026-02-29", "2026-04-31", "20/10/2026", "2026-13-01", "0000-01-01"]) {
    assert.match(deliveryOrderManualRemitoMetadataError([{ ...remito, issueDate }], "EZE"), /fecha válida/);
  }
  assert.match(deliveryOrderManualRemitoMetadataError([
    remito,
    { remitoNumber: "RT R 00001-00024110", issueDate: "" },
  ], "EZE"), /00024110/);
});

test("la recuperación no exige datos nuevos para remitos ya registrados", () => {
  const completed = { remitoNumber: "RT R 00001-00024109", completed: true };
  const pending = { remitoNumber: "RT R 00001-00024110", issueDate: "2026-10-21" };
  assert.equal(deliveryOrderManualRemitoMetadataError([completed, pending], "TOM"), "");
  assert.equal(deliveryOrderManualRemitoMetadataError([completed], ""), "");
  assert.equal(deliveryOrderManualRemitoMetadataError([{ remitoNumber: "RT R 00004-00024109" }], ""), "");
});

test("alquiler, reparación y demostración conservan su vendedor operativo", () => {
  const remito = { remitoNumber: "RTA R 1-24109", issueDate: "2026-10-20" };
  assert.equal(deliveryOrderManualRemitoMetadataError([remito], "ADM", "rental"), "");
  assert.equal(deliveryOrderManualRemitoMetadataError([remito], "ADM", "service_release"), "");
  assert.equal(deliveryOrderManualRemitoMetadataError([remito], "ADM", "demo"), "");
});

test("los códigos comerciales personalizados se conservan dentro del límite de Bejerman", () => {
  const remito = { remitoNumber: "RT R 00001-00024109", issueDate: "2026-10-20" };
  assert.equal(deliveryOrderManualRemitoMetadataError([remito], "OTRO", "sale"), "");
  assert.match(deliveryOrderManualRemitoMetadataError([remito], "LARGO", "sale"), /vendedor comercial/);
});

test("un NS con stock en STL que NEXORA no deja alquilar no se ofrece como disponible", () => {
  // E2321905419: stock 1 en STL por un remito manual que no lo descontó, pero alquilado desde 2024.
  const lots = [
    { partida: "MZJ5S121199", rentalAvailable: true },
    {
      partida: "E2321905419",
      rentalAvailable: false,
      rentalBlockReason: "El NS E2321905419 está en la OS-25863, que ya figura alquilada.",
    },
    { partida: "L-VAL-1" },
  ];

  const { usable, blocked } = deliveryOrderSplitRentalLots(lots);

  assert.deepEqual(usable.map((lot) => lot.partida), ["MZJ5S121199", "L-VAL-1"]);
  assert.deepEqual(blocked.map((lot) => lot.partida), ["E2321905419"]);
  assert.equal(
    deliveryOrderRentalLotBlockReason(blocked[0]),
    "El NS E2321905419 está en la OS-25863, que ya figura alquilada.",
  );
});

test("un NS bloqueado sin motivo informado igual dice que no se puede alquilar", () => {
  assert.equal(
    deliveryOrderRentalLotBlockReason({ partida: "X1", rentalAvailable: false }),
    "El NS X1 no está disponible para alquilar.",
  );
  assert.equal(deliveryOrderRentalLotBlockReason({ partida: "X1" }), "");
  assert.deepEqual(deliveryOrderSplitRentalLots(null), { usable: [], blocked: [] });
});

test("una partida que no está en un listado recortado no se da por faltante", () => {
  // OE-00478: el listado de SAR cortaba en 100 partidas y E23BE703521 quedaba afuera con stock.
  const lots = [{ partida: "E23BD501024", stockAvailableQuantity: 1 }];

  assert.deepEqual(deliveryOrderFindStockLot(lots, " e23bd501024 "), { lot: lots[0], missing: false });
  assert.deepEqual(deliveryOrderFindStockLot(lots, "E23BE703521"), { lot: null, missing: true });
  assert.deepEqual(deliveryOrderFindStockLot(lots, "E23BE703521", { truncated: true }), { lot: null, missing: false });
  assert.deepEqual(deliveryOrderFindStockLot(null, "E23BE703521", {}), { lot: null, missing: true });
});

test("reconoce los nombres locales que marcan un cliente ocasional", () => {
  assert.equal(isOccasionalCustomerName("Particular"), true);
  assert.equal(isOccasionalCustomerName("  pärticular "), true);
  assert.equal(isOccasionalCustomerName("Consumidor Final"), true);
  assert.equal(isOccasionalCustomerName("Cliente Vario"), true);
  assert.equal(isOccasionalCustomerName("SEDESA S.A."), false);
  assert.equal(isOccasionalCustomerName(""), false);
});

test("una orden es ocasional solo si es un particular sin código Bejerman", () => {
  assert.equal(deliveryOrderIsOccasionalCustomer({ customerName: "Particular", bejermanCustomerCode: "" }), true);
  // El código cargado a mano manda: si existe en Bejerman no se emite como ocasional.
  assert.equal(deliveryOrderIsOccasionalCustomer({ customerName: "Particular", bejermanCustomerCode: "PELLEG" }), false);
  // Un cliente real sin mapear no es un ocasional, le falta el mapeo.
  assert.equal(deliveryOrderIsOccasionalCustomer({ customerName: "SEDESA S.A.", bejermanCustomerCode: "" }), false);
});

test("el ocasional necesita nombre y documento del propietario", () => {
  assert.equal(deliveryOrderOccasionalCustomerReady({ propietarioNombre: "Jorge Brunasco", propietarioDoc: "27858174" }), true);
  assert.equal(deliveryOrderOccasionalCustomerReady({ propietarioNombre: "Jorge Brunasco", propietarioDoc: "" }), false);
  assert.equal(deliveryOrderOccasionalCustomerReady({ propietarioNombre: "", propietarioDoc: "27858174" }), false);
});

test("el documento del ocasional se normaliza a dígitos y sólo aplica a particulares", () => {
  // El maestro guarda el documento sin puntos; el ingreso puede traerlo con formato.
  assert.equal(
    deliveryOrderOccasionalCustomerDocument({ customerName: "Particular", propietarioDoc: "30.710.698" }),
    "30710698",
  );
  assert.equal(
    deliveryOrderOccasionalCustomerDocument({ customerName: "Particular", propietarioDoc: "30710698" }),
    "30710698",
  );
  // Un cliente con código no se factura como ocasional aunque el ingreso tenga propietario.
  assert.equal(
    deliveryOrderOccasionalCustomerDocument({
      customerName: "SEDESA S.A.",
      bejermanCustomerCode: "SEDE",
      propietarioDoc: "30710698",
    }),
    "",
  );
  assert.equal(deliveryOrderOccasionalCustomerDocument({ customerName: "Particular" }), "");
});

test("el rótulo de cliente Bejerman muestra el propietario del ocasional", () => {
  assert.equal(deliveryOrderBejermanCustomerLabel({ bejermanCustomerCode: "SEDE" }), "SEDE");
  assert.equal(
    deliveryOrderBejermanCustomerLabel({
      customerName: "Particular",
      bejermanCustomerCode: "",
      propietarioNombre: "Jorge Brunasco",
      propietarioDoc: "27858174",
    }),
    "Cliente ocasional - Jorge Brunasco - Doc. 27858174",
  );
  assert.equal(deliveryOrderBejermanCustomerLabel({ customerName: "Particular" }), "Cliente ocasional");
  assert.equal(deliveryOrderBejermanCustomerLabel({ customerName: "SEDESA S.A." }), "");
});

test("excluye de las sugerencias las partidas usadas arriba para el mismo articulo y deposito", () => {
  const items = [
    {
      articleCode: "1101003",
      stockDepositCode: "VAL",
      partidas: [{ partida: "D1-1489", stockDepositCode: "VAL" }],
    },
    {
      articleCode: "1101003",
      stockDepositCode: "VAL",
      partidas: [{ partida: "", stockDepositCode: "VAL" }],
    },
  ];

  assert.deepEqual(
    [...deliveryOrderUsedPartidaKeys(items, 1, 0, "VAL")],
    ["d1-1489"],
  );
});

test("cada tipo de entrega sale de su propio deposito", () => {
  // Espejo de remito_profile_for_type: una reparación sale de STC, no del depósito de venta.
  assert.equal(deliveryOrderDefaultDeposit("service_release"), "STC");
  assert.equal(deliveryOrderDefaultDeposit("rental"), "STL");
  assert.equal(deliveryOrderDefaultDeposit("sale"), "VAL");
  assert.equal(deliveryOrderDefaultDeposit("demo"), "VAL");
  // Acepta la orden entera y cae en el depósito central si el tipo no se conoce.
  assert.equal(deliveryOrderDefaultDeposit({ deliveryType: "service_release" }), "STC");
  assert.equal(deliveryOrderDefaultDeposit(""), "VAL");
  assert.equal(deliveryOrderDefaultDeposit(undefined), "VAL");
});

test("solo la reparacion tiene la partida atada al equipo del cliente", () => {
  assert.equal(deliveryOrderPartidaIsFixedEquipment("service_release"), true);
  assert.equal(deliveryOrderPartidaIsFixedEquipment({ deliveryType: "service_release" }), true);
  assert.equal(deliveryOrderPartidaIsFixedEquipment("sale"), false);
  assert.equal(deliveryOrderPartidaIsFixedEquipment("rental"), false);
});

test("las claves de equipos de alquiler identifican OS o deviceId", () => {
  assert.equal(deliveryOrderRentalEquipmentKey({ ingresoId: 123 }), "os:123");
  assert.equal(deliveryOrderRentalEquipmentKey({ deviceId: 456 }), "dev:456");
  assert.equal(deliveryOrderRentalEquipmentKey({ ingresoId: 123, deviceId: 456 }), "os:123");
  assert.equal(deliveryOrderRentalEquipmentKey({}), "");
});

test("selectedRentalKeys incluye equipos tanto a nivel renglón como dentro de sus partidas", () => {
  const items = [
    {
      articleCode: "1111001",
      ingresoId: "",
      deviceId: "",
      partidas: [
        { ingresoId: 101, deviceId: 1, partida: "CP001" },
        { ingresoId: 102, deviceId: 2, partida: "CP002" },
      ],
    },
    {
      articleCode: "1105001",
      ingresoId: "201",
      deviceId: "3",
      partidas: [{ ingresoId: "201", deviceId: "3", partida: "SP001" }],
    },
  ];

  const keys = deliveryOrderSelectedRentalKeys(items);
  assert.equal(keys.has("os:101"), true);
  assert.equal(keys.has("os:102"), true);
  assert.equal(keys.has("os:201"), true);
  assert.equal(keys.has("os:999"), false);
});

test("atajo alquiler: agregar dos equipos con el mismo artículo los consolida como partidas en el mismo renglón", () => {
  const initialItems = [
    {
      id: "",
      quantity: "1",
      articleCode: "",
      description: "",
      partidas: [{ partida: "", assignedQuantity: "1" }],
    },
  ];

  assert.equal(isDeliveryOrderBlankItem(initialItems[0]), true);

  const equip1 = {
    ingresoId: 101,
    deviceId: 1,
    articleCode: "1111001",
    articleName: "HUMIDIFICADOR",
    equipmentSerial: "HUM-001",
    accessories: "Manguera y cámara",
    stockAvailableQuantity: 1,
  };

  const equip2 = {
    ingresoId: 102,
    deviceId: 2,
    articleCode: "1111001",
    articleName: "HUMIDIFICADOR",
    equipmentSerial: "HUM-002",
    accessories: "Manguera y cámara",
    stockAvailableQuantity: 1,
  };

  // 1. Agregar el primer equipo: reemplaza el renglón inicial vacío
  const res1 = deliveryOrderAppendRentalEquipment(initialItems, equip1);
  assert.equal(res1.added, true);
  assert.equal(res1.targetIndex, 0);
  assert.equal(res1.items.length, 1);
  assert.equal(res1.items[0].articleCode, "1111001");
  assert.equal(res1.items[0].quantity, "1");
  assert.equal(res1.items[0].remitoArticleLegend, "Manguera y cámara");
  assert.equal(res1.items[0].partidas.length, 1);
  assert.equal(res1.items[0].partidas[0].partida, "HUM-001");
  assert.equal(res1.items[0].partidas[0].ingresoId, "101");

  // 2. Agregar el segundo equipo del MISMO artículo: no crea otro renglón, suma la partida y actualiza cantidad a 2
  const res2 = deliveryOrderAppendRentalEquipment(res1.items, equip2);
  assert.equal(res2.added, true);
  assert.equal(res2.targetIndex, 0);
  assert.equal(res2.items.length, 1, "No debe agregar un renglón separado");
  assert.equal(res2.items[0].quantity, "2", "La cantidad debe actualizarse al total de partidas");
  assert.equal(res2.items[0].partidas.length, 2, "Debe tener 2 partidas asignadas");
  assert.equal(res2.items[0].partidas[0].partida, "HUM-001");
  assert.equal(res2.items[0].partidas[1].partida, "HUM-002");
  assert.equal(res2.items[0].partidas[1].ingresoId, "102");
  assert.equal(res2.items[0].remitoArticleLegend, "Manguera y cámara");

  // 3. Agregar un equipo de OTRO artículo (ej. CPAP 1105001): crea un segundo renglón
  const equip3 = {
    ingresoId: 201,
    deviceId: 3,
    articleCode: "1105001",
    articleName: "CPAP RESMED",
    equipmentSerial: "CPAP-999",
    accessories: "Bolso y transformador",
    stockAvailableQuantity: 1,
  };

  const res3 = deliveryOrderAppendRentalEquipment(res2.items, equip3);
  assert.equal(res3.added, true);
  assert.equal(res3.targetIndex, 1);
  assert.equal(res3.items.length, 2, "Debe agregar un renglón para el nuevo artículo");
  assert.equal(res3.items[1].articleCode, "1105001");
  assert.equal(res3.items[1].quantity, "1");
  assert.equal(res3.items[1].partidas.length, 1);
  assert.equal(res3.items[1].partidas[0].partida, "CPAP-999");
  assert.equal(res3.items[1].remitoArticleLegend, "Bolso y transformador");

  // 4. Intentar agregar de nuevo un equipo ya presente no duplica
  const resDup = deliveryOrderAppendRentalEquipment(res3.items, equip1);
  assert.equal(resDup.added, false);
  assert.equal(resDup.items[0].partidas.length, 2);
});

test("atajo alquiler: si el renglón existente tenía cantidad mayor y fila vacía, ocupa la fila y preserva la cantidad", () => {
  const items = [
    {
      id: "item-1",
      quantity: "5",
      articleCode: "1111001",
      description: "Humidificador",
      remitoArticleLegend: "",
      partidas: [{ partida: "", assignedQuantity: "1" }],
    },
  ];

  const equip = {
    ingresoId: 101,
    deviceId: 1,
    articleCode: "1111001",
    articleName: "HUMIDIFICADOR",
    equipmentSerial: "HUM-001",
    accessories: "Manguera",
  };

  const res = deliveryOrderAppendRentalEquipment(items, equip);
  assert.equal(res.added, true);
  assert.equal(res.items.length, 1);
  assert.equal(res.items[0].quantity, "5", "Preserva la cantidad 5 preestablecida");
  assert.equal(res.items[0].partidas.length, 1);
  assert.equal(res.items[0].partidas[0].partida, "HUM-001");
  assert.equal(res.items[0].remitoArticleLegend, "Manguera");
});

test("una orden con remito de un día anterior sin «Entregar» cuenta los días que lleva", () => {
  const ahora = new Date(2026, 10, 16, 9, 30);
  const orden = {
    status: "armado_pendiente_entrega",
    remitoNumber: "RT R 00004-00005595",
    preparedAt: new Date(2026, 10, 6, 17, 45).toISOString(),
  };

  assert.equal(deliveryOrderPendingDeliveryDays(orden, ahora), 10);
  assert.equal(
    deliveryOrderPendingDeliveryDays({ ...orden, preparedAt: new Date(2026, 10, 15, 23, 50).toISOString() }, ahora),
    1,
  );
});

test("no marca las del día, las que no tienen remito ni las que ya se entregaron", () => {
  const ahora = new Date(2026, 10, 16, 18, 0);
  const orden = {
    status: "armado_pendiente_entrega",
    remitoNumber: "RTA R 00004-00005676",
    preparedAt: new Date(2026, 10, 16, 10, 15).toISOString(),
  };

  assert.equal(deliveryOrderPendingDeliveryDays(orden, ahora), 0);
  const vieja = { ...orden, preparedAt: new Date(2026, 10, 1, 10, 0).toISOString() };
  assert.equal(deliveryOrderPendingDeliveryDays({ ...vieja, remitoNumber: " " }, ahora), 0);
  assert.equal(deliveryOrderPendingDeliveryDays({ ...vieja, status: "entregado_no_facturable" }, ahora), 0);
  assert.equal(deliveryOrderPendingDeliveryDays({ ...vieja, preparedAt: "", createdAt: "" }, ahora), 0);
});
