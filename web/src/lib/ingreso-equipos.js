/**
 * Identidad de un equipo dentro de la lista "Equipos en remito".
 *
 * La clave es número de serie **más** tipo de equipo. Sólo con la serie no alcanza: el
 * calentador humidificador no trae serie propia y se carga con la del CPAP con el que vino,
 * así que dos equipos legítimamente distintos comparten número. Mirando sólo la serie, el
 * segundo parece el primero cargado dos veces.
 *
 * Cuando no hay serie se usa el número interno (MG/NM/NV/CE), que es el otro identificador
 * con el que entran los equipos.
 */
export const normalizeEquipmentIdentifier = (value) => String(value || "").replace(/[\s-]/g, "").toUpperCase();

export const normalizeEquipmentType = (value) => String(value || "").trim().normalize("NFD")
  .replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es-AR").replace(/\s+/g, " ");

// La precarga puede programar el tipo antes de que sus efectos reciban el nuevo
// estado. Conservar el objetivo también protege la segunda ejecución de StrictMode.
export function equipmentTypeResetMode(currentType, prefilledType = null) {
  if (prefilledType == null) return "reset";
  return normalizeEquipmentType(currentType) === normalizeEquipmentType(prefilledType) ? "preserve" : "wait";
}

export function equipmentLookupMatches(request, current) {
  if (!request?.code || request.source !== current?.source) return false;
  const field = request.source === "interno" ? "numero_interno" : "numero_serie";
  return normalizeEquipmentIdentifier(request.code) === normalizeEquipmentIdentifier(current.equipo?.[field]);
}

export function existingEquipmentContext(device, displayed = {}) {
  const deviceId = Number(device?.device_id || device?.id || 0);
  if (!deviceId) return {};
  return {
    device_id: deviceId,
    device_context: {
      device_id: deviceId,
      marca_id: String(device.marca_id || ""),
      modelo_id: String(device.model_id || device.modelo_id || ""),
      tipo_equipo: String(device.tipo_equipo || "").trim(),
      numero_serie: String(displayed.numero_serie ?? device.numero_serie ?? "").trim(),
      numero_interno: String(displayed.numero_interno ?? device.numero_interno ?? "").trim(),
    },
  };
}

export function withoutExistingEquipment(equipment) {
  const { device_id: _id, device_context: _context, ...rest } = equipment || {};
  return rest;
}

export function withEquipmentIdentifier(equipment, field, value) {
  const changed = normalizeEquipmentIdentifier(equipment?.[field]) !== normalizeEquipmentIdentifier(value);
  return { ...(changed ? withoutExistingEquipment(equipment) : equipment), [field]: value };
}

export function equipmentTypeForIngreso(equipment, models = [], selectedType = "") {
  const context = equipment?.device_context;
  if (equipment?.device_id && Number(equipment.device_id) === Number(context?.device_id)
      && String(equipment.modelo_id || "") === context.modelo_id
      && String(equipment.marca_id || "") === context.marca_id
      && normalizeEquipmentType(selectedType) === normalizeEquipmentType(context.tipo_equipo)) {
    return context.tipo_equipo;
  }
  const model = models.find((row) => String(row.id) === String(equipment?.modelo_id));
  return String(model?.tipo_equipo || selectedType || "").trim();
}

export function equipmentPayloadForIngreso(equipment, models = [], selectedType = "", anotherEquipment = false) {
  return {
    ...(equipment?.device_id && !anotherEquipment ? { device_id: Number(equipment.device_id) } : {}),
    marca_id: Number(equipment?.marca_id),
    modelo_id: Number(equipment?.modelo_id),
    numero_serie: String(equipment?.numero_serie || "").trim(),
    garantia: !!equipment?.garantia,
    numero_interno: String(equipment?.numero_interno || "").trim(),
    tipo_equipo: equipmentTypeForIngreso(equipment, models, selectedType),
    ...(anotherEquipment ? { otro_equipo_mismo_ns: true } : {}),
  };
}

export function equipmentTypeOptions(types = [], selected = "") {
  const seen = new Set();
  return [selected, ...types].map((value) => String(value || "").trim()).filter((value) => {
    const key = normalizeEquipmentType(value);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function equipmentIdentityKey(item) {
  return equipmentKeyOf({
    numero_serie: item?.payload?.equipo?.numero_serie,
    numero_interno: item?.payload?.equipo?.numero_interno,
    tipo_equipo: equipmentTipoKey(item),
  });
}

/**
 * La misma clave, armada desde los datos sueltos de un equipo.
 *
 * La usa el bloqueo por "ya ingresado hoy": el aviso lo dispara el autocompletado sobre el
 * equipo que devolvió la base, y tiene que dejar de aplicar en cuanto el operador cambia la
 * serie o el tipo en pantalla. Comparar por esta clave es lo que lo hace soltarse solo.
 */
export function equipmentKeyOf({ numero_serie, numero_interno, tipo_equipo } = {}) {
  const identifier = normalizeEquipmentIdentifier(numero_serie) || normalizeEquipmentIdentifier(numero_interno);
  return identifier ? `${identifier}|${normalizeEquipmentType(tipo_equipo)}` : "";
}

/**
 * El equipo del remito con la confirmación de "salió y volvió" que le corresponde.
 *
 * `confirmados` es clave de equipo (`equipmentKeyOf`) -> número de la OS vieja abierta que el
 * operador confirmó. Si el equipo no está confirmado, se le saca cualquier confirmación que
 * hubiera quedado: el backend la compara contra la OS que choca y la exige para crear la OS.
 * No toca el payload original, que es el que queda guardado en la lista.
 */
export function withReingresoConfirmado(payload, confirmados) {
  const equipo = payload?.equipo;
  if (!equipo) return payload;
  const key = equipmentKeyOf({
    numero_serie: equipo.numero_serie,
    numero_interno: equipo.numero_interno,
    tipo_equipo: equipo.tipo_equipo,
  });
  const osId = key ? Number(confirmados?.[key]) || 0 : 0;
  const { reingreso_os_abierta_confirmada: _previa, ...resto } = equipo;
  return {
    ...payload,
    equipo: osId > 0 ? { ...resto, reingreso_os_abierta_confirmada: osId } : resto,
  };
}

/**
 * El tipo de equipo con el que se compara, normalizado.
 *
 * Sale del payload —que lleva el tipo del modelo elegido, que es el que el backend estampa en
 * `devices.tipo_equipo` y el que entra en el índice único— y cae al selector de la pantalla
 * para los equipos que se cargaron antes de que el payload lo incluyera.
 */
export function equipmentTipoKey(item) {
  const fromPayload = item?.payload?.equipo?.tipo_equipo;
  const fromEditor = item?.editor?.tipoSel;
  return normalizeEquipmentType(fromPayload || fromEditor);
}

/**
 * Busca en la lista otro equipo con la misma identidad.
 *
 * Devuelve el índice (para poder decir "ya está como #3") o -1. El equipo que se está
 * editando no cuenta como choque contra sí mismo.
 */
export function findDuplicateEquipmentIndex(items, candidate) {
  const key = equipmentIdentityKey(candidate);
  const deviceId = Number(candidate?.payload?.equipo?.device_id || 0);
  if (!key && !deviceId) return -1;
  return (items || []).findIndex(
    (item) => item?.id !== candidate?.id && ((deviceId && Number(item?.payload?.equipo?.device_id) === deviceId)
      || (!!key && equipmentIdentityKey(item) === key))
  );
}

/**
 * ¿Alguno de los equipos ya cargados es el que acaba de devolver el autocompletado?
 *
 * Cuando el CPAP ya está en la lista y el operador tipea la misma serie para cargar su
 * humidificador, el lookup vuelve a traer el CPAP: hay que preguntarle cuál está ingresando en
 * vez de llenarle la pantalla con el equipo que ya cargó. `skipItemId` deja afuera el renglón
 * que se está editando, que obviamente coincide consigo mismo.
 */
export function findStagedEquipmentIndex(items, device, { skipItemId = null } = {}) {
  const candidate = {
    id: "__lookup__",
    payload: {
      equipo: {
        device_id: device?.device_id || device?.id,
        numero_serie: device?.numero_serie || "",
        numero_interno: device?.numero_interno || "",
        tipo_equipo: device?.tipo_equipo || "",
      },
    },
  };
  const pool = skipItemId ? (items || []).filter((item) => item?.id !== skipItemId) : items || [];
  const index = findDuplicateEquipmentIndex(pool, candidate);
  if (index < 0) return -1;
  // El índice tiene que servir para decir "ya está como #N" sobre la lista original.
  return (items || []).indexOf(pool[index]);
}

const clienteNombreKey = (value) => String(value || "").trim().normalize("NFD")
  .replace(/[̀-ͯ]/g, "").toUpperCase().replace(/[^A-Z0-9]/g, "");

const clienteTieneDatos = (cliente) =>
  !!(Number(cliente?.id || 0) || clienteNombreKey(cliente?.razon_social) || clienteNombreKey(cliente?.cod_empresa));

/**
 * ¿El remito ya tiene un cliente que el autocompletado no debe tocar?
 *
 * El cliente es uno solo para todo el remito. Mientras no hay equipos en la lista, el
 * autocompletado lo propone desde el equipo que se busca. Con equipos ya cargados, el cliente
 * es el de esos equipos: buscar otro equipo no lo puede cambiar ni borrar. El 16/11/2026 lo
 * cambió en silencio: el MG 1490, alquilado a SIMPLE SALUD, salió en un RDA a nombre de SIED
 * porque el segundo equipo del remito tenía la ficha a nombre de SIED.
 * `editingItemId` deja afuera el renglón que se está editando.
 */
export function clienteDelRemitoFijo(items, cliente, { editingItemId = null } = {}) {
  const otros = (items || []).filter((item) => item && item.id !== editingItemId);
  return otros.length > 0 && clienteTieneDatos(cliente);
}

export function mismoCliente(a, b) {
  const idA = Number(a?.id || 0);
  const idB = Number(b?.id || 0);
  if (idA && idB) return idA === idB;
  const nombreA = clienteNombreKey(a?.razon_social);
  const nombreB = clienteNombreKey(b?.razon_social);
  if (nombreA && nombreB) return nombreA === nombreB;
  const codA = clienteNombreKey(a?.cod_empresa);
  const codB = clienteNombreKey(b?.cod_empresa);
  return !!codA && codA === codB;
}

/**
 * El aviso para el operador cuando el equipo que busca es de otro cliente que el del remito.
 *
 * Devuelve "" si no hay nada que avisar. No cambia nada: quien llama deja el cliente del remito
 * como está. Si el equipo figura alquilado a otro cliente, además el backend no deja emitir.
 */
export function avisoClienteDistintoDelRemito(clienteRemito, clienteEquipo, { alquilado = false } = {}) {
  if (!clienteTieneDatos(clienteRemito) || !clienteTieneDatos(clienteEquipo)) return "";
  if (mismoCliente(clienteRemito, clienteEquipo)) return "";
  const remito = String(clienteRemito.razon_social || clienteRemito.cod_empresa || "").trim() || "otro cliente";
  const equipo = String(clienteEquipo.razon_social || clienteEquipo.cod_empresa || "").trim() || "otro cliente";
  if (alquilado) {
    return (
      `Este equipo figura alquilado a ${equipo}, pero el remito que estás armando es para ${remito}. `
      + "El cliente del remito no se cambió. Un equipo que vuelve de alquiler entra a nombre de quien lo "
      + "tiene alquilado: emití este remito y cargá este equipo en otro, a nombre de "
      + `${equipo}. Si el alquiler está mal anotado, hay que corregirlo antes en su última OS.`
    );
  }
  return (
    `La ficha de este equipo está a nombre de ${equipo}, pero el remito que estás armando es para `
    + `${remito}. El cliente del remito no se cambió: si este equipo lo trae ${remito}, seguí; si es de `
    + `${equipo}, sacalo y cargalo en otro remito.`
  );
}
