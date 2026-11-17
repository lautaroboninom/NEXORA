import { canonicalLocationName, locationDisplayName, locationNameKey } from "./ui-helpers.js";

const text = (value) => String(value ?? "").trim();
const id = (value) => value ? String(value) : "";
const textKey = (value) => text(value).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es-AR").replace(/\s+/g, " ");

export function matchingRentalCustomerId(value, customers = []) {
  const key = textKey(value);
  if (!key) return "";
  const matches = new Set(customers.filter((customer) => textKey(customer.razon_social) === key).map((customer) => id(customer.id)).filter(Boolean));
  return matches.size === 1 ? [...matches][0] : "";
}

export function editableDeviceForm(device, customers = []) {
  return {
    customer_id: id(device.customer_id),
    tipo_equipo: text(device.tipo_equipo),
    marca_id: id(device.marca_id),
    modelo_id: id(device.model_id),
    variante: text(device.variante),
    numero_serie: text(device.numero_serie),
    numero_interno: text(device.numero_interno),
    ubicacion_id: id(device.ubicacion_id),
    alquilado: !!device.alquilado,
    alquiler_customer_id: matchingRentalCustomerId(device.alquiler_a, customers),
    alquiler_a: text(device.alquiler_a),
  };
}

export function deviceEditTypeOptions(types = [], selected = "") {
  const values = [selected, ...types].map(text).filter(Boolean);
  const seen = new Set();
  return values.filter((value) => {
    const key = textKey(value);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).sort((a, b) => a.localeCompare(b));
}

export function deviceEditModelOptions(rows = [], form = {}, device = {}) {
  const selected = id(form.modelo_id);
  const tipo = textKey(form.tipo_equipo);
  const options = rows.filter((row) => id(row.id) === selected || !tipo || textKey(row.tipo_equipo) === tipo);
  if (selected && selected === id(device.model_id) && !options.some((row) => id(row.id) === selected)) {
    options.push({ id: device.model_id, nombre: text(device.modelo) || `Modelo #${selected}` });
  }
  return options;
}

export function deviceEditLocationOptions(rows = [], selectedId = "", device = {}) {
  const selected = id(selectedId);
  const options = [...rows];
  if (selected && selected === id(device.ubicacion_id) && !options.some((row) => id(row.id) === selected)) {
    options.push({ id: device.ubicacion_id, nombre: text(device.ubicacion_nombre) || `Ubicación #${selected}` });
  }
  const selectedLocation = options.find((row) => id(row.id) === selected);
  const selectedKey = selectedLocation ? locationNameKey(canonicalLocationName(selectedLocation.nombre)) : "";
  const seen = new Set();
  const virtual = new Set(["-", "alquilado", "desguace"]);
  return options.filter((row) => {
    const name = text(row.nombre);
    const isSelected = !!selected && id(row.id) === selected;
    if (!name || (!isSelected && virtual.has(textKey(name)))) return false;
    const key = locationNameKey(canonicalLocationName(name));
    if (key === selectedKey && !isSelected) return false;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).map((row) => ({ ...row, label: row.label || locationDisplayName(row.nombre) }));
}

export function deviceEditRentalName(form, customers = []) {
  if (!form.alquilado) return "";
  const selected = customers.find((customer) => id(customer.id) === id(form.alquiler_customer_id));
  return text(form.alquiler_a) || text(selected?.razon_social);
}

// PATCH parcial: abrir y guardar no debe reescribir datos heredados ni validar
// otra vez identificadores que el usuario no modificó.
export function deviceEditPayload(form, device, customers = []) {
  const current = {
    customer_id: Number(form.customer_id || 0),
    tipo_equipo: text(form.tipo_equipo),
    marca_id: form.marca_id ? Number(form.marca_id) : null,
    model_id: form.modelo_id ? Number(form.modelo_id) : null,
    variante: text(form.variante),
    numero_serie: text(form.numero_serie),
    numero_interno: text(form.numero_interno),
    ubicacion_id: form.ubicacion_id ? Number(form.ubicacion_id) : null,
    alquilado: !!form.alquilado,
    alquiler_a: deviceEditRentalName(form, customers),
  };
  const previous = {
    customer_id: Number(device.customer_id || 0),
    tipo_equipo: text(device.tipo_equipo),
    marca_id: device.marca_id ? Number(device.marca_id) : null,
    model_id: device.model_id ? Number(device.model_id) : null,
    variante: text(device.variante),
    numero_serie: text(device.numero_serie),
    numero_interno: text(device.numero_interno),
    ubicacion_id: device.ubicacion_id ? Number(device.ubicacion_id) : null,
    alquilado: !!device.alquilado,
    alquiler_a: device.alquilado ? text(device.alquiler_a) : "",
  };
  return Object.fromEntries(Object.entries(current).filter(([key, value]) => value !== previous[key]));
}
