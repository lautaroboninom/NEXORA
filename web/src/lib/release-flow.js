// Extensiones explícitas: así este módulo también se puede importar desde los
// tests, que corren con `node --test` sin el resolutor de Vite.
import { RESOLUCION, estadoLabel, resolutionLabel } from "./constants.js";
import { getDeviceSwapState } from "./device-swap.js";
import { ingresoIdOf, isDemoReturn, isMgInactiveBySale, propiedadEquipoLabelOf } from "./ui-helpers.js";

const CLOSED_STATES = new Set([
  "entregado",
  "alquilado",
  "baja",
  "vendido_pendiente_entrega",
  "vendido_entregado",
]);

// Estados en los que este modal sólo imprime: el backend sirve el PDF y no toca la OS
// (`ESTADOS_SALIDA_YA_EMITIDA` en reportes_views.py). En casi todos es una reimpresión de
// una orden ya emitida, que debe seguir disponible si se pierde el papel.
//
// `vendido_pendiente_entrega` entra acá aunque la orden pueda no haberse emitido nunca: la
// venta se registra desde la hoja de servicio y saltea `liberado`, así que el equipo sale
// con el RT de comercial y no con el RSS del taller. Liberarlo emitiría un remito y movería
// stock por un equipo que el RT ya sacó del patrimonio; imprimir el comprobante del trabajo
// hecho antes de la venta, en cambio, es válido y es lo que el operador necesita en el
// mostrador.
const PRINT_ONLY_STATES = new Set([
  "liberado",
  "entregado",
  "alquilado",
  "baja",
  "vendido_pendiente_entrega",
  "vendido_entregado",
]);

const RELEASE_READY_STATES = new Set([
  "reparado",
  "controlado_sin_defecto",
  "no_se_repara",
]);

export const RELEASE_AFTER_APPROVAL_STATES = new Set([
  "reparado",
  "controlado_sin_defecto",
]);

// Espejo de ESTADOS_PRESUPUESTO_CERRADO en service/release_gate.py.
const CLOSED_BUDGET_STATES = new Set(["aprobado", "rechazado", "no_aplica"]);

export function normalizeReleaseValue(value) {
  return String(value ?? "").trim().toLowerCase();
}

// Al equipo propio no se le ofrece la orden de salida: el patrimonio de MG BIO no se
// libera. Al terminar el taller el de alquiler vuelve a la estantería (`rental_shelf.py`) y
// la devolución de una demo vuelve al depósito VAL para otra demo o para la venta.
//
// "Propio" es lo mismo que dice la hoja de servicio en «Propiedad»: no alcanza con
// `isMgOwned`, porque una devolución de demo no tiene código MG y el ingreso sigue
// mostrando al cliente que la devolvió (OS 29918). Si ya se vendió, vuelve a ser del
// comprador y sí se libera.
export function isCompanyOwnedEquipment(row = {}) {
  return propiedadEquipoLabelOf(row) === "MG BIO" || isUnsoldOwnReturn(row);
}

// Espejo de `devolucion_demo_bloquea_salida` en service/release_gate.py: la devolución de
// una demo no se libera, vuelve a VAL. Liberarla emitía un RSS a nombre del cliente que la
// devolvió. Vendida, es del comprador y sale por el circuito de la venta.
export const DEMO_RETURN_RELEASE_BLOCK =
  "Devolución de demo: el equipo es de MG BIO y no se libera. Vuelve al depósito VAL para una demo nueva o para la venta.";

export function isUnsoldDemoReturn(row = {}) {
  return isDemoReturn(row) && !isMgInactiveBySale(row);
}

export function isUnsoldOwnReturn(row = {}) {
  if (isMgInactiveBySale(row)) return false;
  return isDemoReturn(row) || /^rdn(?:\s|$)/i.test(String(row?.remito_ingreso || "").trim());
}

export function offersReleaseOrderOnApproval(row = {}) {
  const estado = normalizeReleaseValue(row?.estado);
  return RELEASE_AFTER_APPROVAL_STATES.has(estado) && !isCompanyOwnedEquipment(row);
}

export function confirmApprovalPrintMessage(rowsOrRow) {
  const list = Array.isArray(rowsOrRow)
    ? rowsOrRow.filter(Boolean)
    : rowsOrRow
      ? [rowsOrRow]
      : [];
  if (list.length === 0) return "";
  if (list.length === 1) {
    if (normalizeReleaseValue(list[0]?.estado) === "controlado_sin_defecto") {
      return "Este equipo ya está controlado sin defecto. ¿Imprimir orden de salida?";
    }
    return "Este equipo ya está reparado. ¿Imprimir orden de salida?";
  }
  const states = new Set(list.map((row) => normalizeReleaseValue(row?.estado)));
  const hasReparado = states.has("reparado");
  const hasControlado = states.has("controlado_sin_defecto");
  if (hasControlado && !hasReparado) {
    return `Hay ${list.length} equipos controlados sin defecto. ¿Imprimir todas las órdenes de salida juntas?`;
  }
  if (hasControlado && hasReparado) {
    return `Hay ${list.length} equipos listos para salir (reparados / controlados sin defecto). ¿Imprimir todas las órdenes de salida juntas?`;
  }
  return `Hay ${list.length} equipos reparados. ¿Imprimir todas las órdenes de salida juntas?`;
}

export function releaseResolutionSuggestion(row = {}) {
  const current = normalizeReleaseValue(row?.resolucion);
  if (current) return current;

  const estado = normalizeReleaseValue(row?.estado);
  const presupuesto = normalizeReleaseValue(row?.presupuesto_estado);

  if (estado === "controlado_sin_defecto") return RESOLUCION.NO_SE_ENCONTRO_FALLA;
  if (estado === "no_se_repara") return RESOLUCION.NO_REPARADO;
  if (presupuesto === "rechazado") return RESOLUCION.PRESUPUESTO_RECHAZADO;
  if (estado === "reparado") return RESOLUCION.REPARADO;
  return "";
}

export function getReleaseFlow(row = {}, { canManageResolution = false } = {}) {
  const id = ingresoIdOf(row);
  const estado = normalizeReleaseValue(row?.estado);
  const presupuesto = normalizeReleaseValue(row?.presupuesto_estado);
  const resolucion = normalizeReleaseValue(row?.resolucion);
  const isReprint = PRINT_ONLY_STATES.has(estado);
  const isSalePending = estado === "vendido_pendiente_entrega";
  const isSoldDelivered = estado === "vendido_entregado";
  const needsResolution = !resolucion && !isReprint;
  const suggestedResolution = releaseResolutionSuggestion(row);
  // Un equipo que el cliente deja en parte de pago no sale por su orden de salida: la OS se
  // cierra con el RT de su orden de cambio, o cuando se define el destino de la parte de
  // pago. Mismo corte que `bloqueo_por_toma` en el backend.
  const swap = getDeviceSwapState(row, { canSwap: true });

  let blockedReason = "";
  if (!id) {
    blockedReason = "No se pudo identificar la OS.";
  } else if (row?.derivacion_activa && !isReprint) {
    blockedReason = "El equipo sigue derivado. Marcá la derivación como devuelta antes de liberarlo.";
  } else if (swap.releaseBlockedReason && !isReprint) {
    blockedReason = swap.releaseBlockedReason;
  } else if (isUnsoldOwnReturn(row) && !isReprint) {
    // Antes que el presupuesto, igual que el backend: con el presupuesto pendiente el
    // mensaje de presupuesto empujaba a emitir uno para un equipo que no sale.
    blockedReason = isUnsoldDemoReturn(row)
      ? DEMO_RETURN_RELEASE_BLOCK
      : "El equipo ingresó con RDN y es propio. No corresponde liberarlo para retiro.";
  } else if (CLOSED_STATES.has(estado) && !isReprint) {
    blockedReason = `El equipo ya está en estado ${estadoLabel(estado)}.`;
  } else if (["presupuestado", "emitido"].includes(presupuesto) && !isReprint) {
    // Mismo corte que el backend (RemitoSalidaPdfView): un presupuesto emitido y
    // todavía sin respuesta del cliente no se libera. Acá se adelanta el 409 para
    // que el operador lo vea antes de apretar, tanto en el modal de una OS como en
    // el lote, que comparte este mismo flujo.
    blockedReason = "El presupuesto está emitido y todavía sin aprobar. Aprobalo o rechazalo antes de liberar.";
  } else if (
    !CLOSED_BUDGET_STATES.has(presupuesto)
    && (RELEASE_READY_STATES.has(estado) || resolucion)
    && !isReprint
  ) {
    // Una garantía o un trabajo sin cargo también necesitan el cierre explícito.
    blockedReason = "El presupuesto todavía no está cerrado. Emitilo y registrá su aprobación o rechazo antes de liberar. Si corresponde a garantía, emitilo por $0 y aprobalo.";
  } else if (needsResolution && !RELEASE_READY_STATES.has(estado)) {
    blockedReason = "Todavía falta cerrar la reparación o definir una resolución de salida.";
  }

  const canSubmit = Boolean(
    id &&
      !blockedReason &&
      (isReprint || resolucion || RELEASE_READY_STATES.has(estado))
  );

  const primaryLabel = isSalePending || isSoldDelivered
    ? "Imprimir salida"
    : isReprint
      ? "Reimprimir orden"
      : "Revisar salida";
  const statusText = blockedReason
    || (isSalePending
      ? "La venta ya está registrada y la entrega sigue pendiente. Podés imprimir la orden de salida como comprobante del trabajo, sin modificar la OS. El equipo sale con el remito RT de comercial: la OS se cierra con “Marcar venta entregada” en la hoja de servicio."
      : isSoldDelivered
      ? "La venta ya fue entregada. Podés imprimir la orden de salida como comprobante del trabajo realizado antes de la venta, sin modificar la OS."
      : isReprint
      ? "La orden de salida ya fue emitida. Podés verla y reimprimirla sin cambiar la resolución."
      : needsResolution
        ? `Se va a completar la resolución como ${resolutionLabel(suggestedResolution) || "pendiente"}.`
        : `Listo para liberar con resolución ${resolutionLabel(resolucion)}.`);

  return {
    id,
    estado,
    presupuesto,
    resolucion,
    suggestedResolution,
    isReprint,
    isSalePending,
    isSoldDelivered,
    needsResolution,
    canSubmit,
    blockedReason,
    primaryLabel,
    statusText,
  };
}
