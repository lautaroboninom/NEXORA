// Textos de la validación del remito para recepción. El backend ya mandaba qué dato del ingreso
// no coincidía con la ficha y qué decía cada uno, pero el aviso mostraba sólo «Los datos elegidos
// no coinciden» y el rótulo técnico «equipo · equipo.device_id»: nadie sabía qué corregir.

const SCOPE_LABELS = {
  cliente: "Cliente",
  articulo: "Artículo de Bejerman",
  ingreso: "Datos del ingreso",
  remito: "Remito",
  bejerman: "Bejerman",
};

const DEVICE_FIELD_LABELS = {
  numero_serie: "N° de serie",
  numero_interno: "Número interno",
  tipo_equipo: "Tipo de equipo",
  marca_id: "Marca",
  modelo_id: "Modelo",
};

const textOf = (value) => String(value ?? "").trim();

// Qué equipo de la lista y qué parte del remito, sin nombres de campos internos.
export function issueScopeLabel(issue) {
  const parts = [];
  if (Number.isInteger(issue?.item_index)) parts.push(`Equipo #${issue.item_index + 1}`);
  const scope = SCOPE_LABELS[issue?.scope] || (issue?.scope === "equipo" && !parts.length ? "Equipo" : "");
  if (scope) parts.push(scope);
  return parts.join(" · ");
}

export function deviceDescription(device = {}) {
  return [device?.tipo_equipo, device?.marca, device?.modelo, device?.numero_interno || device?.numero_serie]
    .map(textOf)
    .filter(Boolean)
    .join(" · ");
}

// Cada dato del ingreso que no coincide con la ficha, dicho como lo lee recepción.
export function deviceMismatchLines(fix = {}) {
  const fields = fix?.fields && typeof fix.fields === "object" ? fix.fields : {};
  const current = fix?.current_device || {};
  return Object.entries(fields).map(([field, values]) => {
    const label = DEVICE_FIELD_LABELS[field] || field;
    if (field === "marca_id" || field === "modelo_id") {
      const isBrand = field === "marca_id";
      const name = textOf(isBrand ? current.marca : current.modelo);
      if (!name) return `${label}: no es ${isBrand ? "la misma" : "el mismo"} que figura en la ficha.`;
      return `${label}: la ficha dice «${name}» y en este ingreso se eligió ${isBrand ? "otra marca" : "otro modelo"}.`;
    }
    const stored = textOf(values?.current);
    const received = textOf(values?.received);
    if (stored && received) return `${label}: la ficha dice «${stored}» y este ingreso dice «${received}».`;
    if (stored) return `${label}: la ficha dice «${stored}».`;
    return `${label}: no coincide con la ficha.`;
  });
}

export function deviceConflictGuidance(fix = {}) {
  switch (fix?.conflict_type) {
    case "DEVICE_DATA_MISMATCH":
      return "Dejá en este ingreso los mismos datos que tiene la ficha. Si la que está mal es la ficha, abrila, corregila y volvé a validar.";
    case "DEVICE_IDENTITY_AMBIGUOUS":
      return "Hay más de una ficha que puede ser este equipo. Abrilas para ver cuál es. Si son el mismo equipo, hay que unificarlas desde Equipos.";
    case "NS_MG_MISMATCH":
      return "La serie y el número interno pertenecen a fichas distintas. Revisá cuál es el equipo que tenés enfrente y corregí el dato que no corresponde.";
    default:
      return "Revisá la ficha del equipo y volvé a validar.";
  }
}

// Con datos que no coinciden, la ficha en discusión es una sola: las demás con la misma serie
// (el humidificador del CPAP, por ejemplo) sólo confunden.
export function conflictDevices(fix = {}, candidates = []) {
  const current = fix?.current_device;
  if (fix?.conflict_type === "DEVICE_DATA_MISMATCH" && (current?.id || current?.device_id)) return [current];
  const rows = candidates?.length ? candidates : (fix?.candidates || fix?.device_candidates || []);
  if (rows.length) return rows;
  return fix?.device_id ? [{ id: fix.device_id }] : [];
}
