import test from "node:test";
import assert from "node:assert/strict";

import {
  editableDeviceForm,
  matchingRentalCustomerId,
  deviceEditTypeOptions,
  deviceEditModelOptions,
  deviceEditLocationOptions,
  deviceEditRentalName,
  deviceEditPayload,
} from "./device-edit.js";

const customers = [
  { id: 71, razon_social: "ALCLA S.A.C.I.F.I.Y.A." },
  { id: 84, razon_social: "Institución del Sur" },
];

const device = (extra = {}) => ({
  id: 17095,
  customer_id: 71,
  tipo_equipo: "Monitor multiparamétrico",
  marca_id: 8,
  marca: "EDAN",
  model_id: 93,
  modelo: "M3",
  variante: "Con módulo de temperatura",
  numero_serie: "M15B11090004",
  numero_interno: "MG 3358",
  ubicacion_id: 18,
  ubicacion_nombre: "Estantería de Alquiler",
  alquilado: true,
  alquiler_a: "ALCLA S.A.C.I.F.I.Y.A.",
  ...extra,
});

test("editar precarga todos los datos existentes del equipo alquilado", () => {
  assert.deepEqual(editableDeviceForm(device(), customers), {
    customer_id: "71",
    tipo_equipo: "Monitor multiparamétrico",
    marca_id: "8",
    modelo_id: "93",
    variante: "Con módulo de temperatura",
    numero_serie: "M15B11090004",
    numero_interno: "MG 3358",
    ubicacion_id: "18",
    alquilado: true,
    alquiler_customer_id: "71",
    alquiler_a: "ALCLA S.A.C.I.F.I.Y.A.",
  });
});

test("un equipo sin campos opcionales precarga valores vacíos controlados", () => {
  const form = editableDeviceForm({ id: 22, customer_id: 71 });
  assert.deepEqual(form, {
    customer_id: "71",
    tipo_equipo: "",
    marca_id: "",
    modelo_id: "",
    variante: "",
    numero_serie: "",
    numero_interno: "",
    ubicacion_id: "",
    alquilado: false,
    alquiler_customer_id: "",
    alquiler_a: "",
  });
});

test("el cliente de alquiler se resuelve pese a espacios, mayúsculas y tildes", () => {
  assert.equal(matchingRentalCustomerId("  INSTITUCION   DEL SUR  ", customers), "84");
  assert.equal(matchingRentalCustomerId("", customers), "");
  assert.equal(matchingRentalCustomerId("Cliente anterior", customers), "");
});

test("dos clientes con el mismo nombre normalizado no se resuelven arbitrariamente", () => {
  const ambiguous = [
    { id: 84, razon_social: "Institución del Sur" },
    { id: 85, razon_social: "  INSTITUCION DEL SUR  " },
  ];
  assert.equal(matchingRentalCustomerId("institucion del sur", ambiguous), "");
  const form = editableDeviceForm(device({ alquiler_a: "institucion del sur" }), ambiguous);
  assert.equal(form.alquiler_customer_id, "");
  assert.equal(form.alquiler_a, "institucion del sur");
});

test("el tipo precargado conserva su valor exacto aunque el catálogo cambie capitalización o tildes", () => {
  const selected = "Monitor multiparamétrico";
  const result = deviceEditTypeOptions([
    "MONITOR MULTIPARAMETRICO",
    "Monitor multiparamétrico",
    "Bomba de infusión",
    "BOMBA DE INFUSION",
  ], selected);
  assert.ok(result.includes(selected));
  assert.equal(result.length, 2);
  assert.equal(result.filter((value) => /monitor/i.test(value)).length, 1);
  assert.ok(deviceEditTypeOptions(["Bomba de infusión"], selected).includes(selected));
});

test("los modelos coinciden por tipo normalizado y conservan el modelo histórico por ID", () => {
  const rows = [
    { id: 93, nombre: "M3", tipo_equipo: "Tipo histórico" },
    { id: 94, nombre: "iM8", tipo_equipo: "  MONITOR MULTIPARAMETRICO " },
    { id: 95, nombre: "Bomba X", tipo_equipo: "Bomba de infusión" },
  ];
  const snapshot = device();
  const result = deviceEditModelOptions(rows, editableDeviceForm(snapshot), snapshot);
  assert.deepEqual(result.map((row) => String(row.id)).sort(), ["93", "94"]);
  assert.equal(result.find((row) => Number(row.id) === 93)?.nombre, "M3");
});

test("el modelo actual sigue visible mientras carga el catálogo o si ya no está publicado", () => {
  const snapshot = device();
  const result = deviceEditModelOptions([], editableDeviceForm(snapshot), snapshot);
  assert.equal(result.length, 1);
  assert.equal(String(result[0].id), "93");
  assert.equal(result[0].nombre, "M3");
});

test("al elegir otro modelo no se restaura el modelo histórico incompatible", () => {
  const snapshot = device();
  const form = { ...editableDeviceForm(snapshot), tipo_equipo: "Bomba de infusión", modelo_id: "95" };
  const result = deviceEditModelOptions([
    { id: 93, nombre: "M3", tipo_equipo: "Monitor multiparamétrico" },
    { id: 95, nombre: "Bomba X", tipo_equipo: "Bomba de infusión" },
  ], form, snapshot);
  assert.deepEqual(result.map((row) => String(row.id)), ["95"]);
});

test("ubicaciones repetidas conservan el ID del equipo al deduplicar", () => {
  const snapshot = device();
  const result = deviceEditLocationOptions([
    { id: 11, nombre: "Estantería de Alquiler" },
    { id: 18, nombre: "Estantería de Alquiler" },
    { id: 20, nombre: "Taller" },
  ], "18", snapshot);
  assert.deepEqual(result.map((row) => String(row.id)).sort(), ["18", "20"]);
});

test("una ubicación virtual seleccionada no aparece como Sin ubicación", () => {
  for (const nombre of ["Alquilado", "Desguace", "-"]) {
    const snapshot = device({ ubicacion_id: 41, ubicacion_nombre: nombre });
    const result = deviceEditLocationOptions([
      { id: 41, nombre },
      { id: 20, nombre: "Taller" },
    ], "41", snapshot);
    assert.equal(result.find((row) => String(row.id) === "41")?.nombre, nombre);
  }
});

test("una ubicación histórica ausente del catálogo sigue disponible desde el equipo", () => {
  const snapshot = device({ ubicacion_id: 77, ubicacion_nombre: "Depósito anterior" });
  const result = deviceEditLocationOptions([{ id: 20, nombre: "Taller" }], "77", snapshot);
  assert.equal(result.find((row) => String(row.id) === "77")?.nombre, "Depósito anterior");
});

test("elegir una ubicación nueva conserva la nueva selección", () => {
  const result = deviceEditLocationOptions([
    { id: 20, nombre: "Taller" },
    { id: 22, nombre: "Taller" },
  ], "22", device());
  assert.deepEqual(result.map((row) => String(row.id)), ["22"]);
});

test("el alquiler histórico conserva su texto aunque se resuelva un cliente equivalente", () => {
  const form = editableDeviceForm(device({ alquiler_a: "INSTITUCION DEL SUR" }), customers);
  assert.equal(form.alquiler_customer_id, "84");
  assert.equal(deviceEditRentalName(form, customers), "INSTITUCION DEL SUR");
  assert.equal(deviceEditRentalName({ ...form, alquiler_customer_id: "" }, []), "INSTITUCION DEL SUR");
});

test("el alquiler usa el cliente nuevo al seleccionarlo y se limpia al desactivarlo", () => {
  const form = editableDeviceForm(device(), customers);
  assert.equal(deviceEditRentalName({ ...form, alquiler_customer_id: "84", alquiler_a: "Institución del Sur" }, customers), "Institución del Sur");
  assert.equal(deviceEditRentalName({ ...form, alquiler_customer_id: "84", alquiler_a: "" }, customers), "Institución del Sur");
  assert.equal(deviceEditRentalName({ ...form, alquiler_customer_id: "999", alquiler_a: "" }, customers), "");
  assert.equal(deviceEditRentalName({ ...form, alquilado: false }, customers), "");
});

test("guardar el formulario intacto no envía campos que puedan disparar conflictos históricos", () => {
  const snapshot = device();
  assert.deepEqual(deviceEditPayload(editableDeviceForm(snapshot, customers), snapshot, customers), {});
});

test("un nombre de alquiler inactivo no activa un guardado al abrir la edición", () => {
  const snapshot = device({ alquilado: false, alquiler_a: "Cliente anterior" });
  assert.deepEqual(deviceEditPayload(editableDeviceForm(snapshot, customers), snapshot, customers), {});
});

test("una carga tardía que revela nombres ambiguos deja de inferir un cliente", () => {
  const partial = [{ id: 71, razon_social: "ALCLA" }];
  const complete = [...partial, { id: 72, razon_social: "alcla" }];
  assert.equal(matchingRentalCustomerId("ALCLA", partial), "71");
  assert.equal(matchingRentalCustomerId("ALCLA", complete), "");
});

test("cambiar solamente la ubicación no reenvía serie, tipo, MG ni alquiler", () => {
  const snapshot = device({ alquiler_a: "INSTITUCION DEL SUR" });
  const form = { ...editableDeviceForm(snapshot, customers), ubicacion_id: "20" };
  assert.deepEqual(deviceEditPayload(form, snapshot, customers), { ubicacion_id: 20 });
});

test("el payload incluye los cambios de identidad explícitos con nombres y tipos de API", () => {
  const snapshot = device();
  const form = {
    ...editableDeviceForm(snapshot, customers),
    customer_id: "84",
    tipo_equipo: "Bomba de infusión",
    marca_id: "9",
    modelo_id: "95",
    variante: "Nueva variante",
    numero_serie: "SERIE NUEVA",
    numero_interno: "MG 9000",
  };
  assert.deepEqual(deviceEditPayload(form, snapshot, customers), {
    customer_id: 84,
    tipo_equipo: "Bomba de infusión",
    marca_id: 9,
    model_id: 95,
    variante: "Nueva variante",
    numero_serie: "SERIE NUEVA",
    numero_interno: "MG 9000",
  });
});

test("vaciar campos opcionales envía null para IDs y texto vacío para cadenas", () => {
  const snapshot = device();
  const form = { ...editableDeviceForm(snapshot), marca_id: "", modelo_id: "", ubicacion_id: "", variante: "" };
  assert.deepEqual(deviceEditPayload(form, snapshot), { marca_id: null, model_id: null, ubicacion_id: null, variante: "" });
});

test("el cambio de alquiler envía sólo el cliente elegido y la baja borra su nombre", () => {
  const snapshot = device();
  const form = editableDeviceForm(snapshot, customers);
  assert.deepEqual(deviceEditPayload({ ...form, alquiler_customer_id: "84", alquiler_a: "Institución del Sur" }, snapshot, customers), {
    alquiler_a: "Institución del Sur",
  });
  assert.deepEqual(deviceEditPayload({ ...form, alquilado: false }, snapshot, customers), {
    alquilado: false,
    alquiler_a: "",
  });
});
