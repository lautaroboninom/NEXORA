// Equipos que el cliente deja en parte de pago.
//
// El equipo que el cliente deja pasa a SEPID. Hay dos maneras de registrarlo y las dos
// terminan igual, porque la regla vive en un solo lugar del backend (`toma_equipos.py`):
//
// - la orden de entrega de cambio de equipos, cuando el cliente se lleva otro equipo: el RT
//   deja registrado lo que se vende y lo que se recibe, y la toma se aplica con ese RT;
// - la parte de pago sin entrega, registrada desde la OS, cuando no se lleva nada.
//
// Los cambios viejos, con el equipo entregado cargado en la OS, se siguen mostrando y se
// cierran como antes (liberar y entregar verificando la serie).
//
// Acá vive la decisión de QUÉ se puede hacer con la OS y CÓMO se describe; el modal y las
// pantallas sólo lo consumen. Mismo modelo que `release-flow.js`.
//
// Extensiones explícitas en los imports: este módulo también se importa desde los tests,
// que corren con `node --test` sin el resolutor de Vite.
import { RESOLUCION } from "./constants.js";

// Qué se hace con el equipo que el cliente deja. `PENDIENTE` es el único que no define
// nada; los otros tres son las razones por las que el equipo **pasa a propiedad de SEPID**.
export const SWAP_DESTINO = {
  PENDIENTE: "pendiente",
  MG: "mg",
  VENTA: "venta",
  DESGUACE: "desguace",
};

export const SWAP_DESTINO_LABELS = {
  [SWAP_DESTINO.PENDIENTE]: "Se decide después (sigue siendo del cliente)",
  [SWAP_DESTINO.MG]:
    "Propiedad de SEPID — parque propio: va a la estantería de alquiler (STL) cuando el taller termina la OS, o en el momento si ya terminó",
  [SWAP_DESTINO.VENTA]: "Propiedad de SEPID — venta: se cierra la OS y el equipo pasa a ventas (VAL)",
  [SWAP_DESTINO.DESGUACE]:
    "Propiedad de SEPID — desguace: se da de baja y el equipo pasa a desguace (DES)",
};

/**
 * Los destinos que pasan el equipo a nuestro patrimonio. El backend los exige con
 * `baja_alta` o `devices_preventivos.manage`: recepción registra la toma y jefatura decide
 * el destino. Se enumeran acá y no por "todo lo que no sea pendiente" para que agregar un
 * destino no autorizado por descuido sea imposible.
 */
export const SWAP_DESTINOS_PATRIMONIALES = [
  SWAP_DESTINO.MG,
  SWAP_DESTINO.VENTA,
  SWAP_DESTINO.DESGUACE,
];

/** Destinos que además mueven la unidad de depósito en Bejerman al aplicarse. */
export const SWAP_DESTINO_MOVIMIENTO = {
  [SWAP_DESTINO.VENTA]: "VAL",
  [SWAP_DESTINO.DESGUACE]: "DES",
};

export const SWAP_DESTINO_OPTIONS = Object.entries(SWAP_DESTINO_LABELS).map(
  ([value, label]) => ({ value, label, patrimonial: SWAP_DESTINOS_PATRIMONIALES.includes(value) })
);

/** Los destinos de un equipo recibido en una orden de cambio: ahí no existe "pendiente". */
export const SWAP_ORDER_DESTINO_OPTIONS = SWAP_DESTINO_OPTIONS.filter((option) => option.patrimonial);

/**
 * Versión corta, en minúscula y sin el prefijo repetido, para meter el destino adentro de
 * una frase ("el equipo recibido ..."). La larga es para el combo, donde el prefijo
 * "Propiedad de SEPID" es justamente lo que hay que ver antes de elegir.
 */
export const SWAP_DESTINO_SHORT_LABELS = {
  [SWAP_DESTINO.PENDIENTE]: "todavía sin destino",
  [SWAP_DESTINO.MG]: "queda en SEPID para el parque propio",
  [SWAP_DESTINO.VENTA]: "queda en SEPID para venta (VAL)",
  [SWAP_DESTINO.DESGUACE]: "queda en SEPID para desguace (DES)",
};

export const swapDestinoLabel = (value) =>
  SWAP_DESTINO_LABELS[String(value ?? "").trim().toLowerCase()] ?? "";

export const swapDestinoResumen = (value) =>
  SWAP_DESTINO_SHORT_LABELS[String(value ?? "").trim().toLowerCase()] ?? "";

/** De dónde viene la toma del equipo. */
export const SWAP_ORIGEN = {
  ORDEN: "orden",
  PARTE_DE_PAGO: "parte_de_pago",
  CAMBIO: "cambio",
};

// Estados en los que la OS ya cerró su circuito: registrar una parte de pago ahí llegaría
// tarde. Espejo de `DEVICE_SWAP_ESTADOS_CERRADOS` en el backend.
const CLOSED_STATES = new Set([
  "entregado",
  "baja",
  "vendido_entregado",
  "vendido_pendiente_entrega",
  "alquilado",
]);

const text = (value) => String(value ?? "").trim();
const lower = (value) => text(value).toLowerCase();

/** Ruta de una orden de entrega en su pantalla. */
export function deliveryOrderHref(orderId) {
  return `/administracion/ordenes-entrega?orderId=${encodeURIComponent(text(orderId))}`;
}

/** Ruta para armar una orden de cambio de equipos con esta OS entre lo recibido. */
export function newSwapOrderHref(ingresoId) {
  return `/administracion/ordenes-entrega?nueva=swap&ingreso=${encodeURIComponent(text(ingresoId))}`;
}

function swapOrderOf(row, detalle) {
  const orden = detalle?.orden;
  if (orden && typeof orden === "object" && text(orden.id)) {
    return {
      id: text(orden.id),
      numero: text(orden.numero),
      aplicada: Boolean(orden.aplicada),
      remito: text(orden.remito),
      error: text(orden.error),
    };
  }
  // Los listados traen la orden en columnas planas.
  if (text(row?.cambio_orden_id)) {
    return {
      id: text(row.cambio_orden_id),
      numero: text(row?.cambio_orden_numero),
      aplicada: Boolean(row?.cambio_orden_aplicada),
      remito: "",
      error: "",
    };
  }
  return null;
}

/** Datos del cambio tal como los devuelve el back, vengan del detalle o de un listado. */
function swapDataOf(row) {
  const detalle = row?.cambio_equipo;
  if (detalle && typeof detalle === "object" && Object.keys(detalle).length) {
    return { ...detalle, orden: swapOrderOf(row, detalle) };
  }
  const serial = text(row?.serial_cambio);
  const sinEntrega = Boolean(row?.cambio_sin_entrega);
  const orden = swapOrderOf(row, null);
  const destino = lower(row?.cambio_destino_viejo);
  if (
    !serial &&
    !row?.device_cambio_id &&
    !sinEntrega &&
    !orden &&
    !SWAP_DESTINOS_PATRIMONIALES.includes(destino)
  ) {
    return null;
  }
  return {
    device_cambio_id: row?.device_cambio_id ?? null,
    serial_cambio: serial,
    equipo_entregado: serial,
    destino_viejo: destino,
    vinculado: Boolean(row?.device_cambio_id),
    sin_entrega: sinEntrega,
    origen: orden ? SWAP_ORIGEN.ORDEN : sinEntrega ? SWAP_ORIGEN.PARTE_DE_PAGO : SWAP_ORIGEN.CAMBIO,
    orden,
  };
}

/**
 * Estado de la toma del equipo de una OS.
 *
 * @param {object} row  fila de ingreso (detalle o listado)
 * @param {object} ctx
 *   canSwap — permiso `action.ingreso.device_swap`
 */
export function getDeviceSwapState(row = {}, { canSwap = false } = {}) {
  const estado = lower(row?.estado);
  const esCambio = lower(row?.resolucion) === RESOLUCION.CAMBIO;
  const data = swapDataOf(row);
  const orden = data?.orden || null;
  const sinEntrega = Boolean(data?.sin_entrega);
  const origen =
    text(data?.origen) ||
    (orden ? SWAP_ORIGEN.ORDEN : sinEntrega ? SWAP_ORIGEN.PARTE_DE_PAGO : SWAP_ORIGEN.CAMBIO);
  const deliveredLabel = text(data?.equipo_entregado || data?.serial_cambio);
  const destino = lower(data?.destino_viejo) || SWAP_DESTINO.PENDIENTE;
  const destinoPatrimonial = SWAP_DESTINOS_PATRIMONIALES.includes(destino);
  // Una parte de pago no tiene equipo de salida, así que no se la puede reconocer por la
  // etiqueta. Tampoco depende de `resolucion`: tomar el equipo es un hecho patrimonial, y al
  // equipo tomado se lo repara igual, con lo que la resolución termina siendo 'reparado'.
  const hasSwap = Boolean(
    orden || sinEntrega || ((esCambio || destinoPatrimonial) && deliveredLabel)
  );
  const enOrdenPendiente = Boolean(orden && !orden.aplicada);
  const destinoPendiente = Boolean(
    !orden && sinEntrega && destino === SWAP_DESTINO.PENDIENTE
  );

  let blockedReason = "";
  if (!canSwap) {
    blockedReason = "No tenés permiso para registrar una parte de pago.";
  } else if (orden) {
    blockedReason = `La OS está en la orden de cambio ${orden.numero}: la toma del equipo se gestiona desde esa orden.`;
  } else if (CLOSED_STATES.has(estado)) {
    blockedReason = `La orden ya está en estado ${estado}: la parte de pago se registra antes de la salida.`;
  } else if (hasSwap && destinoPatrimonial) {
    blockedReason =
      "La toma ya está aplicada: el equipo es de SEPID. Para recuperarlo o reasignarlo usá el circuito de Equipos.";
  } else if (hasSwap && origen === SWAP_ORIGEN.CAMBIO) {
    blockedReason =
      "Es un cambio cargado con el circuito anterior: se cierra liberando y entregando la OS. Para corregirlo, deshacelo y armá una orden de cambio de equipos.";
  }
  // Deshacer sólo suelta un registro que todavía no pasó el equipo a nuestro nombre.
  const canUndo = Boolean(
    canSwap && hasSwap && !orden && !destinoPatrimonial && !CLOSED_STATES.has(estado)
  );

  // Lo que frena la salida de la OS: se cierra con el RT de la orden o al definir el destino.
  let releaseBlockedReason = "";
  if (enOrdenPendiente) {
    releaseBlockedReason = `La OS está en la orden de cambio ${orden.numero} y se cierra al emitirse su RT.`;
  } else if (destinoPendiente) {
    releaseBlockedReason =
      "El equipo se tomó en parte de pago y falta definir su destino (parque propio, venta o desguace).";
  }

  return {
    hasSwap,
    origen: hasSwap ? origen : "",
    orden,
    enOrdenPendiente,
    destinoPendiente,
    releaseBlockedReason,
    // Los cambios viejos (anteriores a la FK) sólo tienen el texto: se muestran igual,
    // pero no se pueden tratar como un equipo real.
    isLinked: Boolean(data?.vinculado ?? data?.device_cambio_id),
    deliveredLabel,
    // La serie se verifica al entregar sólo en el cambio viejo, donde el reemplazo sale con
    // esta OS. En la orden de cambio lo entrega su propio RT.
    serialToConfirm: hasSwap && origen === SWAP_ORIGEN.CAMBIO ? deliveredLabel : "",
    // Parte de pago: tomamos el equipo del cliente sin entregarle otro.
    sinEntrega: Boolean(hasSwap && sinEntrega),
    destino: hasSwap ? destino : "",
    destinoLabel: hasSwap ? swapDestinoLabel(destino) : "",
    destinoResumen: hasSwap ? swapDestinoResumen(destino) : "",
    // El destino ya pasó el equipo a nuestro nombre; lo consumen las pantallas que
    // muestran de quién es el equipo sin volver a razonar sobre la lista de destinos.
    esPropiedadSepid: Boolean(hasSwap && destinoPatrimonial && (!orden || orden.aplicada)),
    canRegister: Boolean(canSwap && !blockedReason),
    canUndo,
    blockedReason,
  };
}

/** Etiqueta del ítem de menú, según lo que la OS ya tenga registrado. */
export function swapActionLabel(state = {}) {
  if (!state?.hasSwap) return "Parte de pago sin entrega";
  if (state.origen === SWAP_ORIGEN.ORDEN) return "Ver cambio de equipos";
  if (state.sinEntrega) return state.canRegister ? "Ver / definir parte de pago" : "Ver parte de pago";
  return "Ver cambio de equipo";
}

/** Texto corto para mostrar la toma en una tarjeta o en el modal de salida. */
export function describeSwapSummary(row = {}) {
  const { hasSwap, deliveredLabel, destinoResumen, sinEntrega, orden } = getDeviceSwapState(row, {
    canSwap: true,
  });
  if (!hasSwap) return "";
  if (orden) {
    const base = `El equipo se recibe en parte de pago en el cambio de equipos ${orden.numero}`;
    if (!orden.aplicada) return `${base}; pasa a SEPID cuando se emite su RT.`;
    return destinoResumen ? `${base} y ${destinoResumen}.` : `${base}.`;
  }
  const base = sinEntrega
    ? "El equipo queda en SEPID como parte de pago; no se entrega ninguno a cambio"
    : `Se entrega ${deliveredLabel}; el equipo recibido queda en SEPID`;
  return destinoResumen ? `${base} (${destinoResumen}).` : `${base}.`;
}

/**
 * ¿La serie tipeada al entregar coincide con el equipo del cambio?
 *
 * El snapshot puede venir como "NS | MG 0001": alcanza con que coincida una de las partes.
 * Espejo de la verificación de `EntregarIngresoView`.
 */
export function swapConfirmMatches(typed, deliveredLabel) {
  const value = text(typed).toUpperCase();
  if (!value) return false;
  const partes = text(deliveredLabel)
    .split("|")
    .map((p) => p.trim().toUpperCase())
    .filter(Boolean);
  return partes.includes(value);
}
